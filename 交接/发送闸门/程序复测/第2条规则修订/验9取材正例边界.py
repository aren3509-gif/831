#!/usr/bin/env python3
"""核当前教师位置及确有开课授权的历史取材，输出无教材正文的证据。"""
import argparse
import contextlib
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch


REGISTRY = "方案/课堂执行/已审课堂活动登记R5.json"
RUNTIME = "方案/课堂执行/正式课堂运行证据R5.json"
GATE = "方案/课堂执行/课堂准入核验R5.py"
AUTHORITY = "方案/课堂执行/R5当前升级准入.json"
SEAL = "发送闸门/备课/第01天/封存清单.json"
B2 = "R5-FIRST:B2#ROUND#GUIDED-WRITE::clean-guided-task"
EXACT = "FULL:W-A01-L09#A0-T1#WRITE::clean-foundation-task"
HISTORICAL = ("33b15b0", "f2220d5", "eff81fa")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "GIT_"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
    return subprocess.check_output(["git", *args], cwd=root, env=env)


def imported(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def material_refs(material):
    choice = {"teaching": "teachingDeliverySourceRefs", "answer": "answerDeliverySourceRefs"}
    return material.get(choice.get(material.get("contentType"), "sourceRefs"), material.get("sourceRefs", []))


def approved_material_bytes(root, material):
    """按登记的外发引用核原文件和值封签，正文只保留指纹。"""
    reviewed = load(root / AUTHORITY)["approvedSourceHashes"]
    answer = []
    for ref in material_refs(material):
        source = root / ref["file"]
        raw = source.read_bytes()
        file_hash = digest(raw)
        assert file_hash == ref["sha256"] == reviewed[ref["file"]]
        pointer = ref.get("jsonPointer", "")
        value = json.loads(raw)
        if pointer:
            for part in pointer[1:].split("/"):
                key = part.replace("~1", "/").replace("~0", "~")
                value = value[int(key)] if isinstance(value, list) else value[key]
        body = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        value_hash = digest(body.encode())
        assert value_hash == ref["valueSHA256"]
        answer.append({"file": ref["file"], "pointer": pointer, "sourceSHA256": file_hash, "valueSHA256": value_hash})
    return answer


def proof(case, official, current, current_materials, temp):
    root = temp / case
    root.mkdir()
    git(root, "init", "-q")
    oid = git(official, "rev-parse", case + "^{commit}").decode().strip()
    git(root, "fetch", "-q", "--no-tags", "--", str(official), oid)
    git(root, "checkout", "-q", "--detach", "FETCH_HEAD")
    assert not git(root, "remote") and not (root / ".git/831-teaching-session").exists()
    fact = {name: digest((root / name).read_bytes()) for name in (REGISTRY, RUNTIME, GATE, AUTHORITY)}
    run = load(root / RUNTIME)
    stamp = datetime.datetime.fromisoformat(run["occupiedClock"]["lastObservedAtUTC"])
    auth = run["authorization"]
    assert run["formalStarted"] is True and run["day"] == 1 and auth["explicitFormalStart"] is True
    assert auth["grantedAfterUpgrade"] is True and auth["sourceUserMessage"]
    assert run["occupiedClock"]["paused"] is False and run["occupiedClock"].get("closed") is not True

    class ArchivedClock(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return stamp.astimezone(tz) if tz else stamp.replace(tzinfo=None)

    mats = {m["materialId"]: m for m in load(root / REGISTRY)["materials"]}
    matching = sorted(mid for mid, m in current_materials.items()
                      if mid in mats and material_refs(m) and material_refs(m) == material_refs(mats[mid]))
    assert matching == [EXACT]
    with contextlib.chdir(root), patch("datetime.datetime", ArchivedClock):
        gate = imported(root / GATE, "archived_R5_" + case)
        allowed = gate.inspect_current()
        assert allowed["allowed"] and allowed["readOnly"] and allowed["studentFactsWritten"] == 0
        results = {}
        probe_ids = matching + ([B2] if case == "eff81fa" else [])
        for mid in probe_ids:
            material = mats[mid]
            q = {key: material[key] for key in ("materialId", "activityId", "stageId", "audience")}
            q["action"] = "release"
            # 纯测试请求文件，仅供历史检出的原只读公开入口读取。
            request = root / ".验9历史只读测试请求.json"
            request.write_text(json.dumps(q, ensure_ascii=False) + "\n", encoding="utf-8")
            answer = gate.inspect_current(request_path=request)
            assert answer["readOnly"] and answer["studentFactsWritten"] == 0
            historical = approved_material_bytes(root, material)
            current_source = approved_material_bytes(current, current_materials[mid])
            results[mid] = {"原R5许可": answer["allowed"], "理由": answer["reasons"],
                            "原R5返回正文": "studentText" in answer,
                            "历史": historical, "当前": current_source, "同一实际字节": historical == current_source}
            request.unlink()
    assert fact == {name: digest((root / name).read_bytes()) for name in fact}
    return {"实际Git对象": oid, "钟点仅取实际旧账末次观察": stamp.isoformat(),
            "历史受保护指纹": fact, "当前同源候选": matching, "原R5测试输入及实得结果": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("历史Git库", "持权规则检出", "完整程序候选"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    official, current, candidate = (p.resolve(strict=True)
        for p in (args.历史Git库, args.持权规则检出, args.完整程序候选))
    before = {name: digest((current / name).read_bytes()) for name in (REGISTRY, RUNTIME, GATE, AUTHORITY)}
    registry = load(current / REGISTRY)
    active = [a for a in registry["activities"] if a["day"] == 1]
    stages = {s["stageId"]: s for a in active for s in a["stages"]}
    materials = {m["materialId"]: m for m in registry["materials"] if m["stageId"] in stages}
    # 现行手机索引是原教师专用位置入口，不触发准入或发送。
    index = imported(current / "831_mobile.py", "current_mobile_index")
    found = {}
    for activity in active:
        for pos, expected in enumerate(activity["stages"], 1):
            result = index.index(current, activity["activityId"], pos)
            assert result["stage"]["stageId"] == expected["stageId"]
            for item in result["registeredRoleMaterials"]:
                assert all(not loc["bodyIncluded"] for loc in item["sourceLocations"])
                found[item["materialId"]] = item["sourceLocations"]
    assert set(found) == set(materials)
    assert len(stages) == 61 and len(materials) == 68
    with tempfile.TemporaryDirectory(prefix="831-history-r5-read-only-") as work:
        proofs = [proof(case, official, current, materials, Path(work)) for case in HISTORICAL]
    open_clock = load(current / RUNTIME)["occupiedClock"]
    positives = {mid for p in proofs for mid, row in p["原R5测试输入及实得结果"].items()
                 if row["原R5许可"] and row["同一实际字节"]}
    assert before == {name: digest((current / name).read_bytes()) for name in before}
    value = {"实际课堂未写入": True, "输入类型": "对真实历史快照的R5只读测试请求，无发送、放行事实或授课凭据",
             "当前静态范围": {"活动": len(active), "教师定位阶段": len(stages), "教师位置登记材料": len(found),
                           "教师材料": sum(m["audience"] == "teacher" for m in materials.values()),
                           "学生材料": sum(m["audience"] == "student" for m in materials.values()),
                           "无发送物阶段": sorted(set(stages) - {m["stageId"] for m in materials.values()})},
             "当前实际材料同源历史许可数": len(positives), "历史": proofs,
             "当前运行账": {"封存": open_clock.get("closed"), "开放续段": bool(open_clock.get("openContinuation")),
                           "受保护字节": before},
             "当前程序和整日已审封存实物": {"持权规则树存在根闸门": (current / "发送闸门.py").is_file(),
                          "持权规则树存在封存清单": (current / SEAL).is_file(),
                          "完整程序候选存在封存清单": (candidate / SEAL).is_file()}}
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
