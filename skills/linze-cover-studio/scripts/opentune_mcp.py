"""Client for the official local OpenTune MCP. Discovery secrets stay with the upstream client."""

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

import runtime as rt


class OpenTuneError(ValueError):
    pass


class Bridge:
    def __init__(self, node, server, directory, timeout=30):
        self.number = 0
        self.timeout = timeout
        self.instance = None
        self.events = []
        self.inbox = queue.Queue()
        env = {
            k: v
            for k, v in os.environ.items()
            if k in {"PATH", "HOME", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LANG", "LC_ALL"}
        }
        self.child = subprocess.Popen(
            [str(node), str(server), "--discovery-dir", str(Path(directory).resolve())],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        threading.Thread(target=self._read, daemon=True).start()
        try:
            init = self.rpc(
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "linze-local-studio", "version": rt.RELEASE},
                },
            )
            self.server = init["serverInfo"]
            self.rpc("notifications/initialized", {}, notify=True)
            self.tools = {t["name"] for t in self.rpc("tools/list", {})["tools"]}
        except BaseException:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.child.stdout:
                self.inbox.put(line)
        finally:
            self.inbox.put(None)

    def rpc(self, method, params, notify=False):
        self.number += 1
        request = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            request["id"] = self.number
        self.child.stdin.write(json.dumps(request, allow_nan=False) + "\n")
        self.child.stdin.flush()
        if notify:
            return
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                line = self.inbox.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty as exc:
                raise OpenTuneError(f"{method} 等待超时，先回读状态，勿重复提交") from exc
            if line is None:
                raise OpenTuneError("OpenTune MCP 提前退出，检查 Node 版本与本机服务")
            reply = json.loads(line)
            if "id" not in reply:
                continue
            if reply["id"] != self.number:
                raise OpenTuneError("OpenTune MCP 响应序号异常")
            if "error" in reply:
                raise OpenTuneError(f"{method} 请求失败，代码 {reply['error'].get('code')}")
            return reply["result"]

    def call(self, tool, **args):
        if tool not in self.tools:
            raise OpenTuneError(f"当前发行版不支持 {tool}")
        if tool != "instances_list":
            if self.instance is None:
                raise OpenTuneError("尚未选定工作室专用实例")
            args.update(instanceId=self.instance)
        reply = self.rpc("tools/call", {"name": tool, "arguments": args})
        data = reply.get("structuredContent") or {}
        if reply.get("isError") or "error" in data:
            err = data.get("error") or {}
            code = err.get("code", "INVALID_RESPONSE")
            detail = err.get("message", "输入不符合工具要求或工作室连接失败")
            why = (err.get("data") or {}).get("detail", "")
            raise OpenTuneError(f"{tool} {code} {detail[:135]} {str(why)[:140]}")
        result = data.get("result", data)
        if tool not in ("job_get", "instances_list"):
            self.events.append(tool)
        return result

    def connect(self, pid, deadline=35):
        until = time.monotonic() + deadline
        while True:
            records = self.call("instances_list").get("instances", [])
            if records:
                if len(records) != 1 or str(records[0].get("pid")) != str(pid):
                    raise OpenTuneError("发现目录含其他进程，不接管现有工程")
                self.instance = records[0]["instanceId"]
                return self.call("session_info")
            if time.monotonic() >= until:
                raise OpenTuneError("OpenTune 未就绪，需使用启用控制接口的独立宿主")
            time.sleep(0.17)

    def job(self, tool, timeout=240, **args):
        ticket = self.call(tool, **args)
        ref = ticket.get("job", ticket)
        key = ref.get("jobId") or ticket.get("jobId") or ref.get("id")
        if not key:
            raise OpenTuneError(f"{tool} 未返回任务编号")
        deadline = time.monotonic() + timeout
        while True:
            state = self.call("job_get", jobId=key)["job"]
            status = state.get("state")
            if status == "succeeded":
                return state
            if status in ("failed", "cancelled"):
                error = state.get("error") or {}
                raise OpenTuneError(
                    f"{tool} {status} {error.get('code')} {str(error.get('message', ''))[:180]}"
                )
            if time.monotonic() >= deadline:
                raise OpenTuneError(f"{tool} 等待超时，保留工程并检查任务，勿重复提交")
            time.sleep(0.22)

    def close(self):
        try:
            self.child.stdin.close()
        except OSError:
            pass
        try:
            self.child.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.child.terminate()
            self.child.wait(timeout=5)
        self.child.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
