import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
def put(root, name, value):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False) + "\n").encode())
    return p


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(root, *argv):
    p = subprocess.run(argv, cwd=root, capture_output=True)
    assert p.returncode == 0, p.stderr.decode()
    return p.stdout.decode().strip()


def reject(label, fn, contains):
    try:
        fn()
    except (ValueError, OSError, KeyError) as e:
        assert contains in str(e), (label, e)
        return label
    raise AssertionError(label + " passed unexpectedly")


parser = argparse.ArgumentParser()
parser.add_argument("--baseline", type=Path, required=True)
parser.add_argument("--candidate", type=Path, required=True)
args = parser.parse_args()
assert bool(args.baseline) == bool(args.candidate)
actual_images = None

with tempfile.TemporaryDirectory(prefix="r13-component-") as tmp:
    work = Path(tmp)
    code = work / "tool"
    original = Path("方案/系统维护/20261114-第13轮提分/工具/一键改稿.py")
    runner = code / original
    runner.parent.mkdir(parents=True)
    runner.write_bytes((args.baseline / original).read_bytes())
    command(code, "git","apply",str(HERE/"R13模型政策两阶段.patch"))
    spec = importlib.util.spec_from_file_location("r13_vNext", runner)
    r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r)
    root, staged, last = [work / area for area in ("checkout", "staged", "last")]
    root.mkdir()
    command(root, "git", "init", "-q")
    command(root, "git", "config", "user.name", "Fixture")
    command(root, "git", "config", "user.email", "fixture@example.invalid")
    person = "ISOLATED-FIXTURE-REVIEWER"
    put(root, r.POLICY_GATE, {"approvedSourceHashes": {}})
    continuity = r.FIXED_TOOLS["continuity"]
    put(root, r.RUNTIME, b"ISOLATED-TEST-FIXTURE\n")
    put(root, r.FIXED_TOOLS["phone"], b"ISOLATED-TEST-FIXTURE\n")
    old_path = put(root, continuity, b"old-fixture-tool\n")
    before_sha = sha(old_path)
    command(root, "git", "add", "--all")
    command(root, "git", "commit", "-qm", "isolated metadata fixture")
    base = command(root, "git", "rev-parse", "HEAD")
    shutil.copytree(root, staged, ignore=shutil.ignore_patterns(".git"))
    new_bytes = b"candidate-fixture-tool\n"
    new_path = put(staged, continuity, new_bytes)
    policy_path = put(staged, r.POLICY_VERIFY, b"policy-fixture\n")
    policy_rel = policy_path.relative_to(staged).as_posix()
    put(staged, r.POLICY_REVIEW, {"scope": "fixture"})
    put(staged, r.POLICY_MANIFEST, {"version": 2, "scope": "model-routing-only",
                                  "policyId": "TEST-FIXTURE", "files": {policy_rel: sha(policy_path)}})
    delta = [continuity, r.POLICY_VERIFY, r.POLICY_REVIEW, r.POLICY_MANIFEST]
    transition = {"phase": "stage", "beforeSHA256": before_sha, "afterSHA256": sha(new_path)}
    bundle = {"policyV2Transition": transition, "publishPaths": delta, "actor": "GPT", "baseCommit": base,
              "tools": {"continuity": {"sha256": before_sha}}}
    assert r.policy_transition(bundle, {}) == []
    r.require_no_policy_receipts(root)
    bad = []
    image = r.ContinuityImage(bundle)
    image.check(root, {continuity: before_sha})
    put(staged, continuity, b"unexpected-fixture-tool\n")
    bad.append(reject("错误工具像", lambda: image.check(staged, {continuity: before_sha}), "前后像不符"))
    put(staged, continuity, new_bytes)
    image.check(staged, {continuity: before_sha}, final=True)
    bad.append(reject("工具回退", lambda: image.check(root, {continuity: before_sha}), "前后像不符"))
    bad.append(reject("两阶段输入工具哈希错绑", lambda: r.policy_transition(bundle | {
        "tools": {"continuity": {"sha256": transition["afterSHA256"]}}}, {}), "阶段不一致"))

    before = {path: r.file_state(root, path) for path in delta}
    after = {path: r.file_state(staged, path) for path in delta}
    def broken(delta):
        raise ValueError("FIXTURE callback failure")
    products = r.Products(work / "rollback", root)
    bad.append(reject("阶段事务失败并回滚", lambda: r.publish(root, staged, before, after, delta,
                      products, broken), "FIXTURE callback failure"))
    assert before == {path: r.file_state(root, path) for path in delta}
    assert json.loads((products.root / "rollback.json").read_bytes())["passed"] is True

    products = r.Products(work / "stage-out", root)
    def finish_stage(paths):
        state = r.record_policy_stage(root, transition, paths, products)
        return products.write("transaction.json", {
            "passed": True, "committed": False, "pushed": False, "formalFactsWritten": False,
            "sandboxChecksPassed": True, "sourceCommit": base, "publishedFiles": paths,
            "runnerSHA256": sha(runner),
            "policyV2Stage": state,
        })
    stage_tx = r.publish(root, staged, before, after, delta, products, finish_stage)
    assert after == {path: r.file_state(root, path) for path in delta}
    assert json.loads(stage_tx.read_bytes())["policyV2Stage"]["adopted"] is False
    bad.append(reject("已完成的第一阶段原像不可二次覆盖",
                      lambda: r.publish(root, staged, before, after, delta,
                                        r.Products(work / "duplicate-stage", root)), "未知并发变化"))
    tx_file = put(root, "local-input/transaction.json", stage_tx.read_bytes())
    install = put(root, "local-input/installation.json", (products.root / "policy-v2-installation.json").read_bytes())
    install_doc = json.loads(install.read_bytes())
    proof = put(root, "local-input/receipt.json", {
        "scope": install_doc["scope"], "policyId": install_doc["policyId"], "passed": True, "fullAdopted": True,
        "studentFactsWritten": False, "recoveryPerformed": False, "errors": [],
        "reviewer": person, "stageId": install_doc["stageId"], "stageTransactionSHA256": sha(tx_file),
        "bindings": {"政策冻结清单.json": install_doc["manifestSHA256"],
                     "非作者审查.json": install_doc["reviewSHA256"], "安装与读回.json": sha(install)}
    })
    def ref(path):
        return {"file": path.relative_to(root).as_posix(), "sha256": sha(path)}
    terminal = {
        "policyV2Transition": transition | {
            "phase": "finalize", "stageTransaction": ref(tx_file), "installation": ref(install),
            "readback": ref(proof),
        },
        "publishPaths": [r.POLICY_INSTALL, r.POLICY_READBACK], "actor": "GPT", "baseCommit": base,
        "tools": {"continuity": {"sha256": transition["afterSHA256"]}},
    }
    review = {"reviewer": person}
    assert len(r.policy_transition(terminal, review)) == 3
    # This fixture exercises the original exact review entry before the real
    # executor obtains authority. It cannot be used as a production review.
    fixtures = {name: put(root, f"local-input/{name}.json", {}) for name in
                ("acceptance", "admitSpec", "baseline", "numericReview", "slashReview")}
    tools = {}
    for name, tool_path in r.FIXED_TOOLS.items():
        p = root / tool_path
        if not p.is_file():
            put(root, tool_path, b"ISOLATED-TOOL-FIXTURE\n")
        tools[name] = ref(p)
    exact = terminal | {
        "schema": r.SCHEMA,
        "tools": tools | {"acceptance": ref(fixtures["acceptance"])},
        "patches": [], "preconditions": dict.fromkeys(terminal["publishPaths"]),
        **{name: ref(p) for name, p in fixtures.items() if name != "acceptance"},
    }
    exact_path = put(root, "local-input/terminal-bundle.json", exact)
    review_path = put(root, "local-input/exact-review-fixture.json", review | {
        "passed": True, "nonAuthor": True, "errors": [],
        "bundleSHA256": sha(exact_path), "runnerSHA256": sha(runner),
    })
    bundle_rel = exact_path.relative_to(root).as_posix()
    review_rel = review_path.relative_to(root).as_posix()
    r.read_bundle(root, bundle_rel, review_rel)
    original_bundle = exact_path.read_bytes()
    put(root, bundle_rel, original_bundle + b"\n")
    bad.append(reject("既有审单拒绝终态安装包一字节变化",
                      lambda: r.read_bundle(root, bundle_rel, review_rel), "缺精确bundle"))
    put(root, bundle_rel, original_bundle)

    def check():
        return r.verify_policy_readback(root, terminal, review)
    check()
    bad.append(reject("读回由施工者自认",
                      lambda: r.policy_transition(terminal, {"reviewer": "GPT"}), "非作者"))
    raw_proof = proof.read_bytes()
    proof.unlink()
    bad.append(reject("缺独立装后读回", check, "输入字节不符"))
    different = json.loads(raw_proof)
    different["stageId"] = "other-stage"
    put(root, proof.relative_to(root).as_posix(), different)
    terminal["policyV2Transition"]["readback"] = ref(proof)
    bad.append(reject("不同事务的读回", check, "未绑定同一实际事务"))
    put(root, proof.relative_to(root).as_posix(), raw_proof)
    terminal["policyV2Transition"]["readback"] = ref(proof)
    bad.append(reject("读回身份与原非作者审单不符",
                      lambda: r.verify_policy_readback(root, terminal, {"reviewer": "OTHER-FIXTURE"}),
                      "未绑定同一实际事务"))
    put(root, continuity, b"changed-stage-tool\n")
    bad.append(reject("待采用树装后发生变化", check, "实物"))
    put(root, continuity, new_bytes)
    check()

    last.mkdir()
    put(last, r.POLICY_INSTALL, install.read_bytes())
    put(last, r.POLICY_READBACK, proof.read_bytes())
    terminal_paths = terminal["publishPaths"]
    terminal_before = dict.fromkeys(terminal_paths)
    terminal_after = {path: r.file_state(last, path) for path in terminal_paths}
    broken_terminal = r.Products(work / "terminal-rolled-back", root)
    bad.append(reject("终态CAS发布失败并回滚", lambda: r.publish(
        root, last, terminal_before, terminal_after, terminal_paths, broken_terminal, broken), "FIXTURE callback failure"))
    assert terminal_before == {path: r.file_state(root, path) for path in terminal_paths}
    assert json.loads((broken_terminal.root / "rollback.json").read_bytes())["passed"] is True
    check()
    terminal_products = r.Products(work / "terminal-out", root)
    r.publish(root, last, terminal_before, terminal_after, terminal_paths, terminal_products,
              lambda _: r.check_policy_final_files(root, terminal["policyV2Transition"]))
    assert {path: r.file_state(root, path) for path in terminal_paths} == terminal_after
    put(root, continuity, b"changed-after-readback\n")
    bad.append(reject("终态不得覆盖已独立读回实物",
                      lambda: r.check_policy_final_files(root, terminal["policyV2Transition"]), "改变了独立读回"))
    put(root, continuity, new_bytes)
    bad.append(reject("终态重复时不复用已有读回", check, "无旧回执"))
    assert sha(root / r.RUNTIME) == hashlib.sha256(b"ISOLATED-TEST-FIXTURE\n").hexdigest()

    if args.baseline:
        path = r.FIXED_TOOLS["continuity"]
        before_real = (args.baseline / path).read_bytes()
        after_real = (args.candidate / path).read_bytes()
        actual = work / "actual-continuity-images"
        actual.mkdir()
        actual_bundle = {"policyV2Transition": {"phase": "stage",
                          "beforeSHA256": hashlib.sha256(before_real).hexdigest(),
                          "afterSHA256": hashlib.sha256(after_real).hexdigest()}}
        assert actual_bundle["policyV2Transition"]["beforeSHA256"] != actual_bundle["policyV2Transition"]["afterSHA256"]
        reality = r.ContinuityImage(actual_bundle)
        put(actual, path, before_real)
        reality.check(actual, {path: actual_bundle["policyV2Transition"]["beforeSHA256"]})
        put(actual, path, after_real)
        reality.check(actual, {path: actual_bundle["policyV2Transition"]["beforeSHA256"]}, final=True)
        actual_images = actual_bundle["policyV2Transition"]

print(json.dumps({
    "组件隔离实测": True, "生产装入": False, "生产独审签发或读回": False,
    "待采用事务实写与读回": True, "原精确非作者审核契约": True, "同事务终态实物发布与读回": True,
    "原不可变与CAS回滚": True, "真实旧新接续工具像": actual_images, "拒绝": bad,
    "说明": "隔离回执只测试原审单接口的事务和字节绑定。终态全量核验与真实审查仍由实际授权安装流程执行。",
}, ensure_ascii=False, indent=2))
