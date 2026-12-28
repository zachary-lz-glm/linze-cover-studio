"""Local draft checks and explicit allow-list packaging. No publishing API."""

import hashlib
import json
import re
import shutil
import unicodedata
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from studio import extra, load, local, need, newdir, probe

# Warning signs prompt a rewrite, never certify how natural a post sounds.
PATTERNS = [
    (
        "制作说明混进正文",
        r"后期.{0,10}(伴奏|调音|修音|混音)|重新混音|修音精修|无损母带|连续.{0,4}(副歌|首发)|[0-9]+\s*(LUFS|dBTP)|从.{0,10}(副歌|主歌)开始.{0,12}(留到|唱到|剪到)",
    ),
    (
        "在解说画面",
        r"我把手|手又按回|伸出.{0,3}手|话筒.{0,3}(放下|递过去)|唱到.{0,12}(时候|时|那一刻).{0,12}(手|胸口|转身|麦克风|俯身)",
    ),
    (
        "替听者解释歌词",
        r"两个人都在问|谁也没.{0,3}答案|原来.{0,12}才是|唱的不是|听懂.{0,6}的人|成年人.{0,4}(崩溃|体面)|每个字都|后劲太大",
    ),
    (
        "生硬玩梗或套互动",
        r"逛.{1,5}的都算|多唱.{0,8}喘口气|.{1,10}还带动作|评论区.{0,6}(告诉|打出|集合|扣)|你给.{0,3}几分|猜猜.{0,5}(是谁|哪首)",
    ),
    (
        "需要事实依据",
        r"路人.{0,5}(哭|听呆|惊呆)|全场.{0,5}(静|沸腾|泪目|合唱)|万人合唱|第一次.{0,3}(登台|唱)|一遍过",
    ),
    ("和制作事实可能冲突", r"纯干声|无修音|零修音|完全没修|不插电|清唱|没有伴奏|原唱本人"),
    (
        "作者介绍或宣传套话",
        r"大家好.{0,3}我是|^我是.{1,6}(?:[，。！]|$)|今天给大家带来|欢迎.{0,3}(点赞|关注)|家人们谁懂|宝子们|建议戴上耳机",
    ),
]
PRIVATE = re.compile(
    r"(?:https?://|file://|/Volumes/|/Users/|/home/|[a-z]:[\\/]|\\\\[^\\]+\\|xsec_token|access_token|[?&]token=|BEGIN PRIVATE KEY)",
    re.IGNORECASE,
)
INSTRUCTIONS = re.compile(
    r"【(?:正文|标题|笔记标题|首评|备用|复制)|(?:复制到|不要复制|以下不用|标题栏|粘贴到|(?:记得|记住|需要|稍后|此处|这里|这句).{0,4}(?:替换|改成|填写)|操作步骤|备用方案|短标题栏|发布前检查|点击复制|待填写|\{\{[^{}]+\}\})"
)
PLATFORMS = ("xhs", "douyin")


def norm(t):
    return "".join(ch.casefold() for ch in unicodedata.normalize("NFKC", t) if ch.isalnum())


def field_text(value, field):
    need(isinstance(value, str), f"{field} 必须是字符串")
    value = unicodedata.normalize("NFC", value.replace("\r\n", "\n")).strip()
    stripped = "".join(ch for ch in value if unicodedata.category(ch) not in {"Cf", "Cc"})
    need(
        not any(unicodedata.category(ch) == "Cf" and ch != "\u200d" for ch in value),
        "请去掉不可见分隔符再核对",
    )
    need(
        not (PRIVATE.search(stripped) or INSTRUCTIONS.search(stripped)),
        f"{field} 含内部提示、链接或私密信息",
    )
    need(
        not any(unicodedata.category(ch) == "Cc" and ch != "\n" for ch in value),
        f"{field} 含控制字符",
    )
    return value


def check_copy(name, cfg, song):
    needed = {"title", "text", "tags", "quotes", "video", "cover", "captions"}
    need(
        isinstance(cfg, dict) and not set(cfg) - needed,
        f"请核对 {name} 字段，只接收可直接粘贴的文字和明确素材路径",
    )
    title = field_text(cfg.get("title", ""), "标题")
    text = field_text(cfg.get("text", ""), "正文")
    need(
        "\n" not in title and "#" not in title + text,
        "标题单行，话题单独放 tags，不在文字中重复填写",
    )
    need(name != "xhs" or title, "小红书需要单独标题")
    tags = cfg.get("tags", [])
    need(isinstance(tags, list), "tags 是数组")
    tags = [field_text(t, "话题").lstrip("#").strip() for t in tags]
    need(all(t and not re.search(r"[\s#]", t) for t in tags), "单个话题不能空白、含空格或多个标签")
    need(len(set(map(norm, tags))) == len(tags), "发现重复话题")
    body = "\n\n".join(part for part in (text, " ".join("#" + x for x in tags)) if part)
    need(body, f"{name} 缺少正文或话题")
    warnings = []
    words = title + "\n" + text
    for issue, pattern in PATTERNS:
        if re.search(pattern, words, re.IGNORECASE | re.MULTILINE):
            warnings.append(issue)
    if (
        title
        and text
        and (norm(title) == norm(text) or (len(norm(title)) >= 7 and norm(title) in norm(text)))
    ):
        warnings.append("标题和正文重复")
    if name == "xhs" and len(title) > 20:
        warnings.append("标题较长，检查手机截断")
    if len(text) > 58 or len(text.splitlines()) > 3:
        warnings.append("复查是否真有需要展开的经历")
    if len(tags) > 5:
        warnings.append("删掉与这条演唱关系弱的话题")
    if norm(song) not in norm(title + body):
        warnings.append("歌名未出现，请核对封面与话题")
    quotes = cfg.get("quotes", [])
    need(
        isinstance(quotes, list)
        and all(
            isinstance(q, str) and norm(q) and (norm(q) in norm(title) or norm(q) in norm(text))
            for q in quotes
        ),
        "引用须逐项出现在本平台的标题或正文中",
    )
    return {
        "title": title,
        "body": body,
        "warnings": warnings,
        "quotes": quotes,
        "title_chars": len(title),
        "prose_chars": len(text),
    }


def files_for(root, fields):
    for name in PLATFORMS:
        if name not in fields:
            continue
        for field in ("video", "cover"):
            yield name, field, local(root / fields[name][field])


def verify_media(root, config):
    from PIL import Image

    pairs = {}
    for name, field, p in files_for(root, config):
        need(
            not re.search(
                "原唱参考|原唱音轨|试听|练唱|复盘|盲听|对听|导唱|私密|私人|请勿上传|关闭独立垫音|对比版",
                str(p),
            ),
            f"拒绝将私人或对比材料作为 {name} 发布件",
        )
        if field == "video":
            info = probe(p)
            need(
                p.suffix.lower() == ".mp4"
                and "video" in info
                and info["upright"] == [1080, 1920]
                and len(info["audio"]) == 1,
                "需要明确选定的 1080×1920 单音轨 MP4",
            )
            need(
                info["video"]["codec_name"] == "h264" and info["audio"][0]["codec_name"] == "aac",
                "先确认最终 H.264/AAC 成片",
            )
        else:
            with Image.open(p) as im:
                need(
                    im.format in ("JPEG", "PNG")
                    and p.suffix.lower()
                    in ((".jpg", ".jpeg") if im.format == "JPEG" else (".png",)),
                    "需要格式与扩展名一致的 JPG 或 PNG",
                )
                w, h = im.size
                need(im.getexif().get(274, 1) == 1, "先确认封面 EXIF 方向并转正")
                need(not im.getexif().get(34853), "封面含地理位置元数据，请先处理")
                need(
                    (4 * w == 3 * h if name == "xhs" else 16 * w == 9 * h),
                    "本工作室默认封面为小红书 3:4、抖音 9:16，明确另指定时单独处理",
                )
                im.load()
        pairs[name, field] = p
    return pairs


def materialize(folder, copy, pairs, media_signatures):
    # Never enumerate the source folders or include the input JSON / private references.
    actions = []
    for i, name in enumerate(PLATFORMS, 1):
        if name not in copy:
            continue
        channel = "小红书" if name == "xhs" else "抖音"
        prefix = f"0{i}_{channel}/"
        for field, base in [("video", "01_视频"), ("cover", "02_封面")]:
            src = pairs[name, field]
            actions.append((prefix + base + src.suffix.lower(), src))
        if copy[name]["title"]:
            label = "标题" if name == "xhs" else "短标题_有单独栏再填"
            actions.append((prefix + "03_" + label + ".txt", copy[name]["title"]))
        actions.append(
            (
                prefix + ("04_正文与话题" if name == "xhs" else "04_描述与话题") + ".txt",
                copy[name]["body"],
            )
        )
    actions.append(
        (
            "00_先看这里.txt",
            "按平台进对应文件夹，选 01 视频和 02 封面。\n"
            + ("小红书标题、正文分开复制。\n" if "xhs" in copy else "")
            + ("抖音先复制描述，只有页面另给标题栏时才用短标题。\n" if "douyin" in copy else "")
            + "保留原视频声音和已烧入的字幕，别重复套音乐或字幕。确认话题没有重复，封面预览没挡脸。\n听开头、高潮和收尾。按实际情况填写声明，核对歌曲、伴奏和出镜者许可再决定是否发布。\n",
        )
    )
    target = newdir(folder)
    with ZipFile(
        target / "手机发帖包.zip", "x", compression=ZIP_DEFLATED, compresslevel=1
    ) as bundle:
        for label, data in actions:
            out = target / "手机发帖包" / label
            out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if isinstance(data, Path):
                shutil.copyfile(data, out)
                need(digest(out) == media_signatures[data], "现有成片或封面复制时发生了变化")
            else:
                out.write_text(data, encoding="utf-8")
            bundle.write(out, label)
    with ZipFile(target / "手机发帖包.zip") as check:
        need(
            check.testzip() is None and check.namelist() == [x[0] for x in actions],
            "发布包清单核对失败",
        )
        for path, item in actions:
            if isinstance(item, str):
                need(check.read(path).decode("utf-8") == item, "包内正文和审核稿不一致")
    return str(target / "手机发帖包.zip")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def binding(song, channel, assets):
    # Content identity, independent of filename or text revisions.
    data = json.dumps([song, channel, assets], ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


def posting(a):
    path = local(a.recipe)
    config = load(path)
    need(
        isinstance(config, dict)
        and "song" in config
        and bool(set(config) & set(PLATFORMS))
        and set(config) <= {"song", *PLATFORMS},
        "填写 song 和要交付的 xhs 或 douyin，私人说明不入包",
    )
    song = field_text(config["song"], "歌名")
    need(norm(song), "歌名不能为空")
    results = {name: check_copy(name, config[name], song) for name in PLATFORMS if name in config}
    verifying = bool(a.out or a.verify or getattr(a, "lock", None))
    locked = load(a.lock) if getattr(a, "lock", None) else None
    if locked is not None:
        need(
            isinstance(locked, dict)
            and locked.get("song") == song
            and isinstance(locked.get("asset_ids"), dict),
            "核对记录不属于这首歌",
        )
    if a.out:
        need(
            locked is not None,
            "打包前先用 --verify 保存本机素材清单，核对画面和唱词后用 --lock 引用该清单",
        )
    media = verify_media(path.parent, config) if verifying else {}
    files = {p: digest(p) for p in set(media.values())}
    ids = {}
    for name, row in results.items():
        cfg = config[name]
        has_subs = bool(cfg.get("captions"))
        need(not row["quotes"] or has_subs, "引用实唱短句时，提供对应版本的现场字幕")
        clip_len = None
        if verifying:
            vp = media[name, "video"]
            assets = {field: files[media[name, field]] for field in ("video", "cover")}
            clip_len = probe(vp)["duration"]
            row["duration_s"] = clip_len
            row["media_format"] = "checked"
            if has_subs:
                assets["captions"] = digest(local(path.parent / cfg["captions"]))
            ids[name] = binding(song, name, assets)
            if locked is not None:
                need(
                    locked["asset_ids"].get(name) == ids[name],
                    f"{name} 的视频、封面或字幕与核过的版本不同。找回已核文件或按新版本重新复核",
                )
        if has_subs:
            info = extra(
                {
                    "mode": "subtitles",
                    "path": str(local(path.parent / cfg["captions"])),
                    "quotes": row["quotes"],
                    "duration": clip_len,
                }
            )
            need(
                clip_len is None or info["last_end_s"] <= clip_len + 0.06,
                f"{name} 字幕超出视频末尾，请排查全曲和短版混用",
            )
            need(all(info["quote_ranges_s"]), "拟引用的唱词未在本版字幕中找到，复听后再写")
            row["quote_ranges_s"] = info["quote_ranges_s"]
            row["caption_status"] = "timing_checked" if clip_len is not None else "text_only"
            if info["events_to_check"]:
                row["warnings"].append("核对字幕冲突、叠唱或极短字幕")
        else:
            row["caption_status"] = "not_provided"
        if not row["quotes"] and re.search("[「“].+[」”]", row["title"] + row["body"]):
            row["warnings"].append("引文未附本版字幕定位")
    out = {
        "song": song,
        "channels": results,
        "asset_ids": ids,
        "file_binding": "matched" if locked else ("unreviewed" if verifying else "not_checked"),
        "listening": "manual",
        "note": "仅核对文件、格式和所附字幕。首次须实际核对是否为同一首、同一人、同一剪辑。文件摘要无法证明声音来源、授权和文案质量。",
    }
    if a.out:
        out["package"] = materialize(a.out, results, media, files)
    out["status"] = (
        "review"
        if (verifying and not locked) or any(r["warnings"] for r in results.values())
        else "mechanical_checks_only"
    )
    return out
