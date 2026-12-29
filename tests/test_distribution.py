"""Distribution checks with no artist files, installs or network calls."""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_release as release


class Distribution(unittest.TestCase):
    def test_exact_manifest(self):
        members = release.contents()
        self.assertEqual(len(members), 122)
        self.assertEqual(len(json.loads(members["files.json"])), 112)
        for path in members:
            self.assertNotIn("..", Path(path).parts)
            self.assertNotIn(
                Path(path).suffix.lower(),
                {".wav", ".mp3", ".mp4", ".m4a", ".mov", ".th", ".task", ".pem", ".env"},
            )

    def test_upstream_pins_and_no_artist_caches(self):
        files = release.contents()
        root = "linze-cover-studio/"
        s = root + "scripts/"
        for name in ("owner.json", "owner-pack.json", "personal.md", "linze-gpu"):
            self.assertFalse(any(Path(p).name == name for p in files))
        self.assertFalse(
            any(p.endswith((".pkg", ".otproj", ".zip", ".dmg", ".a", ".dylib")) for p in files)
        )
        voice = files[s + "locks/vocal-assets.json"]
        self.assertEqual(len(json.loads(voice)), 46)
        self.assertIn(hashlib.sha256(voice).hexdigest(), files[s + "voicekit.py"].decode())
        for group, n in (("mac-build", 12), ("vocal-mac", 43), ("optical-mac", 2)):
            pins = json.loads(files[s + "locks/" + group + ".json"])
            self.assertEqual(len(pins), n)
            for url, digest in pins.values():
                self.assertTrue(url.startswith("https://"))
                self.assertRegex(digest, "^[0-9a-f]{64}$")
        self.assertIn("--studio", (ROOT / "install.sh").read_text())
        for runner in ["Start-Mac.command", "完整安装-Mac.command", "install.py"]:
            self.assertIn("--studio", files[runner].decode())
        self.assertIn("--require-studio", files["install.py"].decode())

    def test_only_the_pinned_voice_files_and_public_optics_are_bundled(self):
        files = release.contents()
        root = "linze-cover-studio/"
        pins = json.loads(files[root + "scripts/locks/vocal-assets.json"])
        original = {
            root + "assets/voice/" + name: entry["sha256"]
            for name, entry in pins.items()
            if name.startswith("renaissance/")
        }
        self.assertEqual(len(original), 7)
        self.assertIn(root + "assets/voice/renaissance/LICENSE", original)
        actual = {
            key: hashlib.sha256(raw).hexdigest()
            for key, raw in files.items()
            if key.startswith(root + "assets/voice/")
        }
        self.assertEqual(actual, original)
        self.assertIn(root + "assets/beauty/RVM-LICENSE.txt", files)
        self.assertFalse(any("rvm_mobilenetv3" in path or "offline/" in path for path in files))
        for family in ("mashanzheng", "notoserifsc"):
            prefix = root + "assets/performance/" + family + "/"
            self.assertIn(prefix + "OFL.txt", files)
            self.assertEqual(sum(f.startswith(prefix) and f.endswith(".ttf") for f in files), 1)

    def test_scenario_sources(self):
        from prompts import catalog

        records = catalog(release.SKILL)
        self.assertEqual(len(records), 27)
        self.assertEqual(len({row["group"] for row in records}), 6)
        self.assertEqual(len({row["text"] for row in records}), 27)
        for entry in records:
            self.assertTrue(all(v.strip() for v in entry.values()))
        primary = "$linze-cover-studio " + records[0]["text"]
        self.assertIn(primary, (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(
            release.refresh(release.SKILL, release.KITS / "linze-prompts.html", verify=True), 27
        )

    def test_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "studio.zip"
            release.build(target)
            actual = hashlib.sha256(target.read_bytes()).hexdigest()
            self.assertIn(actual, (ROOT / "install.sh").read_text())
            with zipfile.ZipFile(target) as archive:
                for key in (
                    "Start-Mac.command",
                    "完整安装-Mac.command",
                    "一键剪片.command",
                    "start-linux.sh",
                    "linze-cover-studio/scripts/studio",
                ):
                    self.assertTrue(
                        archive.getinfo("Linze-Studio/" + key).external_attr >> 16 & 0o100
                    )
            with self.assertRaises(FileExistsError):
                release.build(target)

    def test_relative_links(self):
        for md in ROOT.rglob("*.md"):
            if ".git" in md.parts:
                continue
            for ref in re.findall(r"\]\(([^)]+)\)", md.read_text(encoding="utf-8")):
                if ref.startswith(("https://", "#")):
                    continue
                item = (md.parent / ref.split("#")[0]).resolve()
                self.assertTrue(item.is_relative_to(ROOT) and item.is_file(), (md.name, ref))

    @unittest.skipUnless(sys.platform in {"linux", "darwin"}, "Unix launcher")
    def test_truncated_file_fails_before_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "broken.zip"
            src.write_bytes(b"truncated")
            proc = subprocess.run(
                ["bash", str(ROOT / "install.sh"), "--file=" + str(src)],
                env={"HOME": tmp, "TMPDIR": tmp, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
                check=False,
                capture_output=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((Path(tmp) / ".linze-cover-studio").exists())
            self.assertEqual(list(Path(tmp).iterdir()), [src])


if __name__ == "__main__":
    unittest.main()
