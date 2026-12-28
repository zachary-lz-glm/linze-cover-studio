"""Verify that the public Pages site stays in sync with the packaged skill."""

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
                self.assertIn(int(link[7:]), range(1, 27))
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
