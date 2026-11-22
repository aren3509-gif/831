#!/usr/bin/env python3
"""核对待审 R12 在重绑、回修、复制和补丁入口保持既有摘要复核。"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rule_first_stage", HERE / "生成规则首阶段.py")
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)
h = stage.parent
BRIEF = stage.BRIEF_BASE
THIS_PATCH = HERE / "R12保留简报已复核原件.patch"
PRIOR_PATCH = stage.HISTORY / "R12重绑/R12重绑与历史前像.patch"
AGENDA = "AGENTS.md"


def reviewer_raw(raw):
    text = raw.decode("utf-8-sig")
    field = re.search(r'^  "reviewed":\s*', text, re.MULTILINE)
    if field is None:
        return None
    _, end = json.JSONDecoder().raw_decode(text, field.end())
    return text[field.end():end].encode("utf-8")


def rehearse(root, baseline, with_review):
    stage.checkout(root, baseline, stage.BASE)
    for patch in (PRIOR_PATCH, THIS_PATCH):
        stage.git(root, "apply", str(patch))
    current = json.loads((root / BRIEF).read_bytes())
    old_source = (root / AGENDA).read_bytes()
    old_sha = h.sha(old_source)
    new_source = old_source + b"\n"
    new_sha = h.sha(new_source)
    if with_review:
        current["reviewed"]["digestCovers"][AGENDA] = old_sha
    else:
        current.pop("reviewed")
    current["pending"]["digestCovers"][AGENDA] = old_sha
    raw = h.encode(current)
    (root / BRIEF).write_bytes(raw)
    (root / AGENDA).write_bytes(new_source)
    release = json.loads(stage.command(root, sys.executable, "-I", "-B", stage.R12, "rebind"))
    after = (root / BRIEF).read_bytes()
    output = json.loads(after)
    assert after == raw and output["pending"]["digestCovers"][AGENDA] == old_sha
    stale = h.py(root, stage.BRIEF, "--复核通过", "仓外反例：缺当前来源新登记不可复核", allow_failure=True)
    assert stale.returncode != 0 and "须重新登记并复核" in stale.stderr.decode()
    assert (root / BRIEF).read_bytes() == raw
    probes = root.parent / ("dual" if with_review else "pending")
    probes.mkdir()
    frozen = (root / BRIEF).read_bytes()
    if with_review:
        altered = json.loads(frozen)
        altered["reviewed"]["digestCovers"][AGENDA] = new_sha
        forbidden = probes / "forbidden.json"
        h.record(forbidden, {"ops": [{"file": BRIEF, "op": "write", "overwrite": True,
                                      "content": h.encode(altered).decode("utf-8")}]})
        attempt = h.py(root, stage.R12, "apply", forbidden, allow_failure=True)
        assert attempt.returncode != 0 and "不得改变开课简报已复核原件" in attempt.stderr.decode()
        assert (root / BRIEF).read_bytes() == frozen
        reordered = json.loads(frozen)
        reordered["reviewed"] = dict(reversed(list(reordered["reviewed"].items())))
        h.record(forbidden, {"ops": [{"file": BRIEF, "op": "write", "overwrite": True,
                                      "content": h.encode(reordered).decode("utf-8")}]})
        attempt = h.py(root, stage.R12, "apply", forbidden, allow_failure=True)
        assert attempt.returncode != 0 and "不得改变开课简报已复核原件" in attempt.stderr.decode()
        assert (root / BRIEF).read_bytes() == frozen

        old_value = current["reviewed"]["digestCovers"][AGENDA]
        pairs = probes / "pairs.json"
        h.record(pairs, [{"old": old_value, "new": "a" * 64}])
        stage.command(root, sys.executable, "-I", "-B", stage.R12, "propagate", str(pairs))
        assert (root / BRIEF).read_bytes() == raw
    actual = stage.git_snapshot(root, "仓外生成新待复核源的实际父像", [AGENDA])
    stage.command(root, sys.executable, "-I", "-B", stage.BRIEF, "--更新摘要基准",
                  "仓外验证待复核必须通过原命令针对现行源重新生成")
    refreshed_raw = (root / BRIEF).read_bytes()
    updated = json.loads(refreshed_raw)
    assert updated["pending"]["digestCovers"][AGENDA] == new_sha and updated["pending"]["commit"] == actual
    assert reviewer_raw(refreshed_raw) == (reviewer_raw(raw) if with_review else b"null")
    return {"passed": True, "oldReviewedSHA256": h.sha(reviewer_raw(raw)) if with_review else None,
            "oldReviewedIdentical": reviewer_raw(after) == reviewer_raw(raw),
            "pendingBytesUnchangedByR12": after == raw,
            "staleApprovalRejectedWithoutWrite": True,
            "originalPendingRegistrationBoundNewSource": True,
            "rebind": release, "rejectExplicitRewriteAndPreservePropagation": with_review,
            "runnerSHA256": h.sha((root / stage.R12).read_bytes())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--基准库", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="831-brief-retained-review-") as scratch:
        parent = Path(scratch)
        results = {name: rehearse(parent / name, a.基准库.resolve(strict=True), dual)
                   for name, dual in (("既有已复核与待复核同时存在", True), ("只有待复核", False))}
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
