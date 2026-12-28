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
        self.assertEqual(len(members), 45)
        self.assertEqual(len(json.loads(members["files.json"])), 38)
        for path in members:
            self.assertNotIn("..", Path(path).parts)
            self.assertNotIn(
                Path(path).suffix.lower(),
                {".wav", ".mp3", ".mp4", ".m4a", ".mov", ".th", ".task", ".pem", ".env"},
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
