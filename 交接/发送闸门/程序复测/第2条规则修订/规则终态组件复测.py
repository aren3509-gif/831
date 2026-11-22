#!/usr/bin/env python3
"""仓外验证简报登记和首周双读回组件，不生成事务或安装见证。"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile


R13 = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
BRIEF = "开课简报基准.json"
BRIEF_APP = "开课简报.py"
VERSION = "当前版本.json"
REGISTRY = "方案/课堂执行/已审课堂活动登记R5.json"
GATE = "方案/课堂执行/R5当前升级准入.json"


def imported(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fails(call):
    try:
        call()
    except (ValueError, subprocess.CalledProcessError) as exc:
        return str(exc)
    raise RuntimeError("终态验核意外放过篡改")


def rehearsal(stage, tools, output):
    generator = imported(tools / "生成终态.py", "rule_terminal_generator_probe")
    runner = imported(tools / R13, "rule_terminal_guard_probe")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTHON"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
    call = generator.checked_process
    base = call(stage, env, "git", "rev-parse", "HEAD").decode().strip()
    with tempfile.TemporaryDirectory(prefix="rule-terminal-guard-test-", dir=output) as temp:
        root = Path(temp) / "check"
        root.mkdir()
        call(root, env, "git", "init", "-q")
        call(root, env, "git", "fetch", "--no-tags", "--", str(stage), base)
        call(root, env, "git", "checkout", "-q", "--detach", "FETCH_HEAD")
        monitored, _ = runner.brief_source_contract((stage / BRIEF_APP).read_bytes())
        for name in {*monitored, BRIEF, BRIEF_APP}:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((stage / name).read_bytes())
        assert not (root / ".git/831-teaching-session").exists() and call(root, env, "git", "remote") == b""
        version = root / VERSION
        old_version = version.read_bytes()
        new_version = old_version + b"\n"
        old_brief = (root / BRIEF).read_bytes()
        state = runner.file_state(root, BRIEF)
        new_brief, stdout, plan, app_sha = generator.register_terminal_brief(root, env, runner, base, new_version)
        version.write_bytes(new_version)
        (root / BRIEF).write_bytes(new_brief)

        def ref(path, raw):
            (root / path).write_bytes(raw)
            return {"file": path, "sha256": digest(raw)}

        tr = {"briefBefore": ref("probe-previous.json", old_brief), "briefAfter": ref("probe-current.json", new_brief),
              "briefRegistrationOutput": ref("probe-origin-output.json", stdout),
              "briefPlanCommit": plan, "briefProgramSHA256": app_sha,
              "versionBeforeSHA256": digest(old_version), "versionAfterSHA256": digest(new_version)}

        def validate(trial=tr):
            runner.validate_terminal_brief(root, trial, state, base)

        validate()
        monitored_file = root / "AGENTS.md"
        original = monitored_file.read_bytes()
        monitored_file.write_bytes(original + b"\n")
        source_rejected = fails(validate)
        monitored_file.write_bytes(original)
        assert "完整绑定" in source_rejected
        helper = runner.load_module(root, runner.FIXED_TOOLS["r12"], "test_legacy_rebind_effect")
        historical, fmt = helper.fmt_of(old_brief)
        historical["pending"]["digestCovers"][VERSION] = digest(new_version)
        (root / BRIEF).write_bytes(helper.dump(historical, fmt))
        legacy_rejected = fails(validate)
        assert "后像" in legacy_rejected
        (root / BRIEF).write_bytes(new_brief)
        changed_metadata = json.loads(new_brief)
        changed_metadata["pending"]["commit"] = base
        altered = helper.dump(changed_metadata, fmt)
        (root / BRIEF).write_bytes(altered)
        plan_rejected = fails(lambda: validate(tr | {"briefPlanCommit": base,
                                                      "briefAfter": ref("probe-false-commit.json", altered)}))
        assert "父像" in plan_rejected
        changed_review = json.loads(new_brief)
        changed_review["reviewed"]["digestCovers"][VERSION] = digest(new_version)
        altered = helper.dump(changed_review, fmt)
        (root / BRIEF).write_bytes(altered)
        review_rejected = fails(lambda: validate(tr | {"briefAfter": ref("probe-false-review.json", altered)}))
        assert "已复核原件" in review_rejected

    stage_evidence = json.loads((stage / GATE).read_bytes())["currentMaintenanceEvidenceRef"]["file"]
    previous = json.loads((stage / stage_evidence).read_bytes())["evidence"]["week1Materials"]
    new_week, original_week = generator.fresh_week_evidence(stage, env, output,
                                                            digest((stage / REGISTRY).read_bytes()), previous)
    verified = json.loads(new_week)
    original = json.loads(original_week)
    assert verified["passed"] is True
    if original["passed"] is False:
        assert len(verified["existingFrozenDraftCases"]) == len(original["currentContextReplay"]["teacherAnswerFrozenFailures"])
    return {"passed": True, "terminalGuardSHA256": digest((tools / R13).read_bytes()),
            "generatorSHA256": digest((tools / "生成终态.py").read_bytes()),
            "actualOriginalBriefRegistration": {"passed": True, "sourceCount": len(monitored),
                                                "exactPendingSHA256": digest(new_brief)},
            "rejected": {"monitoredSource": source_rejected, "oldPointerOnlyRebind": legacy_rejected,
                         "falseGitPlan": plan_rejected, "changedReviewed": review_rejected},
            "weekReadOnly": {"passed": True, "ordinaryRawPassed": original["passed"],
                             "observations": len(verified.get("existingFrozenDraftCases", [])),
                             "originalRawSHA256": digest(original_week), "verifiedSHA256": digest(new_week)},
            "actualInstallationOrReviewIssued": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("组件检出", "工具目录", "输出"):
        p.add_argument("--" + name, required=True, type=Path)
    a = p.parse_args()
    stage, tools, out = (path.resolve() for path in (a.组件检出, a.工具目录, a.输出))
    if out.is_relative_to(stage) or out.is_relative_to(tools):
        p.error("输出须在两个输入之外")
    os.umask(0o077)
    out.mkdir()
    print(json.dumps(rehearsal(stage, tools, out), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
