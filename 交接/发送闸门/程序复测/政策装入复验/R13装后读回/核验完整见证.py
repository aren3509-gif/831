"""Verify an independently retained real default-full observation after adoption."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

V2 = "方案/会话交接/20261121-模型政策v2"
LEGACY = V2 + "/核验模型策略接续.py"
CONT = "方案/课堂执行/核验R12当前接续.py"
SUPPLEMENT = "方案/会话交接/20261121-模型政策v2-装后证据补充/核验政策装后证据.py"


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, type=Path)
    ap.add_argument("--independent-full-output", required=True, type=Path)
    a = ap.parse_args()
    root = a.root.resolve()
    supplied_raw = a.independent_full_output.read_bytes()
    supplied = json.loads(supplied_raw)
    live = subprocess.run([sys.executable, "-I", "-B", str(root / LEGACY), "--root", str(root)],
                          cwd=root, capture_output=True, timeout=120)
    if live.returncode or not json.loads(live.stdout).get("adopted"):
        raise ValueError("现行默认完整核验未实际通过")
    if json.loads(live.stdout).get("policyAdoptionBinding") != supplied.get("policyAdoptionBinding"):
        raise ValueError("独立见证的政策实物与当前默认核验不同")
    cont = load_module(root / CONT, "current_policy_continuity")
    rd = cont.Reader(root)
    legacy = rd.module(LEGACY, "frozen_policy_v2")
    supplemental = rd.module(SUPPLEMENT, "supplemental_policy_readback")
    result = supplemental.verify_full_witness(rd, legacy, supplied, hashlib.sha256(supplied_raw).hexdigest())
    if rd.unchanged():
        raise ValueError("核验期间观察输入已变化")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
