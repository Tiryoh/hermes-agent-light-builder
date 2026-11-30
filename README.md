# Hermes Light Builder

Unofficial macOS Apple Silicon and Linux x64/ARM64 Light builds from published upstream stable releases.

This project is not affiliated with Nous Research.

## Usage

1. Run **Actions → Build Hermes Light → Run workflow**.
2. Leave `tag` empty for the latest stable release, or enter a published tag such as `v0.23.3`.

Workflow behavior:

- If all expected assets are already present, the workflow skips the build.
- Incomplete releases are rebuilt and their assets are replaced.
- The workflow creates a release and tag in this repository and records the upstream commit in the release notes.

## Notes

- The tag in this repository identifies the builder revision, not the upstream commit.
- Installers are unsigned or ad-hoc signed, and macOS builds are not notarized.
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
