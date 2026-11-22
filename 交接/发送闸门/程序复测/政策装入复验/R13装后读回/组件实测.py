"""Readback-protocol component cases. Test assertions never become review receipts."""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent


def mod(name, file):
    spec = importlib.util.spec_from_file_location(name, here / file)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


s = mod("supplement", "核验政策装后证据.py")
parser = argparse.ArgumentParser()
parser.add_argument('--baseline', required=True, type=Path)
args = parser.parse_args()
runner_path = Path('方案/系统维护/20261114-第13轮提分/工具/一键改稿.py')
with tempfile.TemporaryDirectory() as copy_dir:
    copy_root = Path(copy_dir)
    runner = copy_root / runner_path
    runner.parent.mkdir(parents=True)
    shutil.copyfile(args.baseline / runner_path, runner)
    subprocess.run(['git', 'apply', str(here/'R13两步读回累计.patch')], cwd=copy_root, check=True)
    r = mod("runner", runner)



def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def reject(fn, text):
    try:
        fn()
    except ValueError as exc:
        assert text in str(exc), exc
        return str(exc)
    raise AssertionError("unexpected success")


class Reader:
    def __init__(self, docs):
        self.docs = docs
    def load(self, path):
        if path not in self.docs:
            raise ValueError("缺真实文件：" + path)
        return self.docs[path]
    def sha(self, path):
        return digest(self.load(path))


class Legacy:
    CHAIN = "chain"
    R12 = "continuity"
    GATE = "gate"
    EVIDENCE = ("政策冻结清单.json",)
    POLICY_ID = "TEST-FIXTURE-NOT-A-REAL-RECEIPT"

    @staticmethod
    def verify_policy(rd, phase):
        assert phase == "before-readback"
        return {"phase": phase, "versions": 2}

    @staticmethod
    def nodes(doc):
        return doc["versions"]

    @staticmethod
    def version_files(rd, row, active):
        return ({"sample": digest(rd.load("sample"))}, ["sample"])

    @staticmethod
    def verify_evidence(rd, row, files, phase):
        assert phase == ("full" if row["directory"] == "v1" else "before-readback")
        return [s.REVIEW]


legacy = Legacy()
docs = {"chain": {"versions": [{"directory": "v1"}, {"directory": s.V2}]},
        "sample": {"value": "frozen fixture"}, s.SUPPLEMENT: {"value": "supplement fixture"},
        legacy.R12: {"value": "continuity fixture"},
        "v1/政策冻结清单.json": {"value":"frozen v1 fixture"},
        s.MANIFEST: {"value": "frozen v2 fixture"}, s.REVIEW: {"value": "independent review fixture"}}
rd = Reader(docs)
docs[s.INSTALL] = {
    "policyId": legacy.POLICY_ID, "scope": "model-routing-only", "passed": True,
    "actualHashes": {"sample": rd.sha("sample")}, "stageId": "fixture-stage",
    "manifestSHA256": rd.sha(s.MANIFEST), "reviewSHA256": rd.sha(s.REVIEW),
    "studentFactsWritten": False, "recoveryPerformed": False,
}
docs[s.TRANSACTION] = {"passed": True, "formalFactsWritten": False, "sandboxChecksPassed": True,
                      "policyV2Stage": {"schema": "831-r13-policy-v2-stage-v1", "adopted": False,
                                        "stageId": "fixture-stage", "installationSHA256": rd.sha(s.INSTALL)}}
docs[s.OBSERVATION] = {
    "stageId": "fixture-stage", "stageTransactionSHA256": rd.sha(s.TRANSACTION), "policyId": legacy.POLICY_ID,
    "scope": "model-routing-only", "nonAuthor": True, "passed": True, "installationObserved": True, "errors": [],
    "studentFactsWritten": False, "recoveryPerformed": False, "reviewer": "fixture observer",
    "bindings": {"政策冻结清单.json": rd.sha(s.MANIFEST), "非作者审查.json": rd.sha(s.REVIEW), "安装与读回.json": rd.sha(s.INSTALL)},
}
docs[legacy.GATE] = {"approvedSourceHashes": {path: rd.sha(path) for path in docs}}
installed = s.verify_policy(rd, legacy)
assert installed["approvedSourceCount"] and s.FULL_WITNESS not in docs
observed = installed["adoptionBinding"]

bad = {}
bad["未提供完整见证仍能取得默认full的政策前提"] = reject(
    lambda: s.verify_full_witness(rd, legacy, {}, "missing"), "缺真实文件")
docs[s.OBSERVATION]["fullAdopted"] = True
bad["到位阶段提前签完整采用"] = reject(lambda: s.verify_policy(rd, legacy), "提前声明完整采用")
del docs[s.OBSERVATION]["fullAdopted"]

# All documents below are explicit fixtures, including the pretend full stdout.
full = {"passed": True, "adopted": True, "readOnly": True, "studentFactsWritten": False,
        "recoveryPerformed": False, "policyAdoptionBinding": observed}
full_sha = digest(full)
docs[s.FULL_WITNESS] = {
    "passed": True, "fullAdopted": True, "nonAuthor": True, "errors": [], "reviewer": "fixture full observer",
    "studentFactsWritten": False, "recoveryPerformed": False, "policyId": legacy.POLICY_ID,
    "scope": "model-routing-only", "adoptionBinding": observed, "fullOutputSHA256": full_sha,
    "bindings": docs[s.OBSERVATION]["bindings"] | {"装入实物非作者读回.json": rd.sha(s.OBSERVATION)},
}
bad["完整见证缺后续封签"] = reject(lambda: s.verify_full_witness(rd, legacy, full, full_sha), "未进入")
docs[legacy.GATE]["approvedSourceHashes"][s.FULL_WITNESS] = rd.sha(s.FULL_WITNESS)
assert s.verify_policy(rd, legacy)["adoptionBinding"] == observed
assert s.verify_full_witness(rd, legacy, full, full_sha)["fullAdopted"]
bad["默认full未实际采用"] = reject(
    lambda: s.verify_full_witness(rd, legacy, full | {"adopted": False}, full_sha), "默认full通过")
bad["完整输出指纹错误"] = reject(lambda: s.verify_full_witness(rd, legacy, full, "bad"), "实际输出")

with tempfile.TemporaryDirectory(prefix="history-fixture-", dir=here) as temp:
    root = Path(temp)
    gate = root / r.POLICY_GATE
    gate.parent.mkdir(parents=True)
    docs_before = {"approvedSourceHashes": {"nested": {"x": "prior", "y": ["prior"]}}}
    key = "R12HistoricalFixture"
    spec = root / "admit.json"
    spec.write_text(json.dumps({"historyKey": key, "historyFields": ["approvedSourceHashes"]}))
    gate.write_text(json.dumps(docs_before))
    bundle = {"policyV2Transition": {"phase": "stage"}, "admitSpec": {"file": "admit.json"}}
    expect = r.policy_history_expectation(root, bundle)
    r.check_policy_history(root, expect, after=False)
    drift = copy.deepcopy(docs_before)
    drift["approvedSourceHashes"]["nested"]["y"][0] = "wrong"
    gate.write_text(json.dumps(drift))
    bad["在admit之前改动归档目标"] = reject(
        lambda: r.check_policy_history(root, expect, after=False), "实际历史前像")
    new = copy.deepcopy(docs_before)
    new[key] = {"approvedSourceHashes": copy.deepcopy(docs_before["approvedSourceHashes"])}
    new["approvedSourceHashes"]["nested"]["y"][0] = "after"
    gate.write_text(json.dumps(new))
    r.check_policy_history(root, expect, after=True)
    bad["历史前像内层值漂移"] = reject(
        lambda: r.check_policy_history(root, (key, False, {"approvedSourceHashes": new["approvedSourceHashes"]}), after=True),
        "逐字段不符")
    bad["首阶段预填旧历史键"] = reject(lambda: r.policy_history_expectation(root, bundle), "已存在")

assert s.MANIFEST == r.POLICY_MANIFEST and s.OBSERVATION == r.POLICY_READBACK
print(json.dumps({"夹具核验通过": True, "真实独审生成": False, "真实终态采用": False,
                  "不依赖完整见证获得默认full政策前提": True, "拒绝项": bad}, ensure_ascii=False, indent=2))
