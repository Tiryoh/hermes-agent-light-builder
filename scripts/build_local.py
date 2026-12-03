#!/usr/bin/env python3
"""Build Hermes Light installers locally from a published upstream stable release."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from resolve import UPSTREAM_REPO, resolve_upstream  # noqa: E402

REPO_ROOT = SCRIPTS_DIR.parent
INSTALLER_PATTERNS = (
    "HermesLight-*.dmg",
    "HermesLight-*.zip",
    "HermesLight-*.AppImage",
)
SUPPORTED_PLATFORMS = ("darwin", "linux")


def run(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    print(f"+ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=cwd, env=env, check=True)


def check_environment() -> None:
    if sys.platform not in SUPPORTED_PLATFORMS:
        raise SystemExit(
            f"Unsupported platform {sys.platform!r}. Local builds support macOS (darwin) and Linux."
        )
    if not shutil.which("git"):
        raise SystemExit("git is required on PATH.")
    if sys.platform == "linux" and shutil.which("dpkg-query"):
        def _dpkg_installed(pkg: str) -> bool:
            res = subprocess.run(
                ["dpkg-query", "-W", "-f=${Status}", pkg],
                text=True,
                capture_output=True,
            )
            return res.returncode == 0 and "install ok installed" in res.stdout

        missing: list[str] = [
            pkg for pkg in ("libx11-dev", "libxi-dev") if not _dpkg_installed(pkg)
        ]
        if not any(_dpkg_installed(pkg) for pkg in ("libfuse2t64", "libfuse2")):
            missing.append("libfuse2t64")
        if missing:
            print(
                "Warning: missing Linux build packages: "
                + ", ".join(missing)
                + "\nInstall them on Ubuntu/Debian with:\n"
                + "  sudo apt-get update && sudo apt-get install -y libx11-dev libxi-dev libfuse2t64",
                file=sys.stderr,
                flush=True,
            )


def prepare_upstream(
    upstream_dir: Path,
    *,
    tag: str,
    commit: str,
    claim: str,
    clean: bool = False,
    upstream_repo: str = UPSTREAM_REPO,
) -> None:
    remote_url = f"https://github.com/{upstream_repo}.git"
    if not (upstream_dir / ".git").exists():
        upstream_dir.mkdir(parents=True, exist_ok=True)
        run(["git", "init"], cwd=upstream_dir)
        run(["git", "remote", "add", "origin", remote_url], cwd=upstream_dir)
    else:
        run(["git", "remote", "set-url", "origin", remote_url], cwd=upstream_dir)

    shallow_fetch = [
        "git",
        "fetch",
        "--depth=1",
        "--no-tags",
        "origin",
        commit,
        f"+refs/tags/{tag}:refs/tags/{tag}",
        f"+refs/tags/{claim}:refs/tags/{claim}",
    ]
    print(f"+ {' '.join(shallow_fetch)}", flush=True)
    fetch_result = subprocess.run(shallow_fetch, cwd=upstream_dir)
    if fetch_result.returncode != 0:
        print("Shallow fetch failed; falling back to full tag fetch...", flush=True)
        run(["git", "fetch", "--tags", "--force", "origin"], cwd=upstream_dir)

    run(["git", "checkout", "--force", "--detach", commit], cwd=upstream_dir)
    run(["git", "reset", "--hard", commit], cwd=upstream_dir)
    run(["git", "clean", "-fdx" if clean else "-fd"], cwd=upstream_dir)


def _detect_pinned_nodedir(upstream_dir: Path, cache_dir: Path) -> Path | None:
    lock_path = upstream_dir / "pm" / "lock.json"
    if not lock_path.is_file():
        return None
    try:
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        version = lock_data["packages"]["node"]["version"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(version, str) or not version:
        return None
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        arch = "arm64"
    elif machine in ("x86_64", "amd64", "x64"):
        arch = "x64"
    else:
        return None
    if sys.platform == "darwin":
        target = f"darwin-{arch}"
    elif sys.platform == "linux":
        target = f"linux-{arch}"
    else:
        return None
    return cache_dir / "tools" / f"node-{version}-{target}"


def run_desktop_build(
    upstream_dir: Path,
    *,
    tag: str,
    claim: str,
    claim_object: str,
    job_dir: Path,
    cache_dir: Path,
    clean: bool,
) -> None:
    job_dir.parent.mkdir(parents=True, exist_ok=True)
    cache_dir.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(
        {
            "RELEASE_CLAIM_TAG": claim,
            "RELEASE_CLAIM_OBJECT": claim_object,
            "RELEASE_TAG": tag,
            "CSC_IDENTITY_AUTO_DISCOVERY": "false",
        }
    )
    if "npm_config_nodedir" not in env:
        nodedir = _detect_pinned_nodedir(upstream_dir, cache_dir)
        if nodedir is not None:
            env["npm_config_nodedir"] = str(nodedir)
    cmd = [
        sys.executable,
        "scripts/bundles/desktop.py",
        "--tag",
        tag,
        "--variant",
        "light",
        "--work",
        str(job_dir),
        "--cache",
        str(cache_dir),
    ]
    if clean:
        cmd.append("--clean")
    run(cmd, cwd=upstream_dir, env=env)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_installers(upstream_dir: Path, release_out_dir: Path) -> list[Path]:
    release_src_dir = upstream_dir / "apps" / "desktop" / "release"
    if not release_src_dir.is_dir():
        raise SystemExit(f"Expected release output directory not found: {release_src_dir}")

    matched: list[Path] = []
    for pattern in INSTALLER_PATTERNS:
        matched.extend(p for p in release_src_dir.glob(pattern) if p.is_file())
    matched = sorted(set(matched), key=lambda p: p.name)
    if not matched:
        raise SystemExit(f"No HermesLight installer artifacts found in {release_src_dir}")

    release_out_dir.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for src in matched:
        dst = release_out_dir / src.name
        shutil.copy2(src, dst)
        copied.append(dst)

    all_installers: list[Path] = []
    for pattern in INSTALLER_PATTERNS:
        all_installers.extend(p for p in release_out_dir.glob(pattern) if p.is_file())
    all_installers = sorted(set(all_installers), key=lambda p: p.name)

    checksums_path = release_out_dir / "SHA256SUMS"
    lines = [f"{sha256_file(item)}  {item.name}" for item in all_installers]
    checksums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return copied


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build Hermes Light locally from a published upstream stable release."
    )
    parser.add_argument(
        "--tag",
        default="",
        help="Upstream stable tag such as v0.23.6 (default: latest stable release)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "dist",
        help="Directory where dist/<tag>/ artifacts are written (default: ./dist)",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=REPO_ROOT / ".local-build",
        help="Directory for upstream checkout, build workspace, and toolchain cache (default: ./.local-build)",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Pass --clean to upstream desktop.py before building",
    )
    parser.add_argument(
        "--resolve-only",
        action="store_true",
        help="Resolve and print upstream release metadata without building",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    resolved = resolve_upstream(args.tag)
    if args.resolve_only:
        print(json.dumps(resolved, indent=2))
        return

    check_environment()
    tag = resolved["tag"]
    commit = resolved["commit"]
    claim = resolved["claim"]
    claim_object = resolved["claim_object"]

    work_dir = args.work_dir.resolve()
    output_dir = args.output_dir.resolve()
    upstream_dir = work_dir / "upstream"
    job_dir = work_dir / "job"
    cache_dir = work_dir / "cache"
    release_out_dir = output_dir / tag

    print(f"Resolved {tag}: commit={commit}, claim={claim}", flush=True)
    prepare_upstream(upstream_dir, tag=tag, commit=commit, claim=claim, clean=args.clean)
    run_desktop_build(
        upstream_dir,
        tag=tag,
        claim=claim,
        claim_object=claim_object,
        job_dir=job_dir,
        cache_dir=cache_dir,
        clean=args.clean,
    )
    copied = collect_installers(upstream_dir, release_out_dir)

    print(f"\nBuild complete! Artifacts written to {release_out_dir}:")
    for path in copied:
        print(f"  - {path.name}")
    print("  - SHA256SUMS")


if __name__ == "__main__":
    main()
