#!/usr/bin/env python3
"""从原阶段字节生成待审终态工具，原交接及准备检出均只读。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "政策装入复验/R13装后读回/终态"
R13 = "方案/系统维护/20261114-第13轮提分/工具/一键改稿.py"
STAGE_RUNNER_SHA = "ee6392e31a38d27d7dbb8c20e91b9e9441480d37a861cf1f231f9edfd6426416"


def command(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTHON"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
    return subprocess.check_output(args, cwd=root, env=env)


def prepare(stage, output):
    raw = command(stage, "git", "show", "HEAD:" + R13)
    if hashlib.sha256(raw).hexdigest() != STAGE_RUNNER_SHA:
        raise ValueError("首阶段 Git 中的 R13 与历史准确使用版本不一致")
    os.umask(0o077)
    output.mkdir()
    runner = output / R13
    runner.parent.mkdir(parents=True)
    runner.write_bytes(raw)
    generator = output / "生成终态.py"
    generator.write_bytes((OLD / "生成终态.py").read_bytes())
    for patch in (OLD / "R13终态跨版本与简报精确派生.patch",
                  HERE / "R13终态按确切规则源重新登记简报.patch",
                  HERE / "终态生成器登记准确简报与首周证据.patch"):
        command(output, "git", "apply", "--check", str(patch))
        command(output, "git", "apply", str(patch))
    for path in (runner, generator):
        compile(path.read_bytes(), str(path), "exec")
    return {name: {"file": path.relative_to(output).as_posix(),
                   "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for name, path in (("runner", runner), ("generator", generator))}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--首阶段检出", type=Path, required=True)
    ap.add_argument("--仓外输出", type=Path, required=True)
    a = ap.parse_args()
    stage, out = a.首阶段检出.resolve(strict=True), a.仓外输出.resolve()
    if out.is_relative_to(stage) or out.is_relative_to(HERE.parents[3]):
        ap.error("输出应在交接仓与实际执行检出之外")
    print(json.dumps(prepare(stage, out), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
