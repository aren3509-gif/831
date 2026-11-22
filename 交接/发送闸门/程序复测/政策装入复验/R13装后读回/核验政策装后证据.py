"""Add v2 installed-state evidence without changing frozen v1 or v2 files."""
import hashlib
import json

V2 = "方案/会话交接/20261121-模型政策v2"
INSTALL = V2 + "/安装与读回.json"
OBSERVATION = V2 + "/装入实物非作者读回.json"
TRANSACTION = V2 + "/实际装入验收/阶段实际装入事务.json"
FULL_WITNESS = V2 + "/装后独立读回.json"
SUPPLEMENT = "方案/会话交接/20261121-模型政策v2-装后证据补充/核验政策装后证据.py"
MANIFEST = V2 + "/政策冻结清单.json"
REVIEW = V2 + "/非作者审查.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(doc):
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def validate_installed_state(rd, legacy, files):
    install, observed, transaction = [rd.load(path) for path in (INSTALL, OBSERVATION, TRANSACTION)]
    stage = transaction.get("policyV2Stage")
    require(transaction.get("passed") is True and transaction.get("formalFactsWritten") is False
            and transaction.get("sandboxChecksPassed") is True and isinstance(stage, dict)
            and stage.get("schema") == "831-r13-policy-v2-stage-v1" and stage.get("adopted") is False
            and stage.get("installationSHA256") == rd.sha(INSTALL), "缺实际先行装入事务")
    require(install.get("policyId") == legacy.POLICY_ID and install.get("scope") == "model-routing-only"
            and install.get("passed") is True and install.get("actualHashes") == files
            and install.get("stageId") == stage.get("stageId") and install.get("stageId")
            and install.get("manifestSHA256") == rd.sha(MANIFEST) and install.get("reviewSHA256") == rd.sha(REVIEW)
            and install.get("studentFactsWritten") is False and install.get("recoveryPerformed") is False,
            "实际安装回执未匹配本政策的冻结实物")
    bindings = {"政策冻结清单.json": rd.sha(MANIFEST), "非作者审查.json": rd.sha(REVIEW),
                "安装与读回.json": rd.sha(INSTALL)}
    require(observed.get("stageId") == stage["stageId"] and observed.get("stageTransactionSHA256") == rd.sha(TRANSACTION)
            and observed.get("policyId") == legacy.POLICY_ID and observed.get("scope") == "model-routing-only"
            and observed.get("nonAuthor") is True and observed.get("passed") is True
            and observed.get("installationObserved") is True and observed.get("errors") == []
            and observed.get("studentFactsWritten") is False and observed.get("recoveryPerformed") is False
            and isinstance(observed.get("reviewer"), str) and observed["reviewer"].strip()
            and "fullAdopted" not in observed and observed.get("bindings") == bindings,
            "独立到位读回未核同一装入实物，或提前声明完整采用")


def verify_policy(rd, legacy):
    # Reuses the original schema, Git chain, v1 complete evidence, v2 snapshots
    # and original exact non-author policy review.
    result = legacy.verify_policy(rd, phase="before-readback")
    versions = legacy.nodes(rd.load(legacy.CHAIN))
    require(len(versions) == 2 and versions[-1]["directory"] == V2,
            "装后证据补充仅适用现有v2")
    protected = {legacy.CHAIN, legacy.R12, SUPPLEMENT, INSTALL, OBSERVATION, TRANSACTION}
    for index, entry in enumerate(versions, 1):
        files, paths = legacy.version_files(rd, entry, index == len(versions))
        protected.update(paths)
        protected.add(entry["directory"] + "/" + legacy.EVIDENCE[0])
        protected.update(legacy.verify_evidence(rd, entry, files, "full" if index == 1 else "before-readback"))
    validate_installed_state(rd, legacy, files)
    approved = rd.load(legacy.GATE)["approvedSourceHashes"]
    observed = {path: rd.sha(path) for path in sorted(protected)}
    require(all(approved.get(path) == digest for path, digest in observed.items()),
            "政策实物及到位读回未受本次装入封签")
    result.update(phase="full", approvedSourceCount=len(observed),
                  adoptionBinding=fingerprint(observed), adoptionWitnessSeparate=True)
    return result


def verify_full_witness(rd, legacy, full_report, full_output_sha256):
    # This check consumes the actual full-verifier output, after the transition.
    observed = verify_policy(rd, legacy)
    receipt = rd.load(FULL_WITNESS)
    require(rd.load(legacy.GATE)["approvedSourceHashes"].get(FULL_WITNESS) == rd.sha(FULL_WITNESS),
            "完整非作者见证未进入独立装后封签")
    proof = full_report.get("policyAdoptionBinding")
    require(full_report.get("passed") is True and full_report.get("adopted") is True
            and full_report.get("readOnly") is True and full_report.get("studentFactsWritten") is False
            and full_report.get("recoveryPerformed") is False and proof == observed["adoptionBinding"],
            "完整见证缺实际默认full通过输出，或实际政策已变化")
    require(receipt.get("passed") is True and receipt.get("fullAdopted") is True
            and receipt.get("nonAuthor") is True and receipt.get("errors") == []
            and isinstance(receipt.get("reviewer"), str) and receipt["reviewer"].strip()
            and receipt.get("studentFactsWritten") is False and receipt.get("recoveryPerformed") is False
            and receipt.get("policyId") == legacy.POLICY_ID and receipt.get("scope") == "model-routing-only"
            and receipt.get("adoptionBinding") == proof and receipt.get("fullOutputSHA256") == full_output_sha256
            and receipt.get("bindings") == {"政策冻结清单.json": rd.sha(MANIFEST), "非作者审查.json": rd.sha(REVIEW),
                                           "安装与读回.json": rd.sha(INSTALL),
                                           "装入实物非作者读回.json": rd.sha(OBSERVATION)},
            "独立完整见证未绑定默认full的实际输出和本次安装实物")
    return {"passed": True, "fullAdopted": True, "adoptionBinding": proof}
