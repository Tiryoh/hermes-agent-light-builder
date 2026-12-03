import argparse
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request

UPSTREAM_REPO = "NousResearch/hermes-agent"


def _github_api_urllib(path: str) -> object:
    url = f"https://api.github.com/{path.lstrip('/')}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "hermes-agent-light-builder",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        if exc.code == 403 and "rate limit" in body.lower():
            raise SystemExit(
                "GitHub API rate limit exceeded. Run `gh auth login` or set GH_TOKEN."
            ) from exc
        raise SystemExit(f"GitHub API request failed ({exc.code}) for {path}: {body}") from exc


def github_api(path: str) -> object:
    if shutil.which("gh"):
        result = subprocess.run(
            ["gh", "api", path],
            text=True,
            capture_output=True,
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
        stderr_lower = result.stderr.lower()
        auth_error = any(
            marker in stderr_lower
            for marker in (
                "not logged into",
                "gh auth login",
                "authentication",
                "bad credentials",
                "requires authentication",
            )
        )
        if not auth_error:
            raise SystemExit(result.stderr.strip() or f"gh api {path} failed")
    return _github_api_urllib(path)


def resolve_upstream(tag: str = "", upstream: str = UPSTREAM_REPO) -> dict[str, str]:
    tag = tag.strip()
    if not tag:
        tag = github_api(f"repos/{upstream}/releases/latest")["tag_name"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise SystemExit("Only stable upstream tags vX.Y.Z are supported")
    release = github_api(f"repos/{upstream}/releases/tags/{tag}")
    if release["draft"] or release["prerelease"]:
        raise SystemExit("The upstream release must be a published stable release")
    ref = github_api(f"repos/{upstream}/git/ref/tags/{tag}")["object"]
    while ref["type"] == "tag":
        ref = github_api(f"repos/{upstream}/git/tags/{ref['sha']}")["object"]
    if ref["type"] != "commit":
        raise SystemExit("The release tag does not resolve to a commit")
    commit = ref["sha"]
    refs = github_api(f"repos/{upstream}/git/matching-refs/tags/rc.")
    claims = []
    for item in refs:
        name = item["ref"].removeprefix("refs/tags/")
        match = re.fullmatch(rf"rc\.(\d+)-{re.escape(tag)}", name)
        if not match or item["object"]["type"] != "tag":
            continue
        obj = github_api(f"repos/{upstream}/git/tags/{item['object']['sha']}")
        if obj["object"]["type"] == "commit" and obj["object"]["sha"] == commit:
            claims.append((int(match[1]), name, item["object"]["sha"]))
    if not claims:
        raise SystemExit("No annotated release claim points to the release commit")
    _, claim, claim_object = max(claims)
    return {
        "tag": tag,
        "commit": commit,
        "claim": claim,
        "claim_object": claim_object,
    }


def has_complete_release(tag: str, dest_repo: str) -> bool:
    existing = subprocess.run(
        ["gh", "release", "view", tag, "--repo", dest_repo, "--json", "assets,isDraft"],
        text=True,
        capture_output=True,
    )
    if existing.returncode:
        # Distinguish an absent release from authentication and network failures.
        subprocess.check_call(["gh", "api", f"repos/{dest_repo}", "--silent"])
        if "release not found" not in existing.stderr.lower() and "404" not in existing.stderr:
            raise SystemExit(existing.stderr)
        assets = []
        draft = True
    else:
        existing_release = json.loads(existing.stdout)
        assets = [item["name"] for item in existing_release["assets"]]
        draft = existing_release["isDraft"]
    version = tag[1:]
    required = {
        f"HermesLight-{version}-mac-arm64.dmg",
        f"HermesLight-{version}-mac-arm64.zip",
        f"HermesLight-{version}-linux-x64.AppImage",
        f"HermesLight-{version}-linux-arm64.AppImage",
        "SHA256SUMS",
    }
    return not draft and required.issubset(assets)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Resolve upstream Hermes Agent stable release metadata."
    )
    parser.add_argument(
        "--tag",
        default=os.environ.get("INPUT_TAG", ""),
        help="Upstream stable tag vX.Y.Z (empty = latest stable release)",
    )
    parser.add_argument(
        "--dest-repo",
        default=os.environ.get("DEST_REPO", ""),
        help="Destination GitHub repo (owner/name) to check for existing assets",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Print resolved metadata as JSON",
    )
    args = parser.parse_args()

    resolved = resolve_upstream(args.tag)
    result = dict(resolved)
    if args.dest_repo:
        skip = has_complete_release(resolved["tag"], args.dest_repo)
        result["skip"] = str(skip).lower()
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as out:
            for key, value in result.items():
                print(f"{key}={value}", file=out)
    if args.as_json:
        print(json.dumps(result, indent=2))
    elif "skip" in result:
        print(f"{result['tag']}: upstream {result['commit']}; already built: {result['skip'] == 'true'}")
    else:
        print(f"{result['tag']}: upstream {result['commit']}; claim {result['claim']}")


if __name__ == "__main__":
    main()
