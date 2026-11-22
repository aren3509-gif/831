#!/usr/bin/env python3
"""准备独立协作交接入口和精确待审输入。只读取现有检出，不签审或发布。"""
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


HERE = Path(__file__).resolve().parent
ORIGINAL = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
ENTRY = "方案/系统维护/20261114-第13轮提分/工具/一键改稿-协作交接.py"
PRIOR_SHA = "69a097a2476136a3afe2b979a5ace5785553ae7cc13524ea056a4f82d9cd5555"
REPLAY_SHA = "48f24c55a14eb218aeb2c1742681a54cbcd1061c09fd3b44c4a97e83d32c663e"
SYNC = "协作同步.py"
BRIEF = Path("R13协作交接入口.patch")
BOOT_INPUT = ".r13-sync-entry-input"
PROGRAM_INPUT = ".r13-sync-program-input"
MOBILE = "831-base-manifest.json"
GATE = "方案/课堂执行/R5当前升级准入.json"
REMOVALS = "手机删除记录.json"
R14 = "方案/系统维护/20261118-第14轮/阶段0-规则发布"
PROGRAM_PATHS = {
    "831_mobile.py", "开课简报.py",
    "方案/系统维护/20261121-发送闸门/隔离维护工具前批/学生显示附件/一键改稿.py",
}
EXPECTED_RULE_FILE = "发送闸门/规则.json"
PY_ENV = {key: value for key, value in os.environ.items() if not key.startswith(("PYTHON", "GIT_"))}
PY_ENV.update(GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0")


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, env=PY_ENV)


def imported(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def installed_entry(root, base):
    path = root / ENTRY
    need(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root), "缺真实已装独立协作入口")
    raw = path.read_bytes()
    approved = json.loads(git(root, "show", base + ":" + GATE))["approvedSourceHashes"]
    files = json.loads(git(root, "show", base + ":" + MOBILE))["files"]
    need(raw == git(root, "show", base + ":" + ENTRY) and approved.get(ENTRY) == sha(raw)
         and files.get(ENTRY) == {"bytes": len(raw), "sha256": sha(raw)}, "未见实际 Git 父像批准独立入口")
    return imported(path, "protected_installed_sync_entry")


def generate_source(prior, output):
    raw = prior.read_bytes()
    need(sha(raw) == PRIOR_SHA, "R13 前像不是旧规则终态原审版本")
    target = output / ORIGINAL
    target.parent.mkdir(parents=True)
    target.write_bytes(raw)
    patch = str(HERE / BRIEF)
    git(output, "apply", "--check", patch)
    git(output, "apply", patch)
    entry = output / ENTRY
    target.replace(entry)
    compile(entry.read_bytes(), str(entry), "exec")
    return entry


def bootstrap(root, prior, output, replay):
    base = git(root, "rev-parse", "HEAD").decode().strip()
    entry = generate_source(prior, output)
    raw = entry.read_bytes()
    original = imported(prior, "original_bootstrap_r13_runner")
    # 仅由原 R13 装一个新的程序路径，原运行器和协作工具都保持输入字节。
    need(sha((root / ORIGINAL).read_bytes()) == PRIOR_SHA, "实际检出的 R13 与原审运行器字节不符")
    need(not (root / ENTRY).exists(), "先行入口已存在，须改用对应实际已装前像")
    payload = output / BOOT_INPUT
    payload.mkdir()
    patch = payload / "独立入口程序补丁.json"
    admit = payload / "独立入口admit.json"
    baseline = payload / "已核改前回放.json"
    patch.write_bytes(encode({"ops": [{"file": ENTRY, "op": "write", "content": raw.decode("utf-8")}]}))
    admit.write_bytes(encode({"historyKey": "R12HistoricalBeforeProtectedSyncEntry",
                             "historyFields": ["approvedSourceHashes"], "gateFields": {},
                             "addApproved": [ENTRY], "addBase": [ENTRY]}))
    shutil.copyfile(replay, baseline)
    check_replay(baseline.read_bytes())
    tools = original.FIXED_TOOLS | {"acceptance": R14 + "/当前维护验收.py"}

    def source_ref(name):
        return {"file": name, "sha256": sha(original.source(root, name).read_bytes())}

    def payload_ref(path):
        return {"file": path.relative_to(output).as_posix(), "sha256": sha(path.read_bytes())}

    publish = sorted({ENTRY, MOBILE, GATE, REMOVALS})
    bundle = {"schema": original.SCHEMA, "actor": "GPT", "baseCommit": base,
              "tools": {key: source_ref(path) for key, path in tools.items()},
              "patches": [payload_ref(patch)], "propagate": [], "admitSpec": payload_ref(admit),
              "baseline": payload_ref(baseline), "numericReview": source_ref(R14 + "/数值审单.json"),
              "slashReview": source_ref(R14 + "/非除法逐项审查.json"),
              "publishPaths": publish, "preconditions": {name: source_ref(name)["sha256"]
                                                        if name != ENTRY else None for name in publish}}
    path = payload / "先行入口待审包.json"
    path.write_bytes(encode(bundle))
    return {"entrySHA256": sha(raw), "baseCommit": base, "originalRunnerSHA256": PRIOR_SHA,
            "bundle": path.relative_to(output).as_posix(), "bundleSHA256": sha(path.read_bytes()),
            "requiresExactNonAuthorReview": True, "published": False}


def bind(root, draft, output):
    base = git(root, "rev-parse", "HEAD").decode().strip()
    entry = installed_entry(root, base)
    bundle = json.loads(draft.read_bytes())
    need(bundle.get("schema") == entry.SCHEMA and bundle.get("actor") == "GPT",
         "原程序包不符合本轮的精确装入身份")
    need(bundle["baseCommit"] == base and bundle.get("policyV2Transition") is None, "原程序包父像或阶段不符")
    entry.require_installed_sync_runner(root, base)
    old = sha(git(root, "show", base + ":" + SYNC))
    operations = []
    for ref in bundle["patches"]:
        patch = entry.original_json(root, ref)
        operations.extend(patch["ops"])
    writes = [op for op in operations if entry.relative(op["file"]) == SYNC]
    need(len(writes) == 1 and writes[0].get("op") == "write" and writes[0].get("overwrite") is True,
         "原程序包需要且只能覆盖一次协作同步源码")
    new_source = writes[0]["content"].encode("utf-8")
    new = sha(new_source)
    need(new != old and bundle["tools"]["sync"] == {"file": SYNC, "sha256": old}
         and bundle["preconditions"].get(SYNC) == old and SYNC in bundle["publishPaths"],
         "原程序包未绑定实际协作旧前像或唯一发布路径")
    # 首次安装前不能只换同步程序，启用后 check/save 会调用同一批的根闸门。
    proposed = {entry.relative(op["file"]): op["content"].encode("utf-8")
                for op in operations if op.get("op") == "write"}

    def future(name):
        return proposed[name] if name in proposed else entry.source(root, name).read_bytes()

    anchor_path = "发送闸门/放行证据.py"
    required = entry.sync_installation_core(future(anchor_path))
    need(json.loads(future("发送闸门/规则.json")).get("协作同步SHA256") == new,
         "候选规则未精确绑定新协作程序")
    admitted = json.loads((root / GATE).read_bytes())["approvedSourceHashes"]
    mobile = json.loads((root / MOBILE).read_bytes())["files"]
    covered = {name for name in required if (root / name).is_file()
               and admitted.get(name) == mobile.get(name, {}).get("sha256") == sha((root / name).read_bytes())}
    seal = entry.original_json(root, bundle["admitSpec"])
    scheduled = set(bundle["publishPaths"]) & set(seal.get("addApproved", [])) & set(seal.get("addBase", []))
    need(required <= covered | scheduled, "同步换版须携同批受保护根闸门、规则、KaTeX 及宿主接线")
    bundle["syncToolTransition"] = {"beforeSHA256": old, "afterSHA256": new}
    ready = output / "协作交接精确待审包.json"
    ready.write_bytes(encode(bundle))
    return {"baseCommit": base, "entrySHA256": sha((root / ENTRY).read_bytes()),
            "bundleSHA256": sha(ready.read_bytes()), "syncToolTransition": bundle["syncToolTransition"],
            "requiresExactNonAuthorReview": True, "published": False}


def git_blob(root, commit, path):
    row = git(root, "ls-tree", "-z", commit, "--", path)
    if not row:
        return None
    need(row.startswith((b"100644 blob ", b"100755 blob ")) and row.count(b"\x00") == 1,
         "候选与实际 Git 父像只接受独立普通文件：" + path)
    return git(root, "show", commit + ":" + path)


def check_replay(raw):
    matrix = json.loads(raw)["results"]
    need(sha(raw) == REPLAY_SHA and isinstance(matrix, dict) and len(matrix) == 3546,
         "缺已实核的精确 3546 条改前回放")


def prepare_program(root, expected_base, candidate, revision, replay, assets, output):
    base = git(root, "rev-parse", "HEAD").decode().strip()
    need(base == expected_base, "指定装后父提交与当前实际 Git 父像不一致")
    entry = installed_entry(root, base)
    entry.require_installed_sync_runner(root, base)
    need(not git(root, "status", "--porcelain=v1", "-z"), "实际父像有工作区改动")
    candidate_commit = git(candidate, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    anchor = git_blob(candidate, candidate_commit, "发送闸门/放行证据.py")
    need(anchor is not None, "Git 候选缺根闸门安装核验源码")
    required = entry.sync_installation_core(anchor)
    for path in assets:
        entry.relative(path)
        asset = Path(path)
        need(asset.parent.as_posix() == "发送闸门" and asset.suffix in {".json", ".py"},
             "附加路径须为已确定的顶层闸门配置或程序：" + path)
    planned = required | PROGRAM_PATHS | set(assets)
    need(all(path in PROGRAM_PATHS or path == SYNC or path == "发送闸门.py"
             or Path(path).parent.as_posix() == "发送闸门" for path in planned),
         "候选安装清单越过程序和顶层闸门资产范围")
    before = {path: git_blob(root, base, path) for path in planned}
    after = {path: git_blob(candidate, candidate_commit, path) for path in planned}
    need(all(raw is not None for raw in after.values()), "准确候选 Git 树缺同批源码或配置")
    need(dict(json.loads(before[EXPECTED_RULE_FILE]), 协作同步SHA256=sha(after[SYNC]))
         == json.loads(after[EXPECTED_RULE_FILE]), "规则批已审源仅允许重绑本批协作程序指纹")
    writes = {path for path in sorted(planned) if after[path] != before[path]}
    need(SYNC in writes and "发送闸门.py" in writes and before["发送闸门.py"] is None,
         "精确路径须包含首次根程序与一次协作换版")
    for path in sorted(writes):
        if path.endswith(".py"):
            compile(after[path], path, "exec")
    replay_raw = replay.read_bytes()
    check_replay(replay_raw)
    payload = output / PROGRAM_INPUT
    payload.mkdir()
    patch = payload / "完整程序和必要技术资产.json"
    admit = payload / "程序交接admit.json"
    baseline = payload / "已核改前回放.json"
    patch.write_bytes(encode({"ops": [{"file": path, "op": "write", "overwrite": before[path] is not None,
                                        "content": after[path].decode("utf-8")} for path in sorted(writes)]}))
    admit.write_bytes(encode({"historyKey": "R12HistoricalBeforeProtectedSyncToolTransition",
                             "historyFields": ["approvedSourceHashes"], "gateFields": {},
                             "addApproved": sorted(planned), "addBase": sorted(planned)}))
    baseline.write_bytes(replay_raw)
    tool_paths = entry.FIXED_TOOLS | {"acceptance": R14 + "/当前维护验收.py"}
    derived = {GATE, MOBILE, REMOVALS}
    publish = writes | derived
    def payload_ref(path):
        return {"file": path.relative_to(output).as_posix(), "sha256": sha(path.read_bytes())}

    def source_ref(path):
        return {"file": path, "sha256": sha(git_blob(root, base, path))}

    with tempfile.TemporaryDirectory(prefix="831-sync-program-delta-") as temporary:
        scratch = Path(temporary)
        git(scratch, "init", "-q")
        git(scratch, "fetch", "--quiet", "--no-tags", "--", str(root), base)
        git(scratch, "checkout", "-q", "--detach", "FETCH_HEAD")
        need(not git(scratch, "remote") and not (scratch / ".git/831-teaching-session").exists(),
             "程序差分检出存在远端或权证")
        old_mobile = (scratch / REMOVALS).read_bytes()
        r12 = tool_paths["r12"]
        for args in (("apply", patch), ("rebind",), ("admit", admit)):
            subprocess.run([sys.executable, "-I", "-B", r12, *args], cwd=scratch, env=PY_ENV,
                           check=True, capture_output=True, timeout=240)
        history = entry.preserve_admit_history(scratch, r12, old_mobile)
        changed_raw = git(scratch, "diff", "--name-only", "--no-renames", "-z", "HEAD")
        changed_raw += git(scratch, "ls-files", "--others", "--exclude-standard", "-z")
        actual = {name.decode() for name in changed_raw.split(b"\x00") if name}
        need(actual == publish, "原装入差分与程序清单不齐，额外或缺失：" + "、".join(sorted(actual ^ publish)))
        need(all((scratch / path).read_bytes() == after[path] for path in planned), "装入期间程序或技术资产发生重绑")
        entry.check_sync_installation_after(scratch, {"afterSHA256": sha(after[SYNC])})
        derived_after = {path: sha((scratch / path).read_bytes()) for path in sorted(derived)}

    preconditions = {path: sha(raw) if (raw := git_blob(root, base, path)) is not None else None
                     for path in sorted(publish)}
    bundle = {"schema": entry.SCHEMA, "actor": "GPT", "baseCommit": base,
              "tools": {key: source_ref(path) for key, path in tool_paths.items()},
              "patches": [payload_ref(patch)], "propagate": [], "admitSpec": payload_ref(admit),
              "baseline": payload_ref(baseline), "numericReview": source_ref(R14 + "/数值审单.json"),
              "slashReview": source_ref(R14 + "/非除法逐项审查.json"), "publishPaths": sorted(publish),
              "preconditions": preconditions,
              "syncToolTransition": {"beforeSHA256": sha(before[SYNC]), "afterSHA256": sha(after[SYNC])}}
    ready = payload / "协作交接精确待审包.json"
    ready.write_bytes(encode(bundle))
    provenance = {"baseCommit": base, "candidateCommit": candidate_commit,
                  "candidateTree": git(candidate, "rev-parse", candidate_commit + "^{tree}").decode().strip(),
                  "entrySHA256": sha((root / ENTRY).read_bytes()), "bundleSHA256": sha(ready.read_bytes()),
                  "publishPaths": bundle["publishPaths"], "syncToolTransition": bundle["syncToolTransition"],
                  "derivedAfterSHA256": derived_after, "mobileDeletionHistoryPreserved": history["oldHistoryValueRestored"],
                  "requiresExactNonAuthorReview": True, "published": False}
    (output / "非授权差分实测.json").write_bytes(encode(provenance))
    return provenance


def check_handoff(root, bundle_path, review_path, transaction_dir):
    bundle_raw, review_raw = bundle_path.read_bytes(), review_path.read_bytes()
    bundle, review = json.loads(bundle_raw), json.loads(review_raw)
    base = git(root, "rev-parse", "HEAD").decode().strip()
    entry = installed_entry(root, base)
    data = json.loads((transaction_dir / "transaction.json").read_bytes())
    worker = json.loads((transaction_dir / "worker-logs/transaction.json").read_bytes())
    worker_context = (transaction_dir / "worker-context.json").read_bytes()
    runner_hash = sha((root / ENTRY).read_bytes())
    transition = entry.verify_sync_transition(root, bundle, review)
    proof = data.get("syncToolTransition", {})
    need(data.get("passed") is True and data.get("committed") is False and data.get("pushed") is False
         and data.get("formalFactsWritten") is False and data.get("sandboxChecksPassed") is True
         and data.get("indexAndCredentialBytesUnchanged") is True and data.get("workerCredentialCopied") is False
         and base == data.get("sourceCommit") == bundle["baseCommit"]
         and data.get("bundleSHA256") == sha(bundle_raw) == review.get("bundleSHA256") == worker.get("bundleSHA256")
         and data.get("runnerSHA256") == runner_hash == review.get("runnerSHA256") == worker.get("runnerSHA256")
         and review.get("passed") is True and review.get("nonAuthor") is True and review.get("errors") == []
         and proof == dict(transition, path=SYNC, reviewer=review["reviewer"], reviewSHA256=sha(review_raw),
                           oldToolAuthorityRecheckedBeforePublish=True), "缺本次真实完整受保护交接回执")
    before = json.loads(worker_context)["before"]
    after = worker["after"]
    need(worker.get("passed") is True and worker.get("isolatedWorker") is True and worker.get("credentialCopied") is False
         and worker.get("formalRootPublished") is False and worker.get("contextSHA256") == sha(worker_context)
         and data["publishedFiles"] == entry.changed(before, after) == sorted(bundle["publishPaths"])
         and not entry.changed(after, entry.snapshot(root, set(after)))
         and before[SYNC]["sha256"] == transition["beforeSHA256"]
         and after[SYNC]["sha256"] == transition["afterSHA256"], "交接后工作树、worker或精确清单已变化")
    # 当前工作树已经是新工具。再次鉴权只执行实际父提交的旧字节。
    need(not git(root, "diff", "--cached", "--name-only"), "正式提交前暂存区已有内容")
    entry.check_sync_installation_after(root, transition)
    entry.authenticate_old_sync(root, bundle, git(root, "show", base + ":" + SYNC))
    return {"passed": True, "baseCommit": base, "bundleSHA256": sha(bundle_raw), "runnerSHA256": runner_hash,
            "reviewer": review["reviewer"], "reviewSHA256": sha(review_raw), "publishPaths": data["publishedFiles"],
            "syncToolTransition": transition, "oldAuthorityVerifiedAgain": True, "committed": False, "pushed": False}


def seal_private_program(root, bundle_path, review_path, transaction_dir, remote, archive):
    result = check_handoff(root, bundle_path, review_path, transaction_dir)
    base, transition = result["baseCommit"], result["syncToolTransition"]
    files = result["publishPaths"]
    need(remote.parent == root.parent and remote.name == "私有协作测试裸库.git"
         and git(root, "remote").split() == [b"origin"]
         and git(root, "remote", "get-url", "origin").decode().strip() == str(remote)
         and git(root, "remote", "get-url", "--push", "origin").decode().strip() == str(remote),
         "旧保存限定同一演练目录内已存在的私有 file 裸库")

    def remote_commit():
        return git(remote, "rev-parse", "refs/heads/main").decode().strip()

    need(git(remote, "rev-parse", "--is-bare-repository").strip() == b"true" and remote_commit() == base,
         "私有裸库必须由原工具核到确切演练父像")
    payload = root / PROGRAM_INPUT
    need(bundle_path.parent == review_path.parent == payload and payload.is_dir() and not payload.is_symlink()
         and archive.parent == root.parent and not archive.exists(), "原始精确输入须一起留档在演练目录")
    bundle = json.loads(bundle_path.read_bytes())
    approved_rel = {bundle_path.relative_to(root).as_posix(), review_path.relative_to(root).as_posix()}
    refs = [*bundle["patches"], bundle["admitSpec"], bundle["baseline"], *bundle.get("propagate", [])]
    for ref in refs:
        need(Path(ref["file"]).parent.as_posix() == PROGRAM_INPUT, "原始输入留档只接受同一精确批包")
        approved_rel.add(ref["file"])
    need({path.relative_to(root).as_posix() for path in payload.iterdir() if path.is_file() and not path.is_symlink()}
         == approved_rel and len(list(payload.iterdir())) == len(approved_rel), "原批包目录存在未核定内容")
    old = git_blob(root, base, SYNC)
    need(sha(old) == transition["beforeSHA256"], "父提交旧保存入口不等于已审字节")
    frozen = ("授课权.json", "方案/课堂执行/正式课堂运行证据R5.json")
    need(not set(frozen) & set(files), "私有程序封口禁止涉及课堂或授课权变更")
    command = ("import hashlib, sys\n"
               "raw = sys.stdin.buffer.read()\n"
               "filename, expected, *args = sys.argv[1:]\n"
               "if hashlib.sha256(raw).hexdigest() != expected: raise ValueError('旧保存源码校验失败')\n"
               "sys.argv = [filename, *args]\n"
               "exec(compile(raw, filename, 'exec'), {'__file__': filename, '__name__': '__main__'})\n")

    def save(*options):
        env = PY_ENV | {"GIT_AUTHOR_NAME": "831 本机隔离演练", "GIT_AUTHOR_EMAIL": "831-private@example.invalid",
                        "GIT_COMMITTER_NAME": "831 本机隔离演练", "GIT_COMMITTER_EMAIL": "831-private@example.invalid"}
        process = subprocess.run([sys.executable, "-I", "-B", "-c", command, str(root / SYNC),
                                  transition["beforeSHA256"], "save", "--base", base, "--actor", bundle["actor"],
                                  "--message", "程序首装：私有演练实际受保护换版", *options, "--", *files],
                                 input=old, cwd=root, env=env, capture_output=True, timeout=180)
        need(process.returncode == 0, "原旧保存拒绝：" + process.stderr.decode("utf-8", "replace")[-1200:])
        return json.loads(process.stdout)

    payload.rename(archive)
    try:
        planned = save("--dry-run")
        need(planned.get("passed") is True and planned.get("dryRun") is True and planned.get("files") == files,
             "原旧保存干跑与实际受保护事务清单不同")
        installed_entry(root, base).authenticate_old_sync(root, bundle, old)
        saved = save()
    except BaseException:
        if git(root, "rev-parse", "HEAD").decode().strip() == base:
            archive.rename(payload)
        raise
    revision = saved.get("commit")
    readback = git(root, "diff-tree", "--no-commit-id", "-r", "--name-only", "-z", base, revision)
    need(saved.get("passed") is True and saved.get("pushed") is True and saved.get("released") is False
         and revision == remote_commit() == git(root, "rev-parse", "HEAD").decode().strip()
         and git(root, "rev-parse", "HEAD^").decode().strip() == base
         and sorted(path.decode() for path in readback.split(b"\x00") if path) == files
         and not git(root, "status", "--porcelain=v1", "-z")
         and all(git_blob(root, base, path) == git_blob(root, revision, path) for path in frozen),
         "本机已提交，但原保存结果、实际 Git 树或保护事实读回不符")
    proof = imported(root / "发送闸门/放行证据.py", "first_program_installation").locate_installation(root)
    need(proof["commit"] == revision and proof["core"].get(SYNC) == transition["afterSHA256"],
         "本机已提交，但根程序的唯一实际首安装锚未同一封入")
    return result | {"committed": True, "privateRemoteOnly": True, "pushed": True, "commit": revision,
                     "firstInstallationAnchor": proof, "productAuthorizationIssued": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)
    code = sub.add_parser("生成入口")
    code.add_argument("--原终态运行器", type=Path, required=True)
    boot = sub.add_parser("准备先行")
    boot.add_argument("--原终态运行器", type=Path, required=True)
    boot.add_argument("--实际检出", type=Path, required=True)
    boot.add_argument("--改前回放", type=Path, required=True)
    sync = sub.add_parser("绑定交接")
    sync.add_argument("--实际检出", type=Path, required=True)
    sync.add_argument("--原程序包", type=Path, required=True)
    program = sub.add_parser("准备完整交接")
    program.add_argument("--实际检出", type=Path, required=True)
    program.add_argument("--实际父提交", required=True)
    program.add_argument("--候选库", type=Path, required=True)
    program.add_argument("--候选提交", required=True)
    program.add_argument("--改前回放", type=Path, required=True)
    program.add_argument("--技术资产", action="append", default=[])
    handoff = sub.add_parser("核交接")
    seal = sub.add_parser("封口私有换版")
    for command in (handoff, seal):
        command.add_argument("--实际检出", type=Path, required=True)
        command.add_argument("--交接包", type=Path, required=True)
        command.add_argument("--实际非作者审单", type=Path, required=True)
        command.add_argument("--实际交接事务目录", type=Path, required=True)
    seal.add_argument("--私有裸库", type=Path, required=True)
    seal.add_argument("--原始输入归档", type=Path, required=True)
    for cmd in (code, boot, sync, program):
        cmd.add_argument("--输出", type=Path, required=True)
    a = parser.parse_args()
    root = a.实际检出.resolve(strict=True) if hasattr(a, "实际检出") else None
    if a.stage in {"核交接", "封口私有换版"}:
        inputs = (root, a.交接包.resolve(strict=True), a.实际非作者审单.resolve(strict=True),
                  a.实际交接事务目录.resolve(strict=True))
        if a.stage == "核交接":
            report = check_handoff(*inputs)
        else:
            report = seal_private_program(*inputs, a.私有裸库.resolve(strict=True), a.原始输入归档.resolve())
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    out = a.输出.resolve()
    need(not out.is_relative_to(HERE.parents[3]) and (root is None or not out.is_relative_to(root)),
         "输出必须在交接仓和实际检出之外")
    os.umask(0o077)
    out.mkdir()
    if a.stage == "生成入口":
        entry = generate_source(a.原终态运行器.resolve(strict=True), out)
        report = {"entry": str(entry), "entrySHA256": sha(entry.read_bytes()), "published": False}
    elif a.stage == "准备先行":
        report = bootstrap(root, a.原终态运行器.resolve(strict=True), out, a.改前回放.resolve(strict=True))
    elif a.stage == "准备完整交接":
        candidate = a.候选库.resolve(strict=True)
        need(not out.is_relative_to(candidate), "输出必须在候选库之外")
        report = prepare_program(root, a.实际父提交, candidate, a.候选提交, a.改前回放.resolve(strict=True), a.技术资产, out)
    else:
        report = bind(root, a.原程序包.resolve(strict=True), out)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
