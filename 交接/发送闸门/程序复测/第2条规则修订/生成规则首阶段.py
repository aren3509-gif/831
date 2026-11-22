#!/usr/bin/env python3
"""生成第2条批1的仓外待采用首阶段输入，并运行原核验组件。"""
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
HISTORY = HERE.parent / "政策装入复验"
POLICY = HISTORY / "R13装后读回"
BASE = "944a50075cacb8e8ffe7579d79c5c4744791c049"
CONFIRM = "发送闸门/追加/对照确认.json"
CONFIRM_HASH = "5c7f4f50ccdad3dab92d03be3fde22df0a062dd9f0222c167740d20c27212863"
BRIEF = "开课简报.py"
BRIEF_BASE = "开课简报基准.json"
REGISTRY = "方案/课堂执行/已审课堂活动登记R5.json"
REGISTRY_COPY = "资料/教学备课/R5完整复验/活动与子阶段登记.json"
PARAGRAPH_MAP = "逐日正文精确来源与段落映射.json"
GUIDE = "方案/课堂执行/预留整卷取舍与核卷执行.md"
DERIVED = (REGISTRY, REGISTRY_COPY, PARAGRAPH_MAP)
FROZEN = ("方案/30天任务配置.json", "方案/课堂执行/正式课堂运行证据R5.json",
          "方案/课堂执行/课堂准入核验R5.py", "授课权.json")
RULE_FILES = (
    "AGENTS.md", "CLAUDE.md", "交接状态.md", "从这里开始.md", "协作入口.md",
    "接续.md", "教学内容记录/内容索引.md", "系统状态.json", "手机课堂记录/831讲课框架.md",
    "手机课堂记录/系统改进约定.md", "方案/30天带学规划.md", "方案/带学规则.json", "方案/带学规则.md",
    "方案/2024宏观第一题_增补执行.md", "方案/系统维护/20261121-发送闸门/README.md",
    "方案/系统维护/20261121-发送闸门/给GPT的续做指令.md", "方案/系统维护/20261121-发送闸门/闸门方案.md",
    "方案/课堂执行/个性化持续改进闭环.md", "方案/课堂执行/分轮准入字段与执行R5.md",
    "方案/课堂执行/已认可讲解与课堂组织基准.md", "方案/课堂执行/教学执行与接续检查.md",
    "方案/课堂执行/教师判读核答与课堂走查.md", "方案/课堂执行/日结三方复盘与次日改进闭环.md",
    "方案/课堂执行/正式教学新会话交接.md", "方案/课堂执行/现行与历史版本边界R8.md",
    "方案/课堂执行/第13轮开头练与周限时练执行.md", "方案/课堂执行/第13轮提分规则.md",
    "方案/课堂执行/系统教师问题闭环/实际执行说明.md",
    "方案/课堂执行/系统教师问题闭环/教师问题与预防表.json",
    "方案/课堂执行/系统教师问题闭环/教师问题与预防表.md",
    "方案/课堂执行/系统教师问题闭环/系统问题与预防表.json",
    "方案/课堂执行/系统教师问题闭环/系统问题与预防表.md",
    "方案/课堂执行/课前证据复用与恢复执行.md", "方案/课堂执行/课堂发送前核对.md",
    "方案/课堂执行/预留整卷取舍与核卷执行.md", "资料/教学备课/同类训练组织与答卷释放.md",
    "资料/教学备课/教师使用入口.md", "发送闸门/说明.md", "发送闸门/规则.json",
    "发送闸门/追加/回归样例.json", "发送闸门/追加/审查项细化.json", CONFIRM,
    "发送闸门/追加/机械规则.json", "发送闸门/追加/考核池.json", BRIEF,
)


def imported(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


history = imported("policy_stage_history", POLICY / "生成首阶段.py")
parent = imported("program_input_helpers", HERE.parent / "程序前批/生成当前程序前批.py")
R12, R13, CONTINUITY = history.R12, history.R13, history.CONTINUITY
INPUT = history.INPUT
ENV = parent.ENV | {"GIT_AUTHOR_NAME": "831 仓外树预演", "GIT_AUTHOR_EMAIL": "831-preflight@example.invalid",
                    "GIT_COMMITTER_NAME": "831 仓外树预演", "GIT_COMMITTER_EMAIL": "831-preflight@example.invalid"}


def command(root, *argv):
    return history.command(root, ENV, *argv)


def git(root, *args):
    return command(root, "git", *args).strip()


def checkout(root, source, commit):
    root.mkdir()
    git(root, "init", "-q")
    git(root, "fetch", "--no-tags", "--", str(source), commit)
    git(root, "checkout", "-q", "--detach", "FETCH_HEAD")
    if git(root, "remote") or (root / ".git/831-teaching-session").exists():
        raise RuntimeError("预演检出出现真实远端或凭据")


def claim_local_test_authority(root, source, work):
    remote = work / "私有协作测试裸库.git"
    git(work, "init", "--bare", "--initial-branch=main", str(remote))
    git(work, "--git-dir", str(remote), "fetch", "--quiet", str(source), BASE + ":refs/heads/main")
    git(work, "clone", "--quiet", "--no-hardlinks", "--", str(remote), str(root))
    if git(root, "remote", "get-url", "origin") != str(remote):
        raise RuntimeError("原协作领取只可连接本次私有裸库")
    if (root / ".git/831-teaching-session").exists():
        raise RuntimeError("独立检出意外带入授课凭据")
    output = command(root, sys.executable, "-I", "-B", "协作同步.py", "start", "--actor", "GPT", "--takeover",
                     "仅本次私有裸库模拟规则维护，真实课堂与正式远端均不在范围")
    claimed = json.loads(output.splitlines()[0])
    if (claimed.get("heldByThisSession") is not True or claimed.get("base") != git(root, "rev-parse", "HEAD")
            or git(work, "--git-dir", str(remote), "rev-parse", "refs/heads/main") != claimed["base"]):
        raise RuntimeError("原协作未按自己的实物领取并读回")
    return claimed["base"]


def rebinding_matches(root, updated):
    old_guide = history.sha(root / GUIDE)
    new_guide = history.sha(updated / GUIDE)
    for name in (REGISTRY, REGISTRY_COPY):
        expected = history.load(root / name)
        if expected["readSourceHashes"][GUIDE] != old_guide:
            return False
        expected["readSourceHashes"][GUIDE] = new_guide
        for index in (0, 1):
            ref = expected["timedGroups"][index]["executionGuide"]
            if (ref["file"], ref["sha256"], ref["valueSHA256"]) != (GUIDE, old_guide, old_guide):
                return False
            ref["sha256"] = ref["valueSHA256"] = new_guide
        if expected != history.load(updated / name):
            return False
    expected = history.load(root / PARAGRAPH_MAP)
    ref = expected["currentWeek1TeachingView"]["sourceRegistry"]
    if ref["sha256"] != history.sha(root / REGISTRY_COPY):
        return False
    ref["sha256"] = history.sha(updated / REGISTRY_COPY)
    return expected == history.load(updated / PARAGRAPH_MAP)


def write_file(root, name, raw):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def git_snapshot(root, msg, paths):
    git(root, "add", "--", *paths)
    git(root, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", msg)
    return git(root, "rev-parse", "HEAD")


def planned_sources(root, candidate, work, precursor):
    reviewed_paths = history.load(candidate / history.POLICY_REVIEW)["reviewPacketFiles"]
    for name, expected in reviewed_paths.items():
        if history.sha(candidate / name) != expected:
            raise RuntimeError("历史v2审单字节漂移：" + name)
    desired = {name: (candidate / name).read_bytes()
               for name in sorted(set(RULE_FILES) | set(reviewed_paths) | {history.POLICY_REVIEW})}
    desired[history.SUPPLEMENT] = (POLICY / "核验政策装后证据.py").read_bytes()
    if hashlib.sha256(desired[CONFIRM]).hexdigest() != CONFIRM_HASH:
        raise RuntimeError("规则确认后像非本次实核字节")

    planned = work / "简报计划树"
    checkout(planned, root, precursor)
    for name, raw in desired.items():
        write_file(planned, name, raw)
    git(planned, "apply", str(POLICY / "R12接续新路由.patch"))
    desired[CONTINUITY] = (planned / CONTINUITY).read_bytes()
    planned_oid = git_snapshot(planned, "隔离拟议批1规则与政策字节供原简报核对", list(desired))
    brief_source = imported("actual_rule_brief", planned / BRIEF)
    original_reviewed = history.load(planned / BRIEF_BASE)["reviewed"]
    command(planned, sys.executable, "-I", "-B", BRIEF, "--更新摘要基准",
            "本批规则、发送闸门说明及模型政策候选已在仓外计划树逐项登记，进入独立复核。")
    generated = history.load(planned / BRIEF_BASE)
    expected = {name: history.sha(planned / name) for name in brief_source.RULE_FILES}
    if (generated["reviewed"] != original_reviewed or generated["pending"]["commit"] != planned_oid
            or generated["pending"]["digestCovers"] != expected
            or generated["pending"]["digestSHA256"] != parent.sha(brief_source.DIGEST.encode("utf-8"))):
        raise RuntimeError("原简报待复核文件与批1计划树不符")
    desired[BRIEF_BASE] = (planned / BRIEF_BASE).read_bytes()
    git(planned, "update-ref", "refs/heads/rule-first-stage-brief-source", planned_oid)
    git(planned, "bundle", "create", str(work / "简报源实物.bundle"),
        "refs/heads/rule-first-stage-brief-source", "^" + precursor)
    return desired, planned_oid, expected


def prepare(root, source, candidate, work, claim):
    if claim:
        authority_base = claim_local_test_authority(root, source, work)
    else:
        checkout(root, source, BASE)
        authority_base = None
    sealed = {name: history.sha(root / name) for name in FROZEN}
    for patch in (HISTORY / "R12重绑/R12重绑与历史前像.patch", POLICY / "R13两步读回累计.patch"):
        git(root, "apply", str(patch))
    previous_bundle = history.load(POLICY / "首阶段精确包.json")
    previous_tx = history.load(POLICY / "新版首阶段实际事务.json")
    if (history.sha(root / R12) != previous_bundle["tools"]["r12"]["sha256"]
            or history.sha(root / R13) != previous_tx["runnerSHA256"]):
        raise RuntimeError("先行工具字节与实际仓外历史不符")
    git(root, "apply", str(HERE / "R12保留简报已复核原件.patch"))
    precursor = git_snapshot(root, "仓外待审装入工具前像，不作正式采用", [R12, R13])
    git(root, "update-ref", "refs/heads/rule-first-stage-tools", precursor)
    git(root, "bundle", "create", str(work / "先行工具前像.bundle"), "refs/heads/rule-first-stage-tools", "^" + BASE)
    desired, brief_parent, brief_hashes = planned_sources(root, candidate, work, precursor)
    inputs = root / INPUT
    inputs.mkdir()
    patch, admit, replay = (inputs / name for name in ("第2条完整规则及v2精确补丁.json",
                                                      "第2条完整首阶段admit.json", "原3546条改前回放.json"))
    new_ops = [{"file": name, "op": "write", "overwrite": (root / name).is_file(),
                 "content": raw.decode("utf-8")} for name, raw in sorted(desired.items())
               if not (root / name).is_file() or (root / name).read_bytes() != raw]
    replay_raw = parent.encode({"baseCommit": BASE, "results": json.loads(parent.blob(source, BASE, parent.HISTORY))["results"]})
    if parent.sha(replay_raw) != parent.HISTORY_SHA:
        raise RuntimeError("原回放精确指纹不符")
    replay.write_bytes(replay_raw)
    history.write(patch, {"ops": new_ops})
    history.write(admit, {"historyKey": "R12HistoricalBefore20261122GateRulesAndPolicyV2Stage",
                          "historyFields": ["approvedSourceHashes"], "gateFields": {},
                          "addApproved": sorted(desired), "addBase": sorted(desired)})
    allowed = sorted({item["file"] for item in new_ops} | parent.RECEIPTS | set(DERIVED))
    runner = imported("exact_rule_stage_runner", root / R13)

    def ref(name):
        return {"file": name, "sha256": history.sha(root / name)}

    bundle = {"schema": runner.SCHEMA, "actor": "GPT", "baseCommit": precursor,
              "tools": {label: ref(name) for label, name in history.TOOLS.items()},
              "patches": [ref(patch.relative_to(root).as_posix())], "propagate": [],
              "admitSpec": ref(admit.relative_to(root).as_posix()),
              "baseline": ref(replay.relative_to(root).as_posix()),
              "numericReview": ref(history.NUMERIC), "slashReview": ref(history.SLASH),
              "publishPaths": allowed,
              "preconditions": {name: history.sha(root / name) if (root / name).is_file() else None for name in allowed},
              "policyV2Transition": {"phase": "stage", "beforeSHA256": history.sha(root / CONTINUITY),
                                    "afterSHA256": parent.sha(desired[CONTINUITY])}}
    bundle_file = inputs / "stage-bundle.json"
    history.write(bundle_file, bundle)
    if claim:
        runner.auth_and_sentinels(root, bundle)
    direct = [*bundle["tools"].values(), *bundle["patches"], *[bundle[k] for k in ("admitSpec", "baseline", "numericReview", "slashReview")],
              ref(bundle_file.relative_to(root).as_posix()), ref(R13)]
    immutable = {r["file"]: r["sha256"] for r in direct}
    summary = {"测试范围": "第2条批1完整规则及v2待采用首阶段；组件独立隔离复测",
               "旧正式基准": BASE, "拟议实际装入父像": precursor, "简报真实发散树": brief_parent,
               "简报覆盖": brief_hashes, "简报基准SHA256": parent.sha(desired[BRIEF_BASE]),
               "最终对照确认SHA256": CONFIRM_HASH, "精确包": str(bundle_file), "包SHA256": history.sha(bundle_file),
               "入口SHA256": history.sha(root / R13), "R12入口SHA256": history.sha(root / R12),
               "精确补丁SHA256": history.sha(patch), "变更路由": allowed,
               "原协作私有测试裸库实际领权父像": authority_base,
               "原独审v2范围复用": "已核绑定文件实物，接续工具使用原审过的R12新路由；新包需非作者核准",
               "正式审单签发": False, "实际装入": False, "正式远端写入": 0}
    history.write(work / "首阶段待审元数据.json", summary)
    staging = work / "组件对照检出"
    checkout(staging, root, precursor)
    shutil.copytree(inputs, staging / INPUT)
    products = runner.Products(work / "R13组件实测", staging)
    before = runner.snapshot(staging, set(allowed) | set(immutable))
    previous = os.environ.copy()
    os.environ.clear()
    os.environ.update(ENV)
    try:
        after = runner.run_chain(staging, bundle, immutable, before, products)
    except (Exception, SystemExit) as error:
        summary["原R13隔离组件"] = {"passed": False, "error": str(error), "steps": products.events}
    else:
        if set(runner.changed(before, after)) != set(allowed):
            raise RuntimeError("声明与真实后像变更集合不符")
        summary["原R13隔离组件"] = {"passed": True, "steps": products.events}
    finally:
        os.environ.clear()
        os.environ.update(previous)
    if sealed != {name: history.sha(staging / name) for name in FROZEN}:
        raise RuntimeError("原运行账或课堂冻结路径已变化")
    if not rebinding_matches(root, staging):
        raise RuntimeError("11处登记/映射派生超出原发文等字节和执行规则摘要的精确范围")
    if history.load(root / BRIEF_BASE)["reviewed"] != history.load(staging / BRIEF_BASE)["reviewed"]:
        raise RuntimeError("规则批组件改动简报已复核原件")
    if (staging / BRIEF_BASE).read_bytes() != desired[BRIEF_BASE]:
        raise RuntimeError("规则批组件改动原简报命令生成的待复核基准")
    summary["11处登记映射派生完整匹配"] = True
    summary["简报已复核与待复核保持原计划字节"] = True
    summary["冻结路径SHA256"] = sealed
    history.write(work / "首阶段待审元数据.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("基准库", "规则候选", "仓外输出"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--领取隔离演练权", action="store_true",
                        help="原协作入口只向本次新建的私有裸测试库领取本机演练权")
    a = parser.parse_args()
    source, candidate, work = (p.resolve() for p in (a.基准库, a.规则候选, a.仓外输出))
    if any(work.is_relative_to(repo) for repo in (source, candidate)):
        raise RuntimeError("输出须在输入仓之外")
    os.umask(0o077)
    work.mkdir()
    result = prepare(work / "待审检出", source, candidate, work, a.领取隔离演练权)
    print(json.dumps({key: result[key] for key in ("包SHA256", "入口SHA256", "原R13隔离组件")}, ensure_ascii=False, indent=2))
    return 0 if result["原R13隔离组件"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
