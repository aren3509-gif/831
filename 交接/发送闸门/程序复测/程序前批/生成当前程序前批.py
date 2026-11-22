#!/usr/bin/env python3
"""从精确 Git 对象生成并复验发送闸门纯程序前批。"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


BASE = "944a50075cacb8e8ffe7579d79c5c4744791c049"
CANDIDATE = "3207c5a5e463795f40eed5593c3f07dd4c3e557d"
HISTORY = "方案/系统维护/20261118-第14轮/阶段0-规则发布/改前回放.json"
HISTORY_SHA = "48f24c55a14eb218aeb2c1742681a54cbcd1061c09fd3b44c4a97e83d32c663e"
R12 = "方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py"
R13 = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
R14 = "方案/系统维护/20261118-第14轮/阶段0-规则发布"
RUNTIME = "方案/课堂执行/正式课堂运行证据R5.json"
REGISTRY = "方案/课堂执行/已审课堂活动登记R5.json"
CFG = "方案/30天任务配置.json"
CLASS_GATE = "方案/课堂执行/课堂准入核验R5.py"
GATE = "方案/课堂执行/R5当前升级准入.json"
MOBILE = "831-base-manifest.json"
REMOVALS = "手机删除记录.json"
SYNC = "协作同步.py"
CONTINUITY = "方案/课堂执行/核验R12当前接续.py"
RECEIPTS = {GATE, MOBILE, REMOVALS}
CORE_ASSETS = ("发送闸门/规则.json", "发送闸门/说明.md", "发送闸门/katex.json", "发送闸门/经济学题簇.json")
INPUT = ".831-program-front"
ENV = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "PYTHON"))}
ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
           GIT_OPTIONAL_LOCKS="0")


def need(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def record(path, value):
    path.write_bytes(encode(value))


def run(root, *argv, allow_failure=False):
    replay = R12 in argv and 'verify' in argv
    result = subprocess.run(argv, cwd=root, env=ENV, capture_output=True, timeout=1200 if replay else 240)
    if not allow_failure:
        need(result.returncode == 0, str(argv[:4]) + "\n" +
             result.stderr.decode("utf-8", "replace")[-1800:])
    return result


def git(root, *args):
    return run(root, "git", *args).stdout


def py(root, *args, allow_failure=False):
    return run(root, sys.executable, "-I", "-B", *map(str, args), allow_failure=allow_failure)


def blob(repo, commit, path):
    return git(repo, "show", commit + ":" + path)


def changed(root):
    return {item.decode() for item in (
        git(root, "diff", "--name-only", "--no-renames", "-z", "HEAD") +
        git(root, "ls-files", "--others", "--exclude-standard", "-z")
    ).split(b"\0") if item}


def imported(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rejected(fn):
    try:
        fn()
    except (ValueError, RuntimeError, SystemExit, subprocess.CalledProcessError) as exc:
        return str(exc)
    raise RuntimeError("守卫意外放过当前差分")


def observe(proc, root):
    detail = (proc.stderr or proc.stdout).decode("utf-8", "replace").replace(str(root), "<仓外检出>")
    return {"exit": proc.returncode, "detail": detail[-850:]}


def prepare(base_repo, candidate_repo, output, lab, current=False):
    base = git(base_repo, "rev-parse", "--verify", BASE + "^{commit}").decode().strip()
    revision = CANDIDATE
    if current:
        manifest = json.loads((Path(__file__).resolve().parents[1] / "程序候选指纹.json").read_bytes())
        revision = manifest["隔离程序提交"]
    candidate = git(candidate_repo, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    tree = git(candidate_repo, "rev-parse", candidate + "^{tree}").decode().strip()
    parts = git(candidate_repo, "diff", "--name-status", "--no-renames", "-z", base, candidate, "--", "*.py").split(b"\0")
    deltas = {path.decode(): state.decode() for state, path in zip(parts[:-1:2], parts[1:-1:2], strict=True)}
    original = git(candidate_repo, "diff", "--name-only", "--no-renames", "-z", base, CANDIDATE, "--", "*.py")
    paths = {name.decode() for name in original.split(b"\0") if name}
    need(len(paths) == 13 and {SYNC, CONTINUITY} <= paths, "原批程序路径与交接不符")
    if current:
        need(tree == manifest["树"], "当前程序完整 Git 树不符")
        paths.update(("发送闸门/完整正文排版.py", "方案/会话交接/20261121-模型政策v2-装后证据补充/核验政策装后证据.py"))
    need(set(deltas) == paths and set(deltas.values()) == {"A", "M"},
         "当前纯程序差分范围与已核定 Git 对象不符")
    ops, fingerprints = [], {}
    for path, status in sorted(deltas.items()):
        desired = blob(candidate_repo, candidate, path)
        old_sha = sha(blob(base_repo, base, path)) if status == "M" else None
        ops.append({"file": path, "op": "write", "overwrite": status == "M", "content": desired.decode("utf-8")})
        fingerprints[path] = {"beforeSHA256": old_sha, "afterSHA256": sha(desired), "bytes": len(desired)}
        compile(desired, path, "exec")
    replay_source = json.loads(blob(base_repo, base, HISTORY))["results"]
    replay = encode({"baseCommit": base, "results": replay_source})
    need(len(replay_source) == 3546 and sha(replay) == HISTORY_SHA, "历史回放无法逐字复用")
    patch = "纯程序R12补丁.json"
    admit = "仅仓外程序预演admit.json"
    baseline = "已实核改前回放.json"
    bundle_name = "待审R13输入.json"
    record(output / patch, {"ops": ops})
    record(output / admit, {"historyKey": "R12HistoricalBefore20261122GateProgramFront",
                           "historyFields": ["approvedSourceHashes"], "gateFields": {},
                           "addApproved": sorted(deltas), "addBase": sorted(deltas)})
    (output / baseline).write_bytes(replay)

    root = lab / "检出"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "fetch", "--no-tags", "--", str(base_repo), base)
    git(root, "checkout", "-q", "--detach", "FETCH_HEAD")
    need(not git(root, "remote") and not (root / ".git/831-teaching-session").exists(), "仓外试验出现远端或授课凭据")
    frozen = (RUNTIME, REGISTRY, CFG, CLASS_GATE, "授课权.json")
    preserve = {path: sha((root / path).read_bytes()) for path in frozen}
    runner = imported(root / R13, "actual_r13_program")
    tool_paths = runner.FIXED_TOOLS | {"acceptance": R14 + "/当前维护验收.py"}
    direct_inputs = {path: sha((root / path).read_bytes()) for path in tool_paths.values()}
    original_removals = (root / REMOVALS).read_bytes()
    output_apply = json.loads(py(root, R12, "apply", output / patch).stdout)
    need(output_apply == {"applied": len(ops), "files": sorted(deltas), "rewrites": 0}
         and changed(root) == set(deltas), "R12 apply 含未声明路径")
    need(all(sha((root / path).read_bytes()) == state["afterSHA256"] for path, state in fingerprints.items()),
         "R12 apply 后像字节与候选不符")
    exact_guard = {}
    for path in (SYNC, CONTINUITY):
        exact_guard[path] = rejected(lambda: runner.guard_immutable(root, {path: direct_inputs[path]}))
    rebinding = json.loads(py(root, R12, "rebind").stdout)
    before_admit = changed(root)
    py(root, R12, "admit", output / admit)
    conservation = runner.preserve_admit_history(root, R12, original_removals)
    publish = sorted(changed(root))
    need(set(publish) == before_admit | RECEIPTS, "R12 admit 产出意外路径")
    need({path: sha((root / path).read_bytes()) for path in frozen} == preserve, "试验改动正式事实或冻结源")
    result_path = lab / "当前纯程序准入verify.json"
    py(root, R12, "verify", result_path, output / baseline)
    checks = json.loads(result_path.read_bytes())["checks"]
    diff = checks["全部材料准入回放"]
    need(diff["requests"] == 3546, "当前回放数量偏离原实查")
    continuity = py(root, CONTINUITY, allow_failure=True)
    brief = py(root, "开课简报.py", "--更新摘要基准", "当前程序候选同批摘要待精确复核", allow_failure=True)
    need(continuity.returncode != 0 and brief.returncode != 0, "应独立核对新出现的接续或简报结果")
    need(changed(root) == set(publish), "只读复测意外变化写入清单")

    def source_ref(path):
        return {"file": path, "sha256": sha(blob(base_repo, base, path))}

    def input_ref(name):
        return {"file": INPUT + "/" + name, "sha256": sha((output / name).read_bytes())}

    def checked_before(path):
        if path in fingerprints:
            return fingerprints[path]["beforeSHA256"]
        return sha(blob(base_repo, base, path))

    bundle = {"schema": runner.SCHEMA, "actor": "GPT", "baseCommit": base,
              "tools": {key: source_ref(path) for key, path in tool_paths.items()},
              "patches": [input_ref(patch)], "propagate": [],
              "admitSpec": input_ref(admit), "baseline": input_ref(baseline),
              "numericReview": source_ref(R14 + "/数值审单.json"),
              "slashReview": source_ref(R14 + "/非除法逐项审查.json"),
              "publishPaths": publish, "preconditions": {path: checked_before(path) for path in publish}}
    record(output / bundle_name, bundle)
    staged_inputs = root / INPUT
    staged_inputs.mkdir()
    for name in (patch, admit, baseline, bundle_name):
        (staged_inputs / name).write_bytes((output / name).read_bytes())
    historical_review = Path(__file__).resolve().parents[1] / "政策装入复验/R13装后读回/首阶段独立审查.json"
    review_name = INPUT + "/旧政策实审反例.json"
    (root / review_name).write_bytes(historical_review.read_bytes())
    old_review = py(root, R13, "--bundle", INPUT + "/" + bundle_name, "--review", review_name,
                    "--out", lab / "拒绝旧审单", allow_failure=True)
    need(old_review.returncode != 0 and b"bundle/" in old_review.stdout and
         not (lab / "拒绝旧审单/checkout").exists(), "现行入口意外接纳旧精确审单")
    auth = rejected(lambda: runner.auth_and_sentinels(root, bundle))
    anchor = imported(candidate_repo / "发送闸门/放行证据.py", "candidate_installation_anchor")
    need(git(candidate_repo, "rev-parse", "HEAD").decode().strip() == candidate and not changed(candidate_repo),
         "安装锚探针要求确切候选检出")
    anchor_failure = rejected(lambda: anchor.locate_installation(candidate_repo))
    bundle_raw = (output / bundle_name).read_bytes()
    return {"基准": base, "候选": candidate, "候选树": tree,
            "纯程序": fingerprints, "原R12精确写入": output_apply, "原R12重绑变化": rebinding,
            "拟写路径": publish, "手机删除历史已按原R13保真": conservation["oldHistoryValueRestored"],
            "冻结保真SHA256": preserve,
            "历史回放": {"SHA256": HISTORY_SHA, "条数": len(replay_source), "原证据路径": HISTORY,
                         "旧回放重新执行次数": 0},
            "本次当前后像回放": {"条数": diff["requests"], "差异": len(diff["differences"]),
                               "各验核": {key: val["passed"] for key, val in checks.items()}},
            "原R13既有固定工具实际拒绝": exact_guard, "真实旧政策审单对新包原入口拒绝": observe(old_review, root),
            "独立检出没有维护凭据": auth, "默认接续实际结果": observe(continuity, root),
            "简报摘要生成实际结果": observe(brief, root),
            "候选现有提交安装锚实际拒绝": anchor_failure,
            "现有核心锚是否覆盖普通日续时宿主接线": "发送闸门/普通日续时宿主接线.py" in anchor.INSTALL_CORE,
            "首个安装锚尚缺的非程序核心工件": {path: sha(blob(candidate_repo, candidate, path))
                                               for path in CORE_ASSETS},
            "当前未获精确审单": True,
            "待审包SHA256": sha(bundle_raw), "原入口SHA256": sha((root / R13).read_bytes()),
            "课件写入": 0, "远端写入": 0, "正式装入": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--当前程序", action="store_true", help="使用交接分支当前已核程序指纹")
    for name in ("基准库", "候选库", "输出"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    base, candidate = args.基准库.resolve(strict=True), args.候选库.resolve(strict=True)
    output = args.输出.resolve()
    need(not any(output.is_relative_to(repo) for repo in (base, candidate)), "输出须在两份输入仓库之外")
    os.umask(0o077)
    output.mkdir()
    with tempfile.TemporaryDirectory(prefix="831-current-program-front-") as scratch:
        result = prepare(base, candidate, output, Path(scratch), current=args.当前程序)
    record(output / "当前差分实测.json", result)
    sys.stdout.buffer.write(encode(result))


if __name__ == "__main__":
    main()
