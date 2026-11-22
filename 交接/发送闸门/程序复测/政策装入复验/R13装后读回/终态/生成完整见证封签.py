"""Prepare protection inputs for independently observed full output after terminal CAS."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess

R13 = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
V2 = "方案/会话交接/20261121-模型政策v2"
LEGACY = V2 + "/核验模型策略接续.py"
CONT = "方案/课堂执行/核验R12当前接续.py"
SUPPLEMENT = "方案/会话交接/20261121-模型政策v2-装后证据补充/核验政策装后证据.py"
RECEIPT = V2 + "/装后独立读回.json"
FULL_OUT = V2 + "/实际装入验收/独立默认full输出.json"
INPUT = ".r13-policy-witness-input"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(doc):
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def loadmod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    ap = argparse.ArgumentParser()
    for name in ("checkout", "terminal-out", "terminal-bundle", "independent-witness", "independent-full-output"):
        ap.add_argument("--" + name, type=Path, required=True)
    args = ap.parse_args()
    os.umask(0o077)
    root = args.checkout.resolve()
    out = args.terminal_out.resolve()
    require(out.is_relative_to(root.parent) and not (root / INPUT).exists(), "终态输出须来自本验收，输入目录须新建")
    require(not any((root / rel).exists() for rel in (RECEIPT, FULL_OUT)), "本次完整见证实物已存在")
    terminal_raw = args.terminal_bundle.read_bytes()
    terminal = json.loads(terminal_raw)
    tx = json.loads((out / "transaction.json").read_bytes())
    published_full = (out / "09-policy-full-after-publish.stdout.txt").read_bytes()
    require(tx.get("passed") is True and tx.get("policyV2Finalized") is True and
            tx.get("committed") is False and tx.get("pushed") is False and
            tx.get("bundleSHA256") == sha(terminal_raw) and tx.get("runnerSHA256") == sha((root/R13).read_bytes()) and
            tx.get("postPublishPolicyFull", {}).get("sha256") == sha(published_full),
            "缺本次实际终态CAS与默认full记录")
    full = json.loads(published_full)
    require(full.get("adopted") is True and full.get("passed") is True and
            tx["postPublishPolicyFull"].get("adoptionBinding") == full.get("policyAdoptionBinding"),
            "归档的终态默认full未实际通过")
    observed, witness = args.independent_full_output.read_bytes(), args.independent_witness.read_bytes()
    observed_doc, witness_doc = json.loads(observed), json.loads(witness)
    require(observed_doc.get("policyAdoptionBinding") == full["policyAdoptionBinding"] and
            witness_doc.get("reviewer") != terminal["actor"], "独立见证不是终态实际政策的独立核回")

    cont = loadmod(root/CONT, "current_policy_witness_reader")
    rd = cont.Reader(root)
    legacy = rd.module(LEGACY, "frozen_v2_default_policy")
    supple = rd.module(SUPPLEMENT, "current_case_witness_checker")

    class PlannedSeal:
        def load(self, path):
            if path == RECEIPT:
                return witness_doc
            obj = rd.load(path)
            if path == legacy.GATE:
                return obj | {"approvedSourceHashes": obj["approvedSourceHashes"] | {RECEIPT: sha(witness)}}
            return obj
        def sha(self, path):
            return sha(witness) if path == RECEIPT else rd.sha(path)
        root = rd.root

    checked = supple.verify_full_witness(PlannedSeal(), legacy, observed_doc, sha(observed))
    require(checked["adoptionBinding"] == full["policyAdoptionBinding"] and not rd.unchanged(),
            "计划封签期间实际终态源变化")

    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    require(terminal["baseCommit"] == head, "本次实际终态前像已变化")
    r = loadmod(root/R13, "trusted_current_r13")
    r.auth_and_sentinels(root, terminal)
    files = {RECEIPT: witness, FULL_OUT: observed}
    patch = encoded({"ops": [{"file": rel, "op": "write", "content": raw.decode("utf-8")}
                              for rel, raw in sorted(files.items())]})
    spec = encoded({"historyKey": "R12HistoricalBefore20261121PolicyV2IndependentFullWitness",
                    "historyFields": ["approvedSourceHashes"], "gateFields": {},
                    "addApproved": sorted(files), "addBase": sorted(files)})
    paths = sorted({*files, r.POLICY_GATE, "831-base-manifest.json", r.REMOVALS})
    bundle = {key: terminal[key] for key in ("schema", "actor", "baseCommit", "tools", "baseline",
                                              "numericReview", "slashReview")}
    bundle.update(patches=[{"file": INPUT + "/witness-exact-patch.json", "sha256": sha(patch)}],
                  propagate=[], admitSpec={"file": INPUT + "/witness-admit.json", "sha256": sha(spec)},
                  publishPaths=paths, preconditions={rel: sha((root / rel).read_bytes()) if (root / rel).is_file() else None
                                                    for rel in paths})
    bundle_raw = encoded(bundle)
    inputs = root / INPUT
    inputs.mkdir(mode=0o700)
    for name, raw in (("witness-exact-patch.json", patch), ("witness-admit.json", spec), ("witness-bundle.json", bundle_raw)):
        with (inputs/name).open("xb") as stream:
            stream.write(raw)
    print(encoded({"包": INPUT + "/witness-bundle.json", "包SHA256": sha(bundle_raw),
                   "runnerSHA256": tx["runnerSHA256"], "独立完整见证已实际生成": True,
                   "独立完整见证封签已执行": False, "完整见证绑定": checked["adoptionBinding"]}).decode(), end="")


if __name__ == "__main__":
    import sys
    sys.dont_write_bytecode = True
    main()
