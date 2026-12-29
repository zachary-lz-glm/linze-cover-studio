"""Verify that the public Pages site stays in sync with the packaged skill."""

import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import prompts


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id":
                self.ids.append(value)
            elif key in ("href", "src"):
                self.links.append(value)


class Website(unittest.TestCase):
    def test_page_links(self):
        page = Page()
        page.feed((ROOT / "docs/index.html").read_text(encoding="utf-8"))
        self.assertEqual(len(page.ids), len(set(page.ids)))
        for link in page.links:
            if link.startswith("#scene-"):
                self.assertIn(int(link[7:]), range(1, 28))
            elif link.startswith("#"):
                self.assertIn(link[1:], page.ids)
            elif not link.startswith("https://"):
                self.assertTrue((ROOT / "docs" / urlsplit(link).path).is_file(), link)
        script = (ROOT / "docs/site.js").read_text(encoding="utf-8")
        for ref in re.findall(r'el\("([\w-]+)"\)', script):
            self.assertIn(ref, page.ids)
        for file in ("grain.svg", "mark.svg", "mic.svg"):
            ElementTree.parse(ROOT / "docs" / file)

    def test_site_uses_the_same_release(self):
        source = (ROOT / "docs/index.html").read_text(encoding="utf-8")
        release = re.search(r"local version='v([0-9.]+)'", (ROOT / "install.sh").read_text())[1]
        for name in ("site.css", "prompts.js", "site.js"):
            self.assertIn(name + "?v=" + release, source)
        self.assertIn(
            "/v" + release + "/install.sh | bash -s -- --studio",
            (ROOT / "docs/site.js").read_text(),
        )

    def test_downloads_badges_and_installers_agree(self):
        source = (ROOT / "docs/index.html").read_text(encoding="utf-8")
        runner = (ROOT / "install.sh").read_text(encoding="utf-8")
        version = re.search(r"local version='v([0-9.]+)'", runner)[1]
        short = version.rsplit(".", 1)[0]
        runtime = (ROOT / "skills/linze-cover-studio/scripts/runtime.py").read_text()
        self.assertIn(f'RELEASE = "{version}"', runtime)
        self.assertIn(f">V{short}</span>", source)
        self.assertIn(f">V {short}</text>", (ROOT / "docs/studio.svg").read_text())
        self.assertIn(f">{short}</span>", (ROOT / "skills/linze-prompts.html").read_text())
        page = Page()
        page.feed(source)
        base = "https://github.com/zachary-lz-glm/linze-cover-studio/releases/"
        self.assertIn(base + "tag/v" + version, page.links)
        for name in ("linze-cover-studio.zip", "linze-prompts.html", "SHA256SUMS.txt"):
            self.assertIn(f"{base}download/v{version}/{name}", page.links)
        for file in ("README.md", "docs/english.md", "docs/install.md"):
            doc = (ROOT / file).read_text(encoding="utf-8")
            self.assertIn(f"/v{version}/install.sh | bash -s -- --studio", doc)
            self.assertIn(f"download/v{version}/linze-cover-studio.zip", doc)

    def test_shared_scenes_keep_their_identity_when_catalog_order_changes(self):
        js = (ROOT / "docs/site.js").read_text(encoding="utf-8")
        mapping = json.loads(re.search(r"const sceneIndex = (\{.*?\});", js, re.DOTALL)[1])
        catalog = prompts.catalog(ROOT / "skills/linze-cover-studio")
        self.assertEqual(set(mapping), {row["title"] for row in catalog})
        self.assertEqual({value[0] for value in mapping.values()}, set(range(1, 28)))
        self.assertTrue(all(value[1].strip() for value in mapping.values()))
        self.assertEqual(mapping["两个人唱，镜头跟着接唱走"][0], 2)
        self.assertEqual(mapping["做一组同响度试听"][0], 11)
        self.assertEqual(mapping["只重做竖屏运镜"][0], 14)
        self.assertEqual(mapping["只选封面时刻，先别排字"][0], 15)
        self.assertEqual(mapping["换电脑后查两次导出是否一致"][0], 26)
        self.assertEqual(mapping["比两个开头，挑能留住人的那句"][0], 27)

    def test_catalog_in_sync(self):
        self.assertEqual(
            (ROOT / "docs/prompts.js").read_text(encoding="utf-8"),
            prompts.website_data(ROOT / "skills/linze-cover-studio"),
        )

    def test_installer_matches_documentation(self):
        script = (ROOT / "docs/site.js").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for cmd in re.findall(r"^((?:curl|npx) [^\n]+)", readme, re.MULTILINE):
            self.assertIn(cmd, script)
