"""Read-only source checks and existing installer probes in a disposable clone."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

V2 = "方案/会话交接/20261121-模型政策v2"
GATE = "方案/课堂执行/R5当前升级准入.json"
CONTINUITY = "方案/课堂执行/核验R12当前接续.py"
POLICY = V2 + "/核验模型策略接续.py"
REVIEW = V2 + "/非作者审查.json"
READBACKS = [V2 + "/" + name for name in ("安装与读回.json", "装后独立读回.json")]
R12 = "方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py"
R13 = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
R14 = "方案/系统维护/20261118-第14轮/阶段0-规则发布"
RUNTIME = "方案/课堂执行/正式课堂运行证据R5.json"
REFERENCE = "方案/系统维护/20261112-第12轮方法主干/工具/引用核对.py"
EXTRACTOR = "方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py"
PREDECESSOR = "944a50075cacb8e8ffe7579d79c5c4744791c049"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(args, root, env):
    return subprocess.run(args, cwd=root, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=90)


def py(root, env, *args):
    return run([sys.executable, "-I", "-B", *args], root, env)


def git(root, env, *args):
    proc = run(["git", "--no-optional-locks", *args], root, env)
    proc.check_returncode()
    return proc.stdout.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("baseline_clone_source", type=Path)
    parser.add_argument("baseline_replay", type=Path)
    parser.add_argument("prior_summary", type=Path)
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    model_review = json.loads((candidate / REVIEW).read_bytes())
    packet = model_review["reviewPacketFiles"]
    assert all(sha(candidate / name) == expected for name, expected in packet.items())
    assert model_review["passed"] is True and model_review["nonAuthor"] is True
    assert not any(key in model_review for key in ("bundleSHA256", "runnerSHA256"))
    assert all(not (candidate / name).exists() for name in READBACKS)
    prior = json.loads(args.prior_summary.read_bytes())
    assert prior["基准提交"] == PREDECESSOR
    assert prior["本地准入回放数"] == 3546 and prior["逐条差异数"] == 0
    assert sha(args.baseline_replay) == prior["输入SHA256"]["原始改前回放"]
    runtime = sha(candidate / RUNTIME)
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("GIT_", "PYTHON"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, PYTHONUTF8="1")
    with tempfile.TemporaryDirectory(prefix="policy-v2-") as temp:
        work = Path(temp)
        clone = work / "checkout"
        git(work, env, "clone", "--quiet", "--no-hardlinks", "--no-checkout", "--",
            str(args.baseline_clone_source.resolve()), str(clone))
        git(clone, env, "checkout", "--quiet", "--detach", PREDECESSOR)
        git(clone, env, "remote", "remove", "origin")
        gitdir = clone / ".git"
        assert not (gitdir / "831-teaching-session").exists()
        assert not git(clone, env, "remote")
        assert sha(clone / RUNTIME) == runtime == prior["课账SHA256"]

        req = clone / ".probe-input"
        req.mkdir()
        names = sorted([*packet, REVIEW])
        ops = []
        preconditions = {}
        for name in names:
            raw = (candidate / name).read_bytes()
            old = clone / name
            preconditions[name] = sha(old) if old.is_file() else None
            assert raw.decode().encode() == raw
            if old.is_file() and old.read_bytes() == raw:
                continue
            ops.append({"file": name, "op": "write",
                        "overwrite": old.is_file(), "content": raw.decode()})
        patch = req / "policy-only.json"
        save(patch, {"ops": ops})

        admit = req / "required-admit-input.json"
        save(admit, {"historyKey": "PolicyV2ProbeUnpublishedHistory",
                     "historyFields": [], "gateFields": {},
                     "addApproved": [*names, *READBACKS], "addBase": [*names, *READBACKS]})
        replay = req / "baseline-replay.json"
        replay.write_bytes(args.baseline_replay.read_bytes())
        audit_keys = {"acceptance": R14 + "/当前维护验收.py",
                      "numericReview": R14 + "/数值审单.json",
                      "slashReview": R14 + "/非除法逐项审查.json"}

        def ref(name):
            return {"file": name, "sha256": sha(clone / name)}

        r13_review_input = req / "actual-model-only-review.json"
        r13_review_input.write_bytes((candidate / REVIEW).read_bytes())
        bundle = req / "unreviewed-policy-bundle.json"
        for name in (GATE, "831-base-manifest.json", "手机删除记录.json"):
            preconditions[name] = sha(clone / name)
        save(bundle, {
            "schema": "831-r13-reviewed-edit-bundle-v1", "actor": "GPT",
            "baseCommit": PREDECESSOR,
            "tools": {key: ref(name) for key, name in {
                "r12": R12, "reference": REFERENCE, "extractor": EXTRACTOR,
                "continuity": CONTINUITY, "phone": "手机仓库核验.py", "sync": "协作同步.py",
                "acceptance": audit_keys["acceptance"]}.items()},
            "patches": [ref(patch.relative_to(clone).as_posix())],
            "admitSpec": ref(admit.relative_to(clone).as_posix()),
            "baseline": ref(replay.relative_to(clone).as_posix()),
            "numericReview": ref(audit_keys["numericReview"]),
            "slashReview": ref(audit_keys["slashReview"]),
            "publishPaths": sorted(preconditions), "preconditions": preconditions,
        })
        outcome = py(clone, env, R13, "--bundle", bundle.relative_to(clone).as_posix(),
                     "--review", r13_review_input.relative_to(clone).as_posix(),
                     "--out", str(work / "r13-out"))
        no_authority = py(clone, env, "-c", """
import importlib.util
from pathlib import Path
import sys
spec = importlib.util.spec_from_file_location("r13_probe", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
try:
    mod.auth_and_sentinels(Path.cwd(), {"tools": {"sync": {"file": "协作同步.py"}}, "actor": "GPT"})
except ValueError as exc:
    print(str(exc))
    raise SystemExit(1)
""", R13)
        assert outcome.returncode == 1 and "缺精确bundle/入口代码非作者实审" in outcome.stdout, outcome.stdout
        assert not (work / "r13-out" / "checkout").exists()
        assert no_authority.returncode == 1 and "授课权不在本检出" in no_authority.stdout
        assert not git(clone, env, "diff", "--name-only", "HEAD")

        protect = {name: sha(clone / name) for name in
                   (RUNTIME, GATE, "831-base-manifest.json", "手机删除记录.json",
                    "方案/课堂执行/课堂准入核验R5.py", "方案/30天任务配置.json",
                    "方案/课堂执行/已审课堂活动登记R5.json")}
        old_continuity = sha(clone / CONTINUITY)
        applied = py(clone, env, R12, "apply", str(patch))
        assert applied.returncode == 0, applied.stderr
        touched = json.loads(applied.stdout)
        assert set(touched["files"]) == {op["file"] for op in ops}
        assert all(sha(clone / name) == sha(candidate / name) for name in names)
        assert sha(clone / CONTINUITY) != old_continuity
        phase = py(clone, env, POLICY, "--phase", "before-readback")
        assert phase.returncode == 0 and json.loads(phase.stdout)["adopted"] is False
        full = py(clone, env, POLICY)
        assert full.returncode == 1 and "政策核验工具未绑定当前受保护装入" in full.stdout

        immutable = py(clone, env, "-c", """
import importlib.util
from pathlib import Path
import sys
spec = importlib.util.spec_from_file_location("r13_probe", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
try:
    mod.guard_immutable(Path.cwd(), {sys.argv[2]: sys.argv[3]})
except ValueError as exc:
    print(str(exc))
    raise SystemExit(1)
""", R13, CONTINUITY, old_continuity)
        assert immutable.returncode == 1
        assert "流水线修改了已审输入/工具：" + CONTINUITY in immutable.stdout

        rejected_admit = py(clone, env, R12, "admit", str(admit))
        assert rejected_admit.returncode == 1
        assert "新增来源不存在：" + READBACKS[0] in rejected_admit.stderr
        assert all(sha(clone / name) == digest for name, digest in protect.items())
        assert set(git(clone, env, "-c", "core.quotepath=false", "diff", "--name-only", "HEAD").splitlines()) == {
            name for name in touched["files"] if preconditions[name] is not None
        }
        assert not (gitdir / "831-teaching-session").exists()
        assert git(clone, env, "rev-parse", "HEAD") == PREDECESSOR

        result = {
            "隔离组件实测通过": True, "完成受保护装入": False, "完成装后独立读回": False,
            "基准提交": PREDECESSOR, "沿用基线回放": {"原条数": 3546, "原差异": 0, "本次未重放": True},
            "真实政策独审审查包逐文件匹配数": len(packet),
            "R13真实入口": {"退出码": outcome.returncode, "原因": json.loads(outcome.stdout)["failed"]},
            "原授课权校验": {"退出码": no_authority.returncode, "原因": no_authority.stdout.strip()},
            "原R12 apply隔离组件": {"退出码": applied.returncode, "匹配候选字节数": len(names), "写入数": touched["applied"]},
            "R13原不可变工具校验": {"退出码": immutable.returncode, "原因": immutable.stdout.strip()},
            "候选政策前置核验": json.loads(phase.stdout),
            "候选政策完整核验": json.loads(full.stdout),
            "原R12 admit隔离组件": {"退出码": rejected_admit.returncode,
                                     "原因": next(line for line in rejected_admit.stderr.splitlines() if "新增来源不存在：" in line)},
            "受保护课堂源与实际运行账哈希": "保持原值", "真实授课凭据": False, "远端和开课调用数": 0,
        }
    assert sha(candidate / RUNTIME) == runtime
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
