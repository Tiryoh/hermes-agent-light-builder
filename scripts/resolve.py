import json
import os
import re
import subprocess


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


upstream = "NousResearch/hermes-agent"
tag = os.environ["INPUT_TAG"].strip()
if not tag:
    tag = json.loads(gh("api", f"repos/{upstream}/releases/latest"))["tag_name"]
if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
    raise SystemExit("Only stable upstream tags vX.Y.Z are supported")
release = json.loads(gh("api", f"repos/{upstream}/releases/tags/{tag}"))
if release["draft"] or release["prerelease"]:
    raise SystemExit("The upstream release must be a published stable release")
ref = json.loads(gh("api", f"repos/{upstream}/git/ref/tags/{tag}"))["object"]
while ref["type"] == "tag":
    ref = json.loads(gh("api", f"repos/{upstream}/git/tags/{ref['sha']}"))["object"]
if ref["type"] != "commit":
    raise SystemExit("The release tag does not resolve to a commit")
commit = ref["sha"]
refs = json.loads(gh("api", f"repos/{upstream}/git/matching-refs/tags/rc."))
claims = []
for item in refs:
    name = item["ref"].removeprefix("refs/tags/")
    match = re.fullmatch(rf"rc\.(\d+)-{re.escape(tag)}", name)
    if not match or item["object"]["type"] != "tag":
        continue
    obj = json.loads(gh("api", f"repos/{upstream}/git/tags/{item['object']['sha']}"))
    if obj["object"]["type"] == "commit" and obj["object"]["sha"] == commit:
        claims.append((int(match[1]), name, item["object"]["sha"]))
if not claims:
    raise SystemExit("No annotated release claim points to the release commit")
_, claim, claim_object = max(claims)
existing = subprocess.run(["gh", "release", "view", tag, "--repo", os.environ["DEST_REPO"], "--json", "assets,isDraft"], text=True, capture_output=True)
if existing.returncode:
    # Distinguish an absent release from authentication and network failures.
    subprocess.check_call(["gh", "api", f"repos/{os.environ['DEST_REPO']}", "--silent"])
    if "release not found" not in existing.stderr.lower() and "404" not in existing.stderr:
        raise SystemExit(existing.stderr)
    assets = []
    draft = True
else:
    existing_release = json.loads(existing.stdout)
    assets = [item["name"] for item in existing_release["assets"]]
    draft = existing_release["isDraft"]
version = tag[1:]
required = {f"HermesLight-{version}-mac-arm64.dmg", f"HermesLight-{version}-mac-arm64.zip", f"HermesLight-{version}-linux-x64.AppImage", f"HermesLight-{version}-linux-arm64.AppImage", "SHA256SUMS"}
skip = not draft and required.issubset(assets)
with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
    for key, value in {"tag": tag, "commit": commit, "claim": claim, "claim_object": claim_object, "skip": str(skip).lower()}.items():
        print(f"{key}={value}", file=out)
print(f"{tag}: upstream {commit}; already built: {skip}")
