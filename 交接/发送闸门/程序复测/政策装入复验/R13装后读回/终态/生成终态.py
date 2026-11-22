"""Derive terminal review inputs from an actual stage transaction and external readback."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

R13 = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
V1 = "方案/会话交接/20261110-模型切换规则补充"
V2 = "方案/会话交接/20261121-模型政策v2"
INSTALL = V2 + "/安装与读回.json"
REREAD = V2 + "/装入实物非作者读回.json"
REVIEW = V2 + "/非作者审查.json"
GATE = "方案/课堂执行/R5当前升级准入.json"
REGISTRY = "方案/课堂执行/已审课堂活动登记R5.json"
RUNTIME = "方案/课堂执行/正式课堂运行证据R5.json"
CONT = "方案/课堂执行/核验R12当前接续.py"
VERSION = "当前版本.json"
BRIEF = "开课简报基准.json"
BASE_MANIFEST = "831-base-manifest.json"
REMOVALS = "手机删除记录.json"
STAGE_INPUT = ".r13-policy-stage-input"
FINAL_INPUT = ".r13-policy-final-input"
DEST = V2 + "/实际装入验收"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def verify_checks(data):
    checks = data["checks"]
    required = {"手机仓库核验", "课堂准入当前", "第1天日结回执", "全部材料准入回放", "只读定位"}
    require(required <= checks.keys() and all(field["passed"] is True for field in checks.values()),
            "缺实际阶段全量核验")
    replay = checks["全部材料准入回放"]
    require(replay["requests"] == 3546 and replay["differences"] == {}
            and all(replay[field] == [] for field in ("lostAllowed", "exceptions", "removedRequests")),
            "实际阶段的3546条回放存在差异")
    return checks


def output(root, rel, raw):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("xb") as stream:
        stream.write(raw)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkout", required=True, type=Path)
    ap.add_argument("--stage-out", required=True, type=Path)
    ap.add_argument("--stage-review", required=True, type=Path)
    ap.add_argument("--independent-readback", required=True, type=Path)
    ap.add_argument("--terminal-runner", required=True, type=Path)
    ap.add_argument("--input-directory", default=FINAL_INPUT)
    args = ap.parse_args()
    os.umask(0o077)
    final_input = args.input_directory
    require(Path(final_input).name == final_input and final_input.startswith(FINAL_INPUT),
            "终态输入目录必须是专用仓库相对目录")
    root, out, stage_review_path, independent = [p.resolve() for p in
                (args.checkout, args.stage_out, args.stage_review, args.independent_readback)]
    require(not (root / final_input).exists(), "终态输入目录须为新目录")
    for p in (out / "transaction.json", out / "policy-v2-installation.json", stage_review_path, independent):
        require(p.is_file(), "缺实际阶段事务、装入凭据或非作者文件：" + p.name)
    stage_path = root / STAGE_INPUT / "stage-bundle.json"
    stage = load(stage_path)
    tx_path = out / "transaction.json"
    install_path = out / "policy-v2-installation.json"
    tx, installation, stage_review, readback = [load(p) for p in
                    (tx_path, install_path, stage_review_path, independent)]
    source_patch = root / stage["patches"][0]["file"]
    patch_hash = digest(source_patch.read_bytes())
    require(stage["policyV2Transition"]["phase"] == "stage" and len(stage["patches"]) == 1
            and stage["patches"][0]["sha256"] == patch_hash, "原实际阶段政策补丁不匹配")
    accepted = stage_review.get("reviewedPatchSHA256s", [])
    require(stage_review.get("passed") is True and stage_review.get("nonAuthor") is True
            and stage_review.get("errors") == [] and stage_review.get("reviewer")
            and stage_review["bundleSHA256"] == digest(stage_path.read_bytes())
            and stage_review["runnerSHA256"] == digest((root / R13).read_bytes())
            and (stage_review.get("patchSHA256") == patch_hash or patch_hash in accepted),
            "缺原实际阶段精确非作者审单及补丁绑定")
    stage_tr = tx["policyV2Stage"]
    require(tx["bundleSHA256"] == stage_review["bundleSHA256"] and tx["runnerSHA256"] == stage_review["runnerSHA256"]
            and tx["passed"] is True and tx["sourceCommit"] == stage["baseCommit"] and
            tx["publishedFiles"] == sorted(stage["publishPaths"]), "实际事务或申报文件失配")
    require(readback.get("reviewer") and readback["reviewer"] != stage["actor"]
            and readback.get("installationObserved") is True and "fullAdopted" not in readback,
            "缺实际非作者到位读回，或提前声明完整采用")

    terminal_runner = args.terminal_runner.resolve()
    require(terminal_runner.is_file(), "缺实际终态候选runner")
    spec = importlib.util.spec_from_file_location("r13_actual_final_precheck", terminal_runner)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    # Verify with the real guard in a disposable clone and temporary immutable inputs.
    env = {name: value for name, value in os.environ.items() if not name.startswith(("PYTHON", "GIT_"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
    runner.auth_and_sentinels(root, stage)
    require(out.is_relative_to(root.parent), "首阶段结果须来自同一私有演练")
    with tempfile.TemporaryDirectory(prefix="final-input-precheck-", dir=root.parent) as tmp:
        clone = Path(tmp) / "clone"
        subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", "--", str(root), str(clone)],
                       env=env, check=True)
        require(not (clone / ".git/831-teaching-session").exists(), "预检克隆不得带维护权限")
        for rel, state in stage_tr["paths"].items():
            require(runner.file_state(root, rel) == state, "原待采用树已变化：" + rel)
            if state:
                target = clone / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((root / rel).read_bytes())
                target.chmod(state["mode"])
        def probe_input(name, source):
            rel = final_input + "/" + name
            p = output(clone, rel, source.read_bytes())
            return {"file": rel, "sha256": digest(p.read_bytes())}
        tr = {
            "phase": "finalize", "beforeSHA256": stage_tr["beforeSHA256"], "afterSHA256": stage_tr["afterSHA256"],
            "stageTransaction": probe_input("stage-transaction.json", tx_path),
            "installation": probe_input("installation.json", install_path),
            "readback": probe_input("independent-readback.json", independent),
            "priorStageRunner": probe_input("prior-stage-runner.py", root / R13),
            "priorStageReview": probe_input("prior-stage-review.json", stage_review_path),
            "briefBefore": probe_input("brief-before.json", root / BRIEF),
            "versionBeforeSHA256": digest((root / VERSION).read_bytes()),
        }
        runner.verify_policy_readback(clone, stage | {"policyV2Transition": tr}, {"reviewer": readback["reviewer"]})

    worker = out / "worker-logs"
    worker_tx = load(worker / "transaction.json")
    require(worker_tx["passed"] is True and worker_tx["isolatedWorker"] is True
            and worker_tx["credentialCopied"] is False and worker_tx["formalRootPublished"] is False
            and worker_tx["bundleSHA256"] == tx["bundleSHA256"]
            and worker_tx["runnerSHA256"] == tx["runnerSHA256"]
            and all(worker_tx["after"].get(rel) == state for rel, state in stage_tr["paths"].items()),
            "实际隔离worker与待采用回写后的字节不匹配")
    rb_path = worker / "05-real-readback.json"
    mig_path = worker / "07-references.json"
    preservation = worker / "08-preservation.json"
    rb, mig, preserved = [load(p) for p in (rb_path, mig_path, preservation)]
    checks = verify_checks(rb)
    require(mig.get("passed") is True and preserved.get("passed") is True and
            preserved.get("checks") and all(passed is True for passed in preserved["checks"].values()),
            "缺待采用事务真实迁移和保真通过记录")
    gate = load(root / GATE)
    ver = load(root / VERSION)
    evidence = load(root / gate["currentMaintenanceEvidenceRef"]["file"])
    week = evidence["evidence"]["week1Materials"]
    week_data = load(root / week["file"])
    require(digest((root / week["file"]).read_bytes()) == week["sha256"]
            and week_data["registrySHA256"] == digest((root / REGISTRY).read_bytes())
            and not any(name == REGISTRY or name.startswith(("资料/", "教学内容记录/", "学习记录/"))
                        for name in tx["publishedFiles"]), "本次实际修改不支持复用旧首周材料证据")

    created = {
        INSTALL: install_path.read_bytes(), REREAD: independent.read_bytes(),
        DEST + "/本次已审政策补丁.json": source_patch.read_bytes(),
        DEST + "/阶段精确非作者审单.json": stage_review_path.read_bytes(),
        DEST + "/阶段实际装入事务.json": tx_path.read_bytes(),
        DEST + "/阶段实际装后核验.json": rb_path.read_bytes(),
        DEST + "/实际引用迁移.json": mig_path.read_bytes(),
        DEST + "/实际保真核验.json": preservation.read_bytes(),
    }
    def ref(rel):
        return {"file": rel, "sha256": digest(created[rel])}

    base = stage["baseCommit"]
    patch_rel = DEST + "/本次已审政策补丁.json"
    adopted_rel = DEST + "/采用补丁清单.json"
    review_rel = DEST + "/非作者审查汇总.json"
    stage_readback_rel = DEST + "/阶段实际装后核验.json"
    stage_name = "模型政策v2：实际待采用事务及独立装后读回"
    created[adopted_rel] = encoded({"base": base, "patches": [
        {"repositoryFile": patch_rel, "sha256": patch_hash, "adopted": True}
    ]})
    created[review_rel] = encoded({
        "schemaVersion": "831-r12-independent-review-summary-v1",
        "passed": stage_review["passed"], "nonAuthor": stage_review["nonAuthor"], "errors": stage_review["errors"],
        "patchReviews": [{"patchSHA256": patch_hash, "passed": stage_review["passed"],
                          "nonAuthor": stage_review["nonAuthor"], "reviewRef": ref(DEST + "/阶段精确非作者审单.json")}],
    })
    continuity_rel = DEST + "/当前接续证据.json"
    created[continuity_rel] = encoded({
        "schemaVersion": "831-r12-maintenance-continuity-v1", "maintenanceRound": "R12",
        "executionVersion": ver["executionVersion"], "passed": all(item["passed"] for item in checks.values()),
        "baseCommit": base, "stageName": stage_name,
        "scope": "实际待采用写入及独立读回。终态由现行一键入口再次核验，本证据不预签终态执行。",
        "evidence": {
            "adoptedPatches": ref(adopted_rel), "independentReviewSummary": ref(review_rel),
            "migration": ref(DEST + "/实际引用迁移.json"), "preservation": ref(DEST + "/实际保真核验.json"),
            "fullReadback": ref(stage_readback_rel), "week1Materials": week,
        },
    })
    old_record_rel = gate["installationManifest"]
    record = load(root / old_record_rel)
    record_rel = DEST + "/R12本次装入记录.json"
    require(record["format"] == "831-R12-install-record-v1", "原装入记录结构不匹配")
    version_ops = [
        {"file": VERSION, "op": "set", "pointer": "/maintenanceRound/actualCheck", "value": stage_readback_rel},
        {"file": VERSION, "op": "set", "pointer": "/maintenanceRound/installation", "value": record_rel},
        {"file": VERSION, "op": "set", "pointer": "/current/installation", "value": record_rel},
    ]
    helper = runner.load_module(root, stage["tools"]["r12"]["file"], "terminal_planned_version")
    version_before = (root / VERSION).read_bytes()
    version_doc, version_fmt = helper.fmt_of(version_before)
    for item in version_ops:
        helper.set_pointer(version_doc, item["pointer"], item["value"], create=False)
    version_after = helper.dump(version_doc, version_fmt)
    tr["versionAfterSHA256"] = digest(version_after)
    brief_doc, brief_fmt = helper.fmt_of((root / BRIEF).read_bytes())
    require(helper.rebind_json(brief_doc, {tr["versionBeforeSHA256"]: tr["versionAfterSHA256"]},
                               {VERSION: tr["versionAfterSHA256"]}) == 1,
            "终态简报实际重绑必须只有一个已声明派生字段")
    brief_after = helper.dump(brief_doc, brief_fmt)

    actual_stage_files = {}
    for rel in tx["publishedFiles"]:
        if rel in {GATE, BASE_MANIFEST, REMOVALS, old_record_rel, VERSION}:
            continue
        actual = (root / rel).read_bytes()
        require(digest(actual) == stage_tr["paths"][rel]["sha256"], "实际阶段后像变化：" + rel)
        before_proc = subprocess.run(["git", "show", f"{base}:{rel}"], cwd=root, env=env, capture_output=True)
        actual_stage_files[rel] = {
            "before": {"sha256": digest(before_proc.stdout), "bytes": len(before_proc.stdout)}
                      if before_proc.returncode == 0 else None,
            "after": {"sha256": digest(actual), "bytes": len(actual)},
        }

    # The first-stage transaction remains the source for unchanged actual files.
    # These two exact terminal outputs are independently checked on the completed tree.
    actual_stage_files[VERSION] = {
        "before": {"sha256": digest(version_before), "bytes": len(version_before)},
        "after": {"sha256": digest(version_after), "bytes": len(version_after)},
    }
    actual_stage_files[BRIEF]["after"] = {"sha256": digest(brief_after), "bytes": len(brief_after)}
    add_record = {"stage": stage_name, "baseCommit": base, "note": "追加绑定真实待采用事务产物；保留旧装入记录",
                  "patches": [patch_rel], "files": actual_stage_files,
                  "stageTransactionSHA256": tr["stageTransaction"]["sha256"]}
    require(stage_name not in [entry["stage"] for entry in record["stages"]], "旧阶段或重复同名阶段")
    prior_record = {"file": old_record_rel, "sha256": digest((root / old_record_rel).read_bytes())}
    created[record_rel] = encoded(record | {
        "priorInstallationRecordRef": prior_record, "stages": record["stages"] + [add_record],
    })
    protected_files = set(created)
    ops = [{"file": rel, "op": "write", "content": raw.decode("utf-8")} for rel, raw in sorted(created.items())]
    ops.extend(version_ops)
    cont_spec = importlib.util.spec_from_file_location("v1_protected_seal_reader", root / CONT)
    cont = importlib.util.module_from_spec(cont_spec)
    cont_spec.loader.exec_module(cont)
    rd = cont.Reader(root)
    legacy = rd.module(V2 + "/核验模型策略接续.py", "frozen_v2_policy_verifier")
    versions = legacy.nodes(rd.load(legacy.CHAIN))
    require(versions[0]["directory"] == V1, "原v1版本链前像不匹配")
    v1_files, _ = legacy.version_files(rd, versions[0], False)
    v1_protected = {V1 + "/" + legacy.EVIDENCE[0], *legacy.verify_evidence(rd, versions[0], v1_files, "full"),
                    *(path for path in v1_files if path.startswith(V1 + "/"))}
    require(not rd.unchanged(), "v1原件封签期间发生变化")
    requested = {
        "historyKey": "R12HistoricalBefore20261121ModelPolicyV2Final",
        "historyFields": ["installationManifest", "currentMaintenanceEvidenceRef", "currentFinalActualCheck"],
        "gateFields": {"installationManifest": record_rel,
                       "currentMaintenanceEvidenceRef": ref(continuity_rel),
                       "currentFinalActualCheck": stage_readback_rel},
        "addApproved": sorted(protected_files | v1_protected), "addBase": sorted(protected_files | v1_protected),
    }
    final_paths = sorted(protected_files | {record_rel, VERSION, BRIEF, BASE_MANIFEST, GATE, REMOVALS})
    require(not any((root / rel).exists() for rel in protected_files), "已有新终态证据文件，拒绝覆盖")
    bundle = stage | {
        "policyV2Transition": tr,
        "tools": stage["tools"] | {"continuity": {"file": CONT, "sha256": digest((root / CONT).read_bytes())}},
        "publishPaths": final_paths,
        "preconditions": {rel: digest((root / rel).read_bytes()) if (root / rel).is_file() else None
                          for rel in final_paths},
    }

    # No terminal materials are created before the real receipt and stage inputs validate.
    sources = (("stageTransaction", tx_path), ("installation", install_path), ("readback", independent),
               ("priorStageRunner", root / R13), ("priorStageReview", stage_review_path), ("briefBefore", root / BRIEF))
    for key, src in sources:
        output(root, tr[key]["file"], src.read_bytes())
    for key, name, value in (("patches", "terminal-exact-patch.json", {"ops": ops}),
                             ("admitSpec", "terminal-admit.json", requested)):
        rel = final_input + "/" + name
        raw = encoded(value)
        output(root, rel, raw)
        item = {"file": rel, "sha256": digest(raw)}
        bundle[key] = [item] if key == "patches" else item
    raw = encoded(bundle)
    path = final_input + "/terminal-bundle.json"
    output(root, path, raw)
    print(json.dumps({"包": path, "包SHA256": digest(raw), "原接续新像": bundle["tools"]["continuity"]["sha256"],
                      "拟用终态执行器SHA256": digest(terminal_runner.read_bytes()),
                      "已绑定的实际首阶段执行器SHA256": tr["priorStageRunner"]["sha256"],
                      "实际简报旧像SHA256": tr["briefBefore"]["sha256"],
                      "当前版本拟装后像SHA256": tr["versionAfterSHA256"],
                      "原实际阶段核验范围": "已读回待采用实物", "终态已执行": False, "精确终态审查已签发": False,
                      "原v1七件精确封签": {path: rd.sha(path) for path in sorted(v1_protected)},
                      "旧安装回执未改": True, "实际课堂未写": True}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
