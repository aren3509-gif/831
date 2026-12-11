"""在这台机器的 Work 发送记录中查找冻结之后的完整教师消息。"""
import hashlib
import json
import os
import uuid
from datetime import datetime
from pathlib import Path


def notice(url, *, audit=False):
    title="交付验收阅读页（教师操作）" if audit else "打开本段讲解"
    return "["+title+"]("+url+")"


def readback(body, expected_sha256, after, thread, cwd, *, user_message=None, exclusive_url=None):
    if str(uuid.UUID(thread)) != thread:
        raise ValueError("课堂会话标识有误")
    body_bytes = body.encode("utf-8")
    if not body or hashlib.sha256(body_bytes).hexdigest() != expected_sha256:
        raise ValueError("待查正文与封签不符")
    start = datetime.fromisoformat(after)
    if start.tzinfo is None:
        raise ValueError("封签时间须带时区")
    sessions = Path(os.environ.get("CODEX_HOME", Path.home()/".codex"))/"sessions"
    found = {}
    for file in sessions.rglob("*" + thread + "*.jsonl"):
        with file.open(encoding="utf-8") as source:
            header=json.loads(next(source))
            meta=header.get("payload", {})
            if (header.get("type")!="session_meta" or meta.get("id")!=thread
                    or meta.get("source")!="vscode" or Path(meta.get("cwd","")).resolve()!=Path(cwd).resolve()):
                continue
            for line in source:
                try:
                    record=json.loads(line)
                except json.JSONDecodeError:
                    continue
                msg=record.get("payload",{})
                if record.get("type")!="response_item" or msg.get("type")!="message" or not msg.get("id"):
                    continue
                if user_message:
                    if msg.get("role")!="user" or msg["id"]!=user_message:
                        continue
                elif (msg.get("role")!="assistant" or msg.get("phase") not in ("commentary","final_answer")
                      or msg.get("status")!="completed"):
                    continue
                parts=msg.get("content",[])
                stamp=record["timestamp"]
                if datetime.fromisoformat(stamp.replace("Z","+00:00"))<start:
                    continue
                if exclusive_url and any(exclusive_url in part.get("text","") for part in parts):
                    if len(parts)!=1 or parts[0].get("text")!=body or parts[0].get("annotations"):
                        raise ValueError("此发送单已出现非标准消息，须由教师另行出票")
                if (len(parts)!=1 or parts[0].get("type")!=("input_text" if user_message else "output_text")
                        or parts[0].get("text")!=body or parts[0].get("annotations")):
                    continue
                found[msg["id"]]={"message":msg["id"],"timestamp":stamp,"sha256":expected_sha256,
                                  "thread":thread,"evidence":"Work 本机学生原话" if user_message else "Work 本机已发送文字记录","clientPixelsVerified":False}
    if len(found)!=1:
        raise ValueError("封签后未找到唯一完全一致的已发送教师消息")
    return next(iter(found.values()))
