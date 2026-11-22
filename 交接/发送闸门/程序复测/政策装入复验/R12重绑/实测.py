"""Exercise a patched R12 rebind with the real v2 policy bytes and a negative fixture."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = "944a50075cacb8e8ffe7579d79c5c4744791c049"
ORIGINAL_TOOL = "方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py"
POLICY_JSON = "方案/课堂执行/模型与强度切换规则.json"
V2 = "方案/会话交接/20261121-模型政策v2"
GATE = "方案/课堂执行/R5当前升级准入.json"
RUNTIME = "方案/课堂执行/正式课堂运行证据R5.json"
MOBILE = "831-base-manifest.json"
REVIEW = V2 + "/非作者审查.json"
CONTINUITY = "方案/课堂执行/核验R12当前接续.py"
FINAL_FILES = {V2 + "/安装与读回.json", V2 + "/装后独立读回.json"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


def jsonout(proc):
    if proc.returncode:
        raise RuntimeError(proc.stderr[-1800:] or proc.stdout[-1800:])
    return json.loads(proc.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", type=Path, required=True)
    ap.add_argument("--candidate", type=Path, required=True)
    ap.add_argument("--replay", type=Path, required=True)
    ap.add_argument("--negative", action="store_true",
                    help="Exercise a mixed-format JSON owner that genuinely needs a rebind")
    ap.add_argument("--核历史前像", action="store_true", help="核准入源历史归档与整批进入前的真实映射一致")
    args = ap.parse_args()
    candidate, baseline, replay = [path.resolve() for path in (args.candidate, args.baseline, args.replay)]
    env = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "PYTHON"))}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONUTF8="1")
    with tempfile.TemporaryDirectory(prefix="r12-policy-preflight-") as tmp:
        root = Path(tmp)
        code = root / "tool"
        tool_path = code / ORIGINAL_TOOL
        tool_path.parent.mkdir(parents=True)
        tool_path.write_bytes((baseline / ORIGINAL_TOOL).read_bytes())
        subprocess.run(["git","apply",str(Path(__file__).with_name("R12重绑与历史前像.patch" if args.核历史前像 else "R12无写入保真微补丁.patch"))], cwd=code, check=True)
        TOOL = str(tool_path)
        clone = root / "review-checkout"

        def run(cwd, command, *argv):
            return subprocess.run([command, *argv], cwd=cwd, env=env, capture_output=True, text=True, timeout=240)

        def git(cwd, *argv):
            proc = run(cwd, "git", "--no-optional-locks", *argv)
            proc.check_returncode()
            return proc.stdout.strip()

        def py(*argv):
            return run(clone, sys.executable, "-I", "-B", *argv)

        git(root, "clone", "--quiet", "--no-hardlinks", "--no-checkout", "--", str(baseline), str(clone))
        git(clone, "checkout", "--quiet", "--detach", BASE)
        git(clone, "remote", "remove", "origin")
        assert not git(clone, "remote") and not (clone / ".git/831-teaching-session").exists()
        runtime_before = sha(clone / RUNTIME)
        review = json.loads((candidate / REVIEW).read_bytes())
        packet = review["reviewPacketFiles"]
        assert all(sha(candidate / name) == expected for name, expected in packet.items())
        assert sha(candidate / RUNTIME) == runtime_before
        names = sorted({*packet, REVIEW})
        patch = root / "policy-patch.json"
        ops = [{"file": name, "op": "write", "overwrite": (clone/name).is_file(),
                "content": (candidate/name).read_bytes().decode("utf-8")} for name in names]
        write(patch, {"ops": ops})
        original = git(clone, "-c", "core.quotepath=false", "ls-files").splitlines()
        protected = {name: sha(clone / name) for name in original
                     if (clone / name).is_file() and (
                         name == RUNTIME or name.startswith(("学习记录/", "教学内容记录/", "手机课堂记录/"))
                         or name.endswith(("课堂准入核验R5.py", "已审课堂活动登记R5.json", "30天任务配置.json")))}
        applied = jsonout(py(TOOL, "apply", str(patch)))
        mixed = clone / POLICY_JSON
        if args.negative:
            start = mixed.read_bytes()
            old_override = git(clone, "show", BASE + ":AGENTS.override.md") + "\n"
            old_hash = hashlib.sha256(old_override.encode()).hexdigest()
            assert old_hash == packet[V2 + "/v1原件/AGENTS.override.md"]
            probe = json.dumps({"file": "AGENTS.override.md", "sha256": old_hash}, ensure_ascii=False)
            mixed.write_bytes(start.rstrip()[:-1].rstrip() + b',\n  "rebindTestFixture": ' + probe.encode() + b'\n}\n')
        owner_sha = sha(mixed)
        probe_path = root / "n.json"
        tracer = """import hashlib,json,runpy,sys
from pathlib import Path
original = runpy.run_path(sys.argv[1])
entry = original['cmd_rebind']
state = entry.__globals__
original_rebind = state['rebind_json']
owner = Path(sys.argv[2])
owner_values = json.loads(owner.read_bytes())
observed = []
def traced(obj, mapping, changed_now, path=()):
    matches = not path and obj == owner_values
    count = original_rebind(obj, mapping, changed_now, path)
    if matches:
        observed.append(count)
    return count
state['rebind_json'] = traced
try:
    entry()
finally:
    Path(sys.argv[3]).write_text(json.dumps(observed))
"""
        rebind = py("-c", tracer, TOOL, POLICY_JSON, str(probe_path))
        observed = json.loads(probe_path.read_bytes())
        assert sha(mixed) == owner_sha
        if args.negative:
            assert observed == [1], observed
            assert rebind.returncode == 1
            assert POLICY_JSON + " 格式不可保真" in rebind.stderr
            assert all(sha(clone / name) == checksum for name, checksum in protected.items())
            result = {"范围": "仓外混排JSON确实需要写入的反例", "实际重绑数": observed,
                      "退出码": rebind.returncode, "拒绝": rebind.stderr.strip(),
                      "反例文件原字节一致": True, "保护字节一致": True}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        rebound_count = len(jsonout(rebind)["updates"])
        assert observed and all(n == 0 for n in observed), observed
        assert all(sha(clone / name) == sha(candidate / name) for name in names)
        spec = root / "policy-staged-admit.json"
        original = json.loads(subprocess.check_output(
            ["git", "show", "HEAD:" + GATE], cwd=clone, env=env))["approvedSourceHashes"]
        entering = json.loads((clone / GATE).read_bytes())["approvedSourceHashes"]
        assert original == entering
        write(spec, {"historyKey": "PolicyV2PreflightProbe",
                     "historyFields": ["approvedSourceHashes"] if args.核历史前像 else [], "gateFields": {}, "addApproved": names, "addBase": names})
        admit_raw = py(TOOL, "admit", str(spec))
        admitted = jsonout(admit_raw)
        assert all(not (clone / name).exists() for name in FINAL_FILES)
        gate = json.loads((clone / GATE).read_bytes())
        if args.核历史前像:
            archived = gate["PolicyV2PreflightProbe"]["approvedSourceHashes"]
            assert archived == original and archived != gate["approvedSourceHashes"]
            py(TOOL, "admit", str(spec))
            retried = json.loads((clone / GATE).read_bytes())
            assert retried == gate
        mobile = json.loads((clone / MOBILE).read_bytes())
        assert not FINAL_FILES & gate["approvedSourceHashes"].keys()
        assert not FINAL_FILES & mobile["files"].keys()
        assert all(gate["approvedSourceHashes"][name] == sha(clone/name) for name in names)
        assert all(mobile["files"][name]["sha256"] == sha(clone/name) for name in names)
        # Full v2 continuity must remain closed. R12 verify is the preceding readback.
        before_readback = jsonout(py(V2 + "/核验模型策略接续.py", "--phase", "before-readback"))
        assert before_readback["passed"] is True and before_readback["adopted"] is False
        full = py(CONTINUITY)
        assert full.returncode == 1
        complete = json.loads(full.stdout)
        assert complete["adopted"] is False and "安装与读回.json" in complete["error"]
        rb = root / "verify.json"
        verified = py(TOOL, "verify", str(rb), str(replay))
        verified.check_returncode()
        checks = json.loads(rb.read_bytes())["checks"]
        actual_replay = checks["全部材料准入回放"]
        assert all(item["passed"] is True for item in checks.values()), {
            name: item for name, item in checks.items() if item["passed"] is not True}
        assert actual_replay["requests"] == 3546 and actual_replay["differences"] == {}
        assert all(not (clone / name).exists() for name in FINAL_FILES)
        assert all(sha(clone / name) == checksum for name, checksum in protected.items())
        report = {
            "范围": "真实R12仓外前置组件，未运行R13授权写回、最终采用或独立签发",
            "基准": BASE, "既有回放基线SHA256": sha(replay), "实写政策文件数": applied["applied"],
            "所有重绑更新数": rebound_count, "混排政策JSON实际重绑数": observed,
            "混排政策JSON原字节一致": True, "admit退出码": admit_raw.returncode,
            "admit受保护源总数": admitted["approved"], "verify退出码": verified.returncode,
            "原verify通过项": list(checks), "实际准入回放条数": actual_replay["requests"],
            "逐条差异数": len(actual_replay["differences"]), "两份终态文件存在": False,
            "政策前置通过": before_readback["passed"], "政策已采用": False,
            "完整政策实测拒绝": complete["error"].replace(str(clone) + "/", ""),
            "保护字节核对文件数": len(protected), "正式运行账未改": True,
        }
        if args.核历史前像:
            report["历史前像"] = {"完整映射与整批前像一致": archived == original,
                                  "前像源数": len(archived), "新增源数": len(gate["approvedSourceHashes"].keys() - archived.keys()),
                                  "重试归档仍逐项一致": retried == gate}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
