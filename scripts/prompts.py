"""Refresh the offline page from the canonical Markdown. No network, UI or model calls."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = '<script id="catalog" type="application/json">'
END = "</script>"


def catalog(skill):
    source = (skill / "references/prompts.md").read_text(encoding="utf-8")
    out = []
    parts = re.split(r"^## (.+)$", source, flags=re.MULTILINE)
    for group, chunk in zip(parts[1::2], parts[2::2], strict=True):
        blocks = re.split(r"^### (.+)$", chunk, flags=re.MULTILINE)
        for title, block in zip(blocks[1::2], blocks[2::2], strict=True):
            match = re.fullmatch(
                r"带上　(.+)\n\n拿到　(.+)\n\n```text\n\$linze-cover-studio (.+)\n```",
                block.strip(),
            )
            if not match:
                raise ValueError("场景格式不完整 " + title)
            given, result, text = match.groups()
            out.append(
                {"group": group, "title": title, "given": given, "result": result, "text": text}
            )
    if not out or len({r["title"] for r in out}) != len(out) or len(out) != source.count("```text"):
        raise ValueError("请检查使用场景与重复标题")
    return out


def refresh(skill, html, verify=False):
    records = catalog(skill)
    expected = "$linze-cover-studio " + records[0]["text"]
    interface = (skill / "agents/openai.yaml").read_text(encoding="utf-8")
    if 'default_prompt: "' + expected + '"' not in interface:
        raise ValueError("界面默认提示与场景首句不一致")
    for doc in (skill / "references/installation.md", html.parent / "先读我.txt"):
        if expected not in doc.read_text(encoding="utf-8"):
            raise ValueError("首句未同步 " + doc.name)
    page = html.read_text(encoding="utf-8")
    if page.count(START) != 1:
        raise ValueError("找不到场景数据")
    head, rest = page.split(START)
    _, tail = rest.split(END, 1)
    runtime = (skill / "scripts/runtime.py").read_text(encoding="utf-8")
    version = re.search(r'^RELEASE\s*=\s*"(\d+\.\d+)\.\d+"', runtime, re.MULTILINE)
    if not version:
        raise ValueError("无法确认工作室版本")
    head, count = re.subn(
        r'(<span class="num muted">)\d+\.\d+(</span>)', lambda m: m[1] + version[1] + m[2], head
    )
    if count != 1:
        raise ValueError("请核对提示词页面版本位置")
    data = json.dumps(records, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    updated = head + START + data + END + tail
    if page != updated:
        if verify:
            raise ValueError("请同步离线提示词页")
        html.write_text(updated, encoding="utf-8", newline="\n")
    return len(records)


def website_data(skill):
    text = json.dumps(catalog(skill), ensure_ascii=False, indent=2)
    return "const scenes = " + text + ";\n"


if __name__ == "__main__":
    (ROOT / "docs/prompts.js").write_text(
        website_data(ROOT / "skills/linze-cover-studio"), encoding="utf-8", newline="\n"
    )
    print(refresh(ROOT / "skills/linze-cover-studio", ROOT / "skills/linze-prompts.html"))
