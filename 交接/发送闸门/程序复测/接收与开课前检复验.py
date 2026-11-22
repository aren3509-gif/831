"""Run two 7.3 preflight cases in a disposable installation snapshot."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

RUNTIME = Path("方案/课堂执行/正式课堂运行证据R5.json")
MANIFEST = "831-base-manifest.json"
SITE = '''
import json
import os
from pathlib import Path
import sys

log = Path(os.environ["PROBE_TRACE"])
mode = os.environ["PROBE_MODE"]

def record(event, value):
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps([event, value], ensure_ascii=False) + "\\n")

def no_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname"}:
        record("blocked-network", event)
        raise RuntimeError("Network and host sockets disabled for isolated test")
    if event == "subprocess.Popen" and args[1] != [
        "git", "--no-optional-locks", "rev-parse", "--absolute-git-dir"
    ]:
        record("blocked-subprocess", Path(args[0]).name)
        raise RuntimeError("Only the local checkout lock lookup is allowed")

def availability_only(side, operation, payload):
    record("controlled-host-request", operation)
    if operation != "availability":
        raise RuntimeError("Unexpected host operation")
    return {"verified": True}

def trace_host(frame, event, value):
    if event != "call":
        return
    name = frame.f_code.co_name
    source = Path(frame.f_code.co_filename).name
    if name in {"start_occupied_day", "start_formal_from_live_user"}:
        record("blocked-opening", name)
        raise RuntimeError("Classroom opening is disabled for isolated test")
    if name == "verify_capability" and source == "发送闸门.py" and mode == "availability-only":
        frame.f_globals["evidence"].host_request = availability_only
    if name == "host_request" and source == "放行证据.py":
        record("host-request", frame.f_locals["operation"])
        if frame.f_locals["operation"] != "availability":
            raise RuntimeError("Unexpected host operation")

sys.addaudithook(no_network)
sys.setprofile(trace_host)
'''


def encoded(doc):
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy_snapshot(source, destination):
    shutil.copytree(
        source, destination, symlinks=True,
        ignore=shutil.ignore_patterns(".git", "__pycache__"),
    )


def receive_probe(snapshot, work):
    manifest = json.loads((snapshot / MANIFEST).read_bytes())
    assert manifest["format"] == "831-mobile-base-v1"
    runtime_bytes = (snapshot / RUNTIME).read_bytes()
    assert json.loads(runtime_bytes)["formalStarted"] is True
    archive = work / "local-base.zip"
    dest = work / "receive-target"
    receipt = work / "receive-receipt.json"
    missing = []
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=1) as bundle:
        files = {}
        for name in manifest["files"]:
            source = snapshot / name
            assert not source.is_symlink()
            assert source.resolve().is_relative_to(snapshot.resolve())
            if not source.is_file():
                missing.append(name)
                continue
            raw = source.read_bytes()
            files[name] = {"bytes": len(raw), "sha256": sha(raw)}
            bundle.writestr(name, raw)
        assert str(RUNTIME) in files
        manifest.update(files=files, baseId=sha(encoded(files)))
        bundle.writestr(MANIFEST, encoded(manifest))
    with zipfile.ZipFile(archive) as bundle:
        assert set(bundle.namelist()) == {MANIFEST, *files}
        assert bundle.read(str(RUNTIME)) == runtime_bytes
        assert bundle.testzip() is None
    before = set(work.iterdir())
    assert dest not in before and receipt not in before
    cli = subprocess.run(
        [sys.executable, "-B", str(snapshot / "831_mobile.py"), "receive",
         str(archive), file_sha(archive), str(dest), "--receipt", str(receipt)],
        cwd=snapshot, capture_output=True, text=True, timeout=90,
    )
    refusal = cli.stderr.splitlines()[-1] if cli.stderr else ""
    assert cli.returncode == 1 and not cli.stdout, (cli.returncode, refusal)
    assert refusal == "ValueError: 基础包运行账已开课，禁止用初次接收重开课程。", refusal
    assert set(work.iterdir()) == before
    return {
        "命令": "python3 -B 831_mobile.py receive <本地基包> <对应SHA256> <全新目标路径> --receipt <新回执>",
        "退出码": cli.returncode, "拒绝原因": refusal,
        "格式成员与ZIP完整性": True, "原正式运行账逐字节读回": True,
        "基线清单文件数": len(files), "原清单中本地不存在的旧恢复包数": len(missing),
        "目的目录建立": False, "成功回执建立": False, "临时解包目录残留": False,
    }


def work_files(root):
    return {
        item.relative_to(root).as_posix()
        for item in root.rglob("*")
        if ".git" not in item.relative_to(root).parts
    }


def gate_probe(snapshot, work):
    cap = snapshot / "发送闸门/端能力/GPT.json"
    assert not cap.exists()
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("GIT_", "PYTHON"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, PYTHONUTF8="1")
    subprocess.run(["git", "init", "-q"], cwd=snapshot, env=env, check=True)
    runner = work / "instrumentation"
    runner.mkdir()
    (runner / "sitecustomize.py").write_text(SITE, encoding="utf-8")
    env["PYTHONPATH"] = str(runner)
    gitdir = snapshot / ".git"
    runtime_before = file_sha(snapshot / RUNTIME)
    files_before = work_files(snapshot)
    git_before = set(gitdir.rglob("*"))
    cases = {}
    for mode, expected_trace, required_text in (
        ("actual", [["host-request", "availability"]], "缺少本端可信原生课堂适配器"),
        ("availability-only", [["controlled-host-request", "availability"]], "缺少已实测的本端能力记录"),
    ):
        trace = work / (mode + ".jsonl")
        cli = subprocess.run(
            [sys.executable, "-B", "发送闸门.py", "开课", "--原话", "开始今天的课", "--端", "GPT"],
            cwd=snapshot, capture_output=True, text=True, timeout=40,
            env=dict(env, PROBE_TRACE=str(trace), PROBE_MODE=mode),
        )
        events = [json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []
        assert cli.returncode == 1 and not cli.stderr, (cli.returncode, cli.stdout, cli.stderr)
        assert required_text in cli.stdout, cli.stdout
        assert events == expected_trace, events
        assert file_sha(snapshot / RUNTIME) == runtime_before
        assert work_files(snapshot) == files_before
        assert set(gitdir.rglob("*")) - git_before == {gitdir / "831-gate.lock"}
        cases[mode] = {
            "退出码": cli.returncode, "拒绝原因": cli.stdout.strip(), "宿主调用追踪": events,
            "真实网络或宿主连接次数": 0, "开课后检或投递调用": False,
            "开课前检回执或会话文件产生": False, "原运行账字节一致": True,
        }
    return {
        "命令": 'python3 -B 发送闸门.py 开课 --原话 "开始今天的课" --端 GPT',
        "本端能力记录存在": False, "真实缺适配器": cases["actual"],
        "仅模拟宿主可用且仍缺端能力": cases["availability-only"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--work-parent", type=Path)
    opts = parser.parse_args()
    original_runtime = file_sha(opts.baseline / RUNTIME)
    assert file_sha(opts.candidate / RUNTIME) == original_runtime
    with tempfile.TemporaryDirectory(prefix="test-", dir=opts.work_parent) as temp:
        work = Path(temp)
        snapshot = work / "snapshot"
        copy_snapshot(opts.candidate, snapshot)
        assert file_sha(snapshot / RUNTIME) == original_runtime
        paths = ("831_mobile.py", "发送闸门.py", "发送闸门/放行证据.py")
        source_sha = {path: file_sha(snapshot / path) for path in paths}
        assert source_sha == {path: file_sha(opts.candidate / path) for path in paths}
        result = {"通过": True, "候选入口摘要": source_sha,
                  "手机基包初次接收": receive_probe(snapshot, work),
                  "端能力缺失的开课前检": gate_probe(snapshot, work)}
        assert file_sha(opts.candidate / RUNTIME) == original_runtime
        assert file_sha(opts.baseline / RUNTIME) == original_runtime
    print(encoded(result).decode(), end="")


if __name__ == "__main__":
    main()
