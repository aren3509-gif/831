"""Prepare an exact policy-stage review bundle in a local, temporary 831 clone."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BASE = "944a50075cacb8e8ffe7579d79c5c4744791c049"
RUNTIME = "方案/课堂执行/正式课堂运行证据R5.json"
REGISTRY = "方案/课堂执行/已审课堂活动登记R5.json"
GATE = "方案/课堂执行/R5当前升级准入.json"
MOBILE = "831-base-manifest.json"
REMOVALS = "手机删除记录.json"
CONTINUITY = "方案/课堂执行/核验R12当前接续.py"
R12 = "方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py"
R13 = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
R14 = "方案/系统维护/20261118-第14轮/阶段0-规则发布"
V2 = "方案/会话交接/20261121-模型政策v2"
POLICY_REVIEW = V2 + "/非作者审查.json"
SUPPLEMENT = "方案/会话交接/20261121-模型政策v2-装后证据补充/核验政策装后证据.py"
TOOLS = {
    "r12": R12,
    "reference": "方案/系统维护/20261112-第12轮方法主干/工具/引用核对.py",
    "extractor": "方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py",
    "continuity": CONTINUITY,
    "phone": "手机仓库核验.py",
    "sync": "协作同步.py",
    "acceptance": R14 + "/当前维护验收.py",
}
NUMERIC = R14 + "/数值审单.json"
SLASH = R14 + "/非除法逐项审查.json"
INPUT = ".r13-policy-stage-input"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load(path):
    return json.loads(path.read_bytes())


def command(root, env, *args):
    proc = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, timeout=240)
    if proc.returncode:
        raise RuntimeError(f"{args[0]} {args[1:3]} => {proc.returncode} " + (proc.stderr or proc.stdout)[-1100:])
    return proc.stdout


def load_source(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def exact_apply(staging, env, patch, admit):
    for phase, args in (("apply", [str(patch)]), ("rebind", [])):
        command(staging, env, sys.executable, "-I", "-B", R12, phase, *args)
    old_removals = (staging / REMOVALS).read_bytes()
    command(staging, env, sys.executable, "-I", "-B", R12, "admit", str(admit))
    runner = load_source("actual_r13_preview", staging / R13)
    return runner.preserve_admit_history(staging, R12, old_removals)


def verify_current_preview(root, env):
    bundle_path = root / INPUT / "stage-bundle.json"
    bundle = load(bundle_path)
    bundle_sha = sha(bundle_path)
    runner_sha = sha(root / R13)
    assert command(root, env, "git", "rev-parse", "HEAD").strip() == bundle["baseCommit"]
    runner = load_source("r13_preview_auth", root / R13)
    gitdir, watched, sentinels = runner.auth_and_sentinels(root, bundle)
    assert watched["session"].parent == gitdir and sentinels["session"]
    with tempfile.TemporaryDirectory(prefix="preservation-probe-", dir=root.parent) as scratch:
        staging = Path(scratch) / "tree"
        command(root.parent, env, "git", "clone", "--quiet", "--no-hardlinks", "--", str(root), str(staging))
        command(staging, env, "git", "remote", "remove", "origin")
        assert not (staging / ".git/831-teaching-session").exists()
        transition = exact_apply(staging, env, root / bundle["patches"][0]["file"], root / bundle["admitSpec"]["file"])
        acceptance = load_source("r14_actual_review_preview", staging / TOOLS["acceptance"])
        reader = acceptance.Reader(staging)
        result = acceptance.preservation(reader)
        assert not reader.changed()
        errors = {key: value for key, value in result.items()
                  if key.endswith("Differences") and isinstance(value, list) and value}
        summary = {"包SHA256": bundle_sha, "入口SHA256": runner_sha, "原auth_and_sentinels演练持权": True,
                   "恢复原手机删除历史": transition["oldHistoryValueRestored"],
                   "原R14保真含真实R13恢复步骤": result["passed"], "检查": result["checks"],
                   "明细错误": errors, "R13首阶段执行": False}
    assert bundle_sha == sha(bundle_path) and runner_sha == sha(root / R13)
    return summary


def exact_stage(root, env, candidate, replay, work, precursor, supplement, continuation):
    def ref(name):
        return {"file": name, "sha256": sha(root / name)}

    inputs = root / INPUT
    assert not inputs.exists()
    inputs.mkdir(mode=0o700)
    review = load(candidate / POLICY_REVIEW)
    reviewed_files = review["reviewPacketFiles"]
    assert all(sha(candidate / f) == expected for f, expected in reviewed_files.items())
    all_files = sorted({*reviewed_files, POLICY_REVIEW, SUPPLEMENT})
    overrides = {SUPPLEMENT: supplement, CONTINUITY: continuation}
    new_patch = []
    for name in all_files:
        current, desired = root / name, overrides.get(name, candidate / name).read_bytes()
        if current.is_file() and current.read_bytes() == desired:
            continue
        new_patch.append({"file": name, "op": "write", "overwrite": current.is_file(),
                          "content": desired.decode("utf-8")})
    expected = {op["file"] for op in new_patch} | {GATE, MOBILE, REMOVALS}
    patch = inputs / "v2-policy-exact-patch.json"
    admit = inputs / "v2-stage-admit.json"
    baseline = inputs / "before-admission-replay.json"
    write(patch, {"ops": new_patch})
    write(admit, {"historyKey": "R12HistoricalBefore20261121ModelPolicyV2Stage",
                  "historyFields": ["approvedSourceHashes"],
                  "gateFields": {}, "addApproved": all_files, "addBase": all_files})
    shutil.copyfile(replay, baseline)
    with tempfile.TemporaryDirectory(prefix="candidate-probe-", dir=work) as scratch:
        staging = Path(scratch) / "tree"
        command(work, env, "git", "clone", "--quiet", "--no-hardlinks", "--", str(root), str(staging))
        command(staging, env, "git", "remote", "remove", "origin")
        assert not (staging / ".git/831-teaching-session").exists()
        assert sha(staging / RUNTIME) == sha(root / RUNTIME)
        exact_apply(staging, env, patch, admit)
        names = command(staging, env, "git", "-c", "core.quotepath=false", "diff", "--name-only", "HEAD").splitlines()
        names += command(staging, env, "git", "-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard").splitlines()
        changed = set(names)
        extra = changed - expected
        snapshots = {name: sha(staging / name) for name in sorted(extra)}
        assert all(name in {"开课简报基准.json"}
                   for name in extra), extra
        assert RUNTIME not in changed
        day_output = Path(scratch) / "publish"
        command(staging, env, sys.executable, "-I", "-B", TOOLS["extractor"], "--root", ".", "--out", str(day_output), "--days", "1:30")
        unknown = load(day_output / "unknown-containers.json")
        errors = load(day_output / "extraction-errors.json")
        assert not unknown and not errors
        rows = load(day_output / "published-fields.json")
        os.chdir(staging)
        try:
            spec = importlib.util.spec_from_file_location("r14_review_readonly", staging / TOOLS["acceptance"])
            adapter = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(adapter)
            reader = adapter.Reader(staging)
            adapter.TEMPLATES = tuple(dict.fromkeys(t.rstrip("。；;") for t in adapter.TEMPLATES))
            slash = adapter.scan_publication(reader, rows, SLASH, None)
            numeric = adapter.numeric_review(reader, rows, NUMERIC)
            preserved = adapter.preservation(reader)
            assert not reader.changed()
        finally:
            os.chdir(work)
        actual_outgoing_sha = sha(day_output / "published-fields.json")
        evidence = {
            "原R14字段发布实测": {"passed": slash["passed"], "字段数": len(rows), "字段报告SHA256": actual_outgoing_sha,
                                   "问题分类": slash["counts"], "旧斜线处置实用数": slash["reviewedNonDivisionSlashCount"],
                                   "未用旧处置数": len(slash["unusedSlashDispositions"])},
            "原R14数值审单实测": {"passed": numeric["passed"], "变更老师讲解或答案字段数": numeric["modifiedTeacherBodyFields"],
                                   "已审绑定字段数": numeric["boundReviewedFields"], "缺项": len(numeric["missingFields"])},
            "原R14保真实测": {"passed": preserved["passed"], "failed": [key for key, value in preserved["checks"].items() if not value]},
        }
    old = sha(root / CONTINUITY)
    new = sha(continuation)
    bundle = {
        "schema": "831-r13-reviewed-edit-bundle-v1", "actor": "GPT", "baseCommit": precursor,
        "tools": {key: ref(name) for key, name in TOOLS.items()},
        "patches": [ref(patch.relative_to(root).as_posix())], "propagate": [],
        "admitSpec": ref(admit.relative_to(root).as_posix()),
        "baseline": ref(baseline.relative_to(root).as_posix()),
        "numericReview": ref(NUMERIC), "slashReview": ref(SLASH),
        "publishPaths": sorted(changed),
        "preconditions": {name: sha(root / name) if (root / name).is_file() else None for name in sorted(changed)},
        "policyV2Transition": {"phase": "stage", "beforeSHA256": old, "afterSHA256": new},
    }
    bundle_path = inputs / "stage-bundle.json"
    write(bundle_path, bundle)
    return {"包": bundle_path.relative_to(root).as_posix(), "包SHA256": sha(bundle_path),
            "入口SHA256": sha(root / R13), "包精确工具": bundle["tools"],
            "原政策非作者审单SHA256": sha(candidate / POLICY_REVIEW),
            "政策补充核验器SHA256": sha(supplement), "新当前接续工具SHA256": sha(continuation),
            "精确基线回放SHA256": sha(baseline), "精确补丁SHA256": sha(patch), "admit说明SHA256": sha(admit),
            "拟写文件数": len(changed), "拟写相对路径": sorted(changed), "衍生元数据摘要": snapshots,
            **evidence}


def main():
    ap = argparse.ArgumentParser()
    for name in ("baseline", "candidate", "replay", "r12-patch", "r13-patch", "work"):
        ap.add_argument("--" + name, type=Path)
    ap.add_argument("--check-preservation", type=Path, help="Read an existing prepared rehearsal checkout")
    ap.add_argument("--supplement", type=Path)
    ap.add_argument("--continuity", type=Path)
    args = ap.parse_args()
    os.umask(0o077)
    env = {name: value for name, value in os.environ.items() if not name.startswith(("PYTHON", "GIT_"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_AUTHOR_NAME="831 isolated preflight", GIT_AUTHOR_EMAIL="831-preflight@example.invalid",
               GIT_COMMITTER_NAME="831 isolated preflight", GIT_COMMITTER_EMAIL="831-preflight@example.invalid")
    if args.check_preservation is not None:
        print(json.dumps(verify_current_preview(args.check_preservation.resolve(), env), ensure_ascii=False, indent=2))
        return
    setup = (args.baseline, args.candidate, args.replay, args.r12_patch, args.r13_patch, args.work,
             args.supplement, args.continuity)
    if any(path is None for path in setup):
        ap.error("preparing a checkout requires --baseline --candidate --replay --r12-patch --r13-patch --work --supplement --continuity")
    baseline, candidate, replay, r12_patch, r13_patch, work, supplement, continuation = [path.resolve() for path in setup]
    assert not work.is_relative_to(baseline) and not work.is_relative_to(candidate)
    work.mkdir(mode=0o700)
    remote, root = work / "isolated-origin.git", work / "review-checkout"
    command(work, env, "git", "init", "--bare", "--initial-branch=main", str(remote))
    command(work, env, "git", "--git-dir", str(remote), "fetch", "--quiet", str(baseline), BASE + ":refs/heads/main")
    command(work, env, "git", "clone", "--quiet", "--no-hardlinks", "--", str(remote), str(root))
    assert command(root, env, "git", "remote", "get-url", "origin").strip() == str(remote)
    assert not (root / ".git/831-teaching-session").exists()
    assert sha(root / RUNTIME) == sha(candidate / RUNTIME)
    start = command(root, env, sys.executable, "-B", "协作同步.py", "start", "--actor", "GPT",
                    "--takeover", "仅仓外独立测试裸远端；原授课端和真实课堂不在演练范围")
    claim = json.loads(start.splitlines()[0])
    assert claim["heldByThisSession"] is True
    assert (root / ".git/831-teaching-session").is_file()
    assert claim["base"] == command(work, env, "git", "--git-dir", str(remote), "rev-parse", "refs/heads/main").strip()
    for patch in (r12_patch, r13_patch):
        command(root, env, "git", "apply", str(patch))
    command(root, env, "git", "add", "--", R12, R13)
    command(root, env, "git", "commit", "-m", "仓外检出演练程序前像，不作受保护正式采用")
    precursor = command(root, env, "git", "rev-parse", "HEAD").strip()
    assert command(work, env, "git", "--git-dir", str(remote), "rev-parse", "refs/heads/main").strip() == claim["base"]
    assert sha(root / RUNTIME) == sha(candidate / RUNTIME)
    stage = exact_stage(root, env, candidate, replay, work, precursor, supplement, continuation)
    result = {
        "detachedExerciseOnly": True, "formalAuthority": False, "formalClassOrLedgerWritten": False,
        "原本地start成功及裸远端读回": True, "开课调用数": 0, "独立检出": str(root), "测试裸远端": str(remote),
        "唯一推送目的": "仓外测试裸远端；仅原start", "精确审查未签发": True,
        "本地维护领取提交": claim["base"], "仓外程序演练前像": precursor,
        "受保护程序前批正式采用": False, "R13首阶段执行": False,
        **stage,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
