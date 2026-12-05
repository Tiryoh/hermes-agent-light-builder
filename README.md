# Hermes Light Builder

Unofficial macOS Apple Silicon and Linux x64/ARM64 Light builds from published upstream stable releases.

This project is not affiliated with Nous Research.

## Installing on macOS

This project only automates building unofficial installers and does not sign or notarize macOS binaries. If you require signed and notarized builds, please wait for official upstream releases.

Because the macOS builds are unsigned and not notarized, Gatekeeper may show:

> "Hermes Light" is damaged and can't be opened. You should move it to the Trash.

After copying `Hermes Light.app` to `/Applications`, clear the quarantine attribute in Terminal:

```bash
xattr -cr "/Applications/Hermes Light.app"
```

## Usage

### GitHub Actions

1. Run **Actions → Build Hermes Light → Run workflow**.
2. Leave `tag` empty for the latest stable release, or enter a published tag such as `v0.23.3`.

Workflow behavior:

- If all expected assets are already present, the workflow skips the build.
- Incomplete releases are rebuilt and their assets are replaced.
- The workflow creates a release and tag in this repository and records the upstream commit in the release notes.

### Local build

Requirements:

- Python 3 and `git`
- macOS or Linux
- On Ubuntu/Debian, install the Linux build dependencies:

  ```bash
  sudo apt-get update && sudo apt-get install -y libx11-dev libxi-dev libfuse2t64
  ```

- Optional: authenticated `gh` CLI or `GH_TOKEN` to avoid GitHub API rate limits.

Run the local build script:

```bash
# Build the latest published stable release
python3 scripts/build_local.py

# Build a specific published stable tag
python3 scripts/build_local.py --tag v0.23.6

# Resolve upstream metadata without building
python3 scripts/build_local.py --resolve-only
```

Local build output and options:

- Installers and `SHA256SUMS` are written to `dist/<tag>/` (override with `--output-dir`).
- Upstream checkout, job files, and toolchains are cached under `.local-build/` (override with `--work-dir`, or pass `--clean` to clear previous build outputs).
- Builds produce installers for the current host platform only (`dmg`/`zip` on macOS, `AppImage` on Linux).

## Notes

- The tag in this repository identifies the builder revision, not the upstream commit.
- Installers are unsigned or ad-hoc signed, and macOS builds are not notarized (see [Installing on macOS](#installing-on-macos)).
- Updates are manual; the upstream application may still attempt to start a local backend.

## Upstream contract & permissions

- The upstream stable builder currently requires an annotated `rc.N-vX.Y.Z` claim pointing at the release commit.
- The resolver selects the highest matching claim and fails clearly if upstream changes this contract.
- Release publishing requires Actions write access to repository contents.

## Hermes Agent license

[Hermes Agent](https://github.com/NousResearch/hermes-agent) is licensed under the [MIT License](https://github.com/NousResearch/hermes-agent/blob/main/LICENSE).
Copyright (c) 2025 Nous Research.

The MIT license requires the copyright and permission notices to be included in copies or substantial portions of the software.
Third-party components included in the builds may have their own licenses.
