import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_local  # noqa: E402
import resolve  # noqa: E402


class ResolveTests(unittest.TestCase):
    def test_resolve_upstream_selects_highest_matching_claim(self) -> None:
        responses = {
            "repos/NousResearch/hermes-agent/releases/latest": {"tag_name": "v0.23.6"},
            "repos/NousResearch/hermes-agent/releases/tags/v0.23.6": {
                "draft": False,
                "prerelease": False,
            },
            "repos/NousResearch/hermes-agent/git/ref/tags/v0.23.6": {
                "object": {"type": "tag", "sha": "tag-obj-sha"},
            },
            "repos/NousResearch/hermes-agent/git/tags/tag-obj-sha": {
                "object": {"type": "commit", "sha": "a" * 40},
            },
            "repos/NousResearch/hermes-agent/git/matching-refs/tags/rc.": [
                {
                    "ref": "refs/tags/rc.1-v0.23.6",
                    "object": {"type": "tag", "sha": "claim-1"},
                },
                {
                    "ref": "refs/tags/rc.2-v0.23.6",
                    "object": {"type": "tag", "sha": "claim-2"},
                },
                {
                    "ref": "refs/tags/rc.3-v0.23.6",
                    "object": {"type": "tag", "sha": "claim-wrong-commit"},
                },
            ],
            "repos/NousResearch/hermes-agent/git/tags/claim-1": {
                "object": {"type": "commit", "sha": "a" * 40},
            },
            "repos/NousResearch/hermes-agent/git/tags/claim-2": {
                "object": {"type": "commit", "sha": "a" * 40},
            },
            "repos/NousResearch/hermes-agent/git/tags/claim-wrong-commit": {
                "object": {"type": "commit", "sha": "b" * 40},
            },
        }
        with mock.patch.object(resolve, "github_api", side_effect=responses.__getitem__):
            result = resolve.resolve_upstream("")

        self.assertEqual(
            result,
            {
                "tag": "v0.23.6",
                "commit": "a" * 40,
                "claim": "rc.2-v0.23.6",
                "claim_object": "claim-2",
            },
        )

    def test_resolve_upstream_rejects_non_stable_tag(self) -> None:
        with self.assertRaises(SystemExit):
            resolve.resolve_upstream("v0.23.6-rc1")

    def test_resolve_upstream_rejects_prerelease(self) -> None:
        with mock.patch.object(
            resolve,
            "github_api",
            return_value={"draft": False, "prerelease": True},
        ):
            with self.assertRaises(SystemExit):
                resolve.resolve_upstream("v0.23.6")

    def test_github_api_falls_back_to_urllib_without_gh(self) -> None:
        fake_response = mock.MagicMock()
        fake_response.__enter__.return_value = io.BytesIO(json.dumps({"ok": True}).encode("utf-8"))
        with (
            mock.patch.object(resolve.shutil, "which", return_value=None),
            mock.patch.dict(os.environ, {"GH_TOKEN": "test-token"}, clear=False),
            mock.patch.object(resolve.urllib.request, "urlopen", return_value=fake_response) as urlopen_mock,
        ):
            data = resolve.github_api("repos/NousResearch/hermes-agent/releases/latest")

        self.assertEqual(data, {"ok": True})
        req = urlopen_mock.call_args.args[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer test-token")

    def test_github_api_falls_back_when_gh_not_authenticated(self) -> None:
        fake_response = mock.MagicMock()
        fake_response.__enter__.return_value = io.BytesIO(json.dumps({"ok": True}).encode("utf-8"))
        failed_gh = mock.Mock(returncode=1, stdout="", stderr="To get started with GitHub CLI, please run: gh auth login")
        with (
            mock.patch.object(resolve.shutil, "which", return_value="/usr/bin/gh"),
            mock.patch.object(resolve.subprocess, "run", return_value=failed_gh),
            mock.patch.object(resolve.urllib.request, "urlopen", return_value=fake_response),
        ):
            data = resolve.github_api("repos/NousResearch/hermes-agent/releases/latest")

        self.assertEqual(data, {"ok": True})


class BuildLocalTests(unittest.TestCase):
    def test_collect_installers_copies_matching_files_and_writes_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            upstream_dir = tmp_path / "upstream"
            release_src = upstream_dir / "apps" / "desktop" / "release"
            release_src.mkdir(parents=True)

            appimage = release_src / "HermesLight-0.23.6-linux-x64.AppImage"
            appimage.write_bytes(b"fake-appimage-payload")
            (release_src / "latest-linux.yml").write_text("ignored", encoding="utf-8")

            out_dir = tmp_path / "dist" / "v0.23.6"
            copied = build_local.collect_installers(upstream_dir, out_dir)

            self.assertEqual([p.name for p in copied], [appimage.name])
            self.assertFalse((out_dir / "latest-linux.yml").exists())
            expected_hash = hashlib.sha256(b"fake-appimage-payload").hexdigest()
            checksums = (out_dir / "SHA256SUMS").read_text(encoding="utf-8")
            self.assertEqual(checksums, f"{expected_hash}  {appimage.name}\n")

    def test_collect_installers_errors_when_no_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            upstream_dir = tmp_path / "upstream"
            (upstream_dir / "apps" / "desktop" / "release").mkdir(parents=True)
            with self.assertRaises(SystemExit):
                build_local.collect_installers(upstream_dir, tmp_path / "dist" / "v0.23.6")

    def test_detect_pinned_nodedir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            upstream_dir = tmp_path / "upstream"
            (upstream_dir / "pm").mkdir(parents=True)
            (upstream_dir / "pm" / "lock.json").write_text(
                json.dumps({"packages": {"node": {"version": "26.12.1"}}}),
                encoding="utf-8",
            )
            cache_dir = tmp_path / "cache"
            with (
                mock.patch.object(build_local.sys, "platform", "linux"),
                mock.patch.object(build_local.platform, "machine", return_value="x86_64"),
            ):
                detected = build_local._detect_pinned_nodedir(upstream_dir, cache_dir)
            self.assertEqual(detected, cache_dir / "tools" / "node-26.12.1-linux-x64")


if __name__ == "__main__":
    unittest.main()
