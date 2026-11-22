#!/usr/bin/env python3
"""用真实本机旧持权检出验证鉴权，并在无凭据树测试互不变通的工具过渡。"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile


here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("prepare_protected_sync_test", here / "准备协作交接.py")
prep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prep)


def rejected(probe, expected):
    try:
        probe()
    except (ValueError, subprocess.CalledProcessError) as error:
        assert expected in str(error), str(error)
        return str(error)
    raise AssertionError("未拒绝不匹配的协作工具或访问前像")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("持权规则树", "程序候选", "改前回放"):
        parser.add_argument("--" + name, type=Path, required=True)
    a = parser.parse_args()
    root, candidate, replay = (p.resolve(strict=True) for p in (a.持权规则树, a.程序候选, a.改前回放))
    original = root / prep.ORIGINAL
    protected = ("方案/课堂执行/正式课堂运行证据R5.json", prep.GATE, prep.MOBILE, "授课权.json", prep.SYNC, prep.ORIGINAL)
    frozen = {name: prep.sha((root / name).read_bytes()) for name in protected}
    sync = (root / prep.SYNC).read_bytes()
    desired = prep.git(candidate, "show", "HEAD:" + prep.SYNC)
    old, new = prep.sha(sync), prep.sha(desired)
    assert old != new
    base = prep.git(root, "rev-parse", "HEAD").decode().strip()
    bundle = {"baseCommit": base, "actor": "GPT", "tools": {"sync": {"file": prep.SYNC, "sha256": old}},
              "syncToolTransition": {"beforeSHA256": old, "afterSHA256": new}}
    with tempfile.TemporaryDirectory(prefix="831-sync-handoff-review-") as tmp:
        lab = Path(tmp)
        tool = lab / "isolated-tool"
        tool.mkdir()
        bootstrap = prep.bootstrap(root, original, tool, replay)
        isolated = tool / prep.ENTRY
        runner = prep.imported(isolated, "isolated_sync_transition_components")
        first = runner.auth_and_sentinels(root, bundle)
        assert runner.auth_and_sentinels(root, bundle) == first
        wrong = rejected(lambda: runner.authenticate_old_sync(root, bundle, desired), "旧协作鉴权源码")
        uninstalled = rejected(lambda: runner.require_installed_sync_runner(root, base), "须先按原受保护程序装入")
        missing_core = rejected(lambda: runner.check_sync_installation_after(root, bundle["syncToolTransition"]),
                                "新协作程序缺同批受保护根闸门核心")

        # 测试文件只是组件输入，未写授课权、安装清单或任何审单。
        stand = lab / "isolated-guard"
        stand.mkdir()
        sync_path, other = stand / prep.SYNC, stand / "other-fixed-tool.py"
        sync_path.write_bytes(sync)
        other.write_bytes(b"# immutable")
        state = runner.file_state(stand, prep.SYNC)
        immutable = {prep.SYNC: old, other.name: prep.sha(other.read_bytes())}
        image = runner.SyncImage(bundle, state)
        image.check(stand, immutable)
        sync_path.write_bytes(b"unknown new bytes")
        bad_image = rejected(lambda: image.check(stand, immutable), "未审字节")
        sync_path.write_bytes(desired)
        image.check(stand, immutable, final=True)
        other.write_bytes(b"# changed")
        other_changes = rejected(lambda: image.check(stand, immutable, final=True), "other-fixed-tool.py")
        other.write_bytes(b"# immutable")
        sync_path.chmod(0o755 if state["mode"] != 0o755 else 0o644)
        mode_changes = rejected(lambda: image.check(stand, immutable), "权限变化")
        sync_path.chmod(state["mode"])
        sync_path.write_bytes(sync)
        rollback = rejected(lambda: image.check(stand, immutable), "回退")
        early = runner.SyncImage(bundle, state)
        incomplete = rejected(lambda: early.check(stand, immutable, final=True), "未审字节")

        trial = lab / "uncredentialed"
        prep.git(lab, "clone", "--quiet", "--no-hardlinks", "--", str(root), str(trial))
        prep.git(trial, "remote", "remove", "origin")
        assert not (trial / ".git/831-teaching-session").exists()
        original_runner = prep.imported(original, "original_r13_bootstrap_probe")
        frozen_sources = {u["sourceRef"]["file"] for u in json.loads((trial / original_runner.CONFIG).read_bytes())["R5NecessaryUnits"]}
        assert not original_runner.forbidden(prep.ENTRY, frozen_sources) and prep.ENTRY not in original_runner.FIXED_TOOLS.values()
        patch = tool / prep.BOOT_INPUT / "独立入口程序补丁.json"
        r12 = original_runner.FIXED_TOOLS["r12"]
        proc = subprocess.run([sys.executable, "-I", "-B", r12, "apply", str(patch)], cwd=trial,
                              env=prep.PY_ENV, check=True, capture_output=True)
        assert json.loads(proc.stdout)["files"] == [prep.ENTRY]
        assert (trial / prep.ENTRY).read_bytes() == isolated.read_bytes()
        assert (trial / prep.SYNC).read_bytes() == sync
    assert frozen == {name: prep.sha((root / name).read_bytes()) for name in protected}
    summary = {"passed": True, "入口SHA256": bootstrap["entrySHA256"], "先行待审包SHA256": bootstrap["bundleSHA256"],
               "真实旧工具两次只读鉴权一致": True, "无凭据原R12只写独立入口": True,
               "组件按实际候选Git对象取新字节": prep.git(candidate, "rev-parse", "HEAD").decode().strip(),
               "拒例": [wrong, uninstalled, missing_core, bad_image, other_changes, mode_changes, rollback, incomplete],
               "受保护输入未变": frozen, "正式签发或交接执行": False, "远端写入": 0}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
