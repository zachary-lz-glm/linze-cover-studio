"""One real, private OpenTune Standalone session per take. Only its own PID is controlled."""

import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import runtime as rt
import soundfile as sf
import voicekit as vk
from opentune_build import COMMIT
from opentune_mcp import Bridge, OpenTuneError
from scipy import signal
from studio import RATE, dump, need


@contextmanager
def session(directory, handoff=False):
    transferred = False
    node = vk.host_check()
    profile = directory / "profile"
    profile.mkdir(mode=0o700)
    (profile / "app-preferences.settings").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<PROPERTIES>\n'
        '  <VALUE name="shared.onboardingShown" val="1"/>\n'
        '  <VALUE name="shared.demoTourConsumed" val="1"/>\n'
        '  <VALUE name="shared.audioEditing.scheme" val="corrected-f0-primary"/>\n'
        "</PROPERTIES>\n",
        encoding="utf-8",
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "HOME",
            "USER",
            "LOGNAME",
            "TMPDIR",
            "LANG",
            "LC_ALL",
            "__CF_USER_TEXT_ENCODING",
        )
    }
    env.update(OPENTUNE_DATA_DIR=str(profile.resolve()), OPENTUNE_CONTROL_API="1")
    with (directory / "host.log").open("xb") as log:
        host = subprocess.Popen(
            [str(vk.APP), "--control-api"],
            cwd=directory,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            umask=0o077,
            start_new_session=handoff,
        )
    try:
        with Bridge(node, vk.SERVER, profile / "control/instances") as b:
            try:
                info = b.connect(host.pid, 50)
                need(info["build"]["commit"] == COMMIT, "OpenTune 宿主版本与控制脚本不匹配")
                need(info["processing"]["f0Model"] == "fcpe", "需本地 FCPE")
                wait_until(lambda: ui_free(b), 15, "OpenTune 正在等待确认，检查工作室专属窗口")
                p = b.call("project_get")
                need(not p["contents"] and not p["project"]["dirty"], "仅接受工作室新建的空工程")
                yield b, info
                transferred = handoff
            finally:
                if not transferred and b.instance and host.poll() is None:
                    p = b.call("project_get")
                    if p["project"].get("dirty"):
                        rescue = directory / "离开前副本.otproj"
                        if not rescue.exists():
                            b.job("project_save_as", path=str(rescue.resolve()))
                    if not b.call("project_get")["project"]["dirty"]:
                        b.call("app_quit", discardUnsaved=False)
    finally:
        # Don't kill a session or discard changes if the local editor was interrupted.
        try:
            if not transferred:
                host.wait(timeout=8)
        except subprocess.TimeoutExpired:
            (directory / "请检查宿主.txt").write_text(
                "本次独立 OpenTune 尚未退出，请检查有无待保存内容。\n", encoding="utf-8"
            )


def ui_free(b):
    state = b.call("ui_get_state")
    return (
        not state["onboarding"]["showing"]
        and not state["dialogs"]
        and not any(state["busy"].values())
    )


def wait_until(read, seconds, why):
    until = time.monotonic() + seconds
    while True:
        result = read()
        if result:
            return result
        if time.monotonic() >= until:
            raise OpenTuneError(why)
        time.sleep(0.15)


def ready_project(b):
    p = b.call("project_get")
    need(len(p["contents"]) == 1 and len(p["placements"]) == 1, "工作室独立工程只接受一个人声素材")
    c = p["contents"][0]
    if c["f0State"] in ("failed", "error"):
        raise OpenTuneError("OpenTune 音高分析失败")
    if c["f0State"] != "ready" or not c["noteCount"]:
        return None
    return p


def notes(b, cid):
    result = []
    params = {"contentId": cid, "limit": 500}
    revision = None
    while True:
        page = b.call("content_get_notes", **params)
        rev = page["asOf"]["contents"][0]["revision"]
        need(revision in (None, rev), "读音符时工程已经变化")
        revision = rev
        result.extend(page["notes"])
        if not page["nextCursor"]:
            break
        params.update(cursor=page["nextCursor"])
    need(len(result) == page["totalCount"], "音块数量不符")
    return result, revision


def note_map(rows, moves):
    """Only a reviewed, voiced vowel with a unique overlap can select a note."""
    mapped = []
    for i, m in enumerate(moves):
        start, stop = m["start"], m["end"]
        hits = []
        for row in rows:
            a, z = row["startContentSec"], row["endContentSec"]
            overlap = max(0, min(stop, z) - max(start, a))
            if row["voiced"] and overlap >= 0.75 * (stop - start) and overlap >= 0.54 * (z - a):
                hits.append(row["index"])
        offsets = np.array([pt[1] for pt in m["curve"]], float)
        if len(hits) != 1 or not np.all(np.isfinite(offsets)) or min(offsets) * max(offsets) < 0:
            continue
        delta = float(np.median(offsets))
        if abs(delta) < 1 or abs(delta) > 100:
            continue
        mapped.append({"move": i, "index": hits[0], "cents": round(delta, 3)})
    return [a for a in mapped if sum(z["index"] == a["index"] for z in mapped) == 1]


def edits(b, cid, rows, revision, matches, recheck):
    ops = []
    for m in matches:
        sel = {"indices": [m["index"]]}
        ops.extend(
            [
                {"op": "shiftCents", "select": sel, "deltaCents": m["cents"]},
                {"op": "setParams", "select": sel, "retuneSpeed": 0.03},
            ]
        )
    args = {"contentId": cid, "expectedRevision": revision, "ops": ops}
    trial = b.call("content_edit_notes", **args, dryRun=True)
    need(
        trial["dryRun"] and not trial["applied"] and not trial["noOp"] and not trial["warnings"],
        "OpenTune 预演报告风险，保留原人声",
    )
    need(notes(b, cid) == (rows, revision), "预演后工程变化，停止写入")
    change = b.call("content_edit_notes", **args, dryRun=False)
    need(change["applied"] and change["undo"]["undoable"], "OpenTune 未写入可撤销步骤")
    after, _rev = notes(b, cid)
    changed = [x["index"] for x, y in zip(after, rows) if x != y]
    need(
        len(rows) == len(after) and sorted(changed) == sorted(m["index"] for m in matches),
        "实际变化音块与指定区域不一致",
    )
    checks = {"dry_run": True, "applied": True, "changed": changed, "undo_redo": False}
    if recheck:
        for action, expected in (("undo", rows), ("redo", after)):
            top = b.call("edit_get_history")["history"][action + "Top"]
            need(
                top
                and top["origin"] == "control"
                and not top["unsafe"]
                and top["undoId"] == change["undo"]["undoId"],
                "撤销栈被其他编辑改变",
            )
            response = b.call("edit_" + action, expectedUndoId=top["undoId"])
            need(response["applied"] and notes(b, cid)[0] == expected, "回读撤销/恢复结果有差异")
        checks["undo_redo"] = True
    return checks, after


def export_clip(b, p, target):
    cid = p["contents"][0]["contentId"]
    placement = p["placements"][0]
    need(
        placement["startTimelineSec"] == 0 and placement["clipInContentSec"] == 0,
        "OpenTune 工程不在原时钟起点",
    )
    wait_until(
        lambda: b.call("content_get_details", contentId=cid)["render"]["current"],
        180,
        "OpenTune 渲染未完成",
    )
    job = b.job(
        "export_start",
        kind="clip",
        target={"placementId": placement["placementId"]},
        path=str(target.resolve()),
        ifExists="error",
        allowDry=False,
    )
    data = job["result"]
    need(
        data["dryContents"] == []
        and data["sampleRateHz"] == 44100
        and data["channelCount"] == 1
        and data["startTimelineSec"] == 0
        and target.is_file(),
        "未得到经过处理的独立人声",
    )
    return data["processing"]


def run(vocal, moves, directory, recheck=False):
    directory = directory.resolve()
    directory.mkdir(mode=0o700)
    media = directory / "原始人声中置.wav"
    sf.write(media, vocal.mean(1), RATE, subtype="FLOAT")
    out = directory / "OpenTune.wav"
    project = directory / "演唱修音.otproj"
    report = {"input_frames": len(vocal), "requested": len(moves), "applied": False}
    with session(directory) as (b, info):
        report.update(
            version=info["appVersion"], commit=info["build"]["commit"], tools=len(b.tools)
        )
        b.job(
            "import_start",
            items=[{"path": str(media)}],
            layout="single",
            newTrack=True,
            startTimelineSec=0,
            generateNotes=True,
            focus=True,
        )
        p = wait_until(lambda: ready_project(b), 150, "未找到可靠的歌声音块")
        cid = p["contents"][0]["contentId"]
        selection = {"placementId": p["placements"][0]["placementId"], "openEditor": True}
        pre = b.call("ui_set_selection", **selection, dryRun=True)
        if not pre["noOp"]:
            b.call("ui_set_selection", **selection, dryRun=False)
        rows, rev = notes(b, cid)
        spans = [
            [r["index"], r["startContentSec"], r["endContentSec"]] for r in rows if r["voiced"]
        ]
        (directory / "note-spans.json").write_text(dump(spans), encoding="utf-8")
        curve = b.call("content_get_pitch_curve", contentId=cid, limit=10000)
        report.update(
            notes=len(rows), analysis_hop=curve["hopSec"], curve_frames=curve["pointCount"]
        )
        matches = note_map(rows, moves)
        report.update(matches=matches)
        if not matches and moves:
            raise OpenTuneError("指定元音与 OpenTune 音块没有独立交集，保留声线")
        after = rows
        if matches:
            changed, after = edits(b, cid, rows, rev, matches, recheck)
            report.update(changed)
        b.job("project_save_as", path=str(project))
        need(
            project.is_file() and not b.call("project_get")["project"]["dirty"], "工程没有保存完成"
        )
        if matches:
            report["export"] = export_clip(b, p, out)
            report["vocoder"] = b.call("session_info")["processing"]["vocoderReady"]
            need(report["vocoder"], "未启用 OpenTune 声码器")
        if recheck:
            b.job("project_open", path=str(project), discardUnsaved=False)
            p = wait_until(lambda: ready_project(b), 150, "重开工程未就绪")
            newcid = p["contents"][0]["contentId"]
            need(newcid != cid and notes(b, newcid)[0] == after, "重开音块不一致")
            report["reopened"] = True
            if matches:
                repeat = directory / "重开复核.wav"
                export_clip(b, p, repeat)
                x, sr = sf.read(out)
                y, sr2 = sf.read(repeat)
                need(sr == sr2 and len(x) == len(y), "重开后长度改变")
                peak = float(np.max(abs(x - y)))
                report["reopen_max_difference"] = peak
                need(peak <= 2e-4, "OpenTune 重开后渲染不同")
        report.update(operations=b.events.copy())
    report.update(project=project.name, sha256=rt.sha(project))
    if matches:
        report["export_sha256"] = rt.sha(out)
    (directory / "opentune.json").write_text(dump(report), encoding="utf-8")
    return report


def insert(vocal, moves, report, directory):
    """Never replace the whole take with a mono neural export. Restore the original side and clock."""
    src, sr = sf.read(directory / "OpenTune.wav", dtype="float32")
    need(sr == 44100 and src.ndim == 1 and np.isfinite(src).all(), "OpenTune 输出格式不符")
    wet = signal.resample_poly(src, 160, 147)
    need(abs(len(vocal) - len(wet)) <= 2, "OpenTune 处理后时钟不一致")
    dry = vocal.mean(1)
    result = vocal.copy()
    for item in report["matches"]:
        edit = moves[item["move"]]
        i, j = (round(edit[t] * RATE) for t in ("start", "end"))
        y = wet[i:j]
        need(len(y) == j - i and np.std(y) > 1e-6, "OpenTune 选区无信号")
        env = np.minimum(np.arange(j - i), np.arange(j - i)[::-1]) / RATE
        g = np.sin(np.clip(env / min(0.040, (j - i) / RATE * 0.20), 0, 1) * np.pi / 2) ** 2
        trim = np.clip(np.std(dry[i:j]) / np.std(y), 0.83, 1.20)
        result[i:j] += (g * (y * trim - dry[i:j]))[:, None]
    return result


def open_copy(args):
    """Explicit handoff only. Save a new media-complete copy before giving the window to the user."""
    from studio import local, newdir

    path = local(args.project)
    need(path.suffix.lower() == ".otproj", "请选择本地 OpenTune 工程")
    directory = newdir(args.out).resolve()
    copy = directory / "修音工作副本.otproj"
    with session(directory, handoff=True) as (b, info):
        b.job("project_open", path=str(path), discardUnsaved=False)
        p = wait_until(lambda: ready_project(b), 150, "工程缺少人声或尚未完成分析")
        b.job("project_save_as", path=str(copy))
        p = b.call("project_get")
        need(
            Path(p["project"]["path"]).resolve() == copy and copy.is_file(), "工作副本没有正确保存"
        )
        sel = {"placementId": p["placements"][0]["placementId"], "openEditor": True}
        pre = b.call("ui_set_selection", **sel, dryRun=True)
        if not pre["noOp"]:
            b.call("ui_set_selection", **sel, dryRun=False)
        need(b.call("ui_get_state")["ui"]["workspace"] == "pianoRoll", "钢琴卷帘编辑器未打开")
        return {
            "project": str(copy),
            "notes": p["contents"][0]["noteCount"],
            "version": info["appVersion"],
            "note": "已另存并打开副本。完成后从 OpenTune 正常保存并退出。",
        }
