import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


src = Path(sys.argv[1]).resolve()
here = Path(__file__).resolve().parent
r = load(Path(sys.argv[2]).resolve(), "cross_runner")
with tempfile.TemporaryDirectory(prefix="brief-exact-") as tmp:
    root = Path(tmp)
    names = (r.FIXED_TOOLS["r12"], r.POLICY_BRIEF, r.POLICY_VERSION)
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / name, path)
    helper = load(root / names[0], "fixed_r12")
    brief, version = [root / name for name in names[1:]]
    old_brief, old_version = [p.read_bytes() for p in (brief, version)]
    before_state = r.file_state(root, r.POLICY_BRIEF)
    ref = root / "brief-before.json"
    ref.write_bytes(old_brief)
    version_doc, version_fmt = helper.fmt_of(old_version)
    for pointer in ("/maintenanceRound/actualCheck", "/maintenanceRound/installation", "/current/installation"):
        helper.set_pointer(version_doc, pointer, "test-new-certified-artifact.json", create=False)
    version.write_bytes(helper.dump(version_doc, version_fmt))
    t = {"briefBefore": {"file": ref.name, "sha256": r.digest(old_brief)},
         "versionBeforeSHA256": r.digest(old_version), "versionAfterSHA256": r.digest(version.read_bytes())}
    brief_doc, fmt = helper.fmt_of(old_brief)
    before_doc = copy.deepcopy(brief_doc)
    n = helper.rebind_json(brief_doc, {t["versionBeforeSHA256"]: t["versionAfterSHA256"]},
                           {r.POLICY_VERSION: t["versionAfterSHA256"]})
    assert n == 1
    brief.write_bytes(helper.dump(brief_doc, fmt))
    r.validate_terminal_brief(root, t, before_state)
    assert brief_doc["reviewed"] == before_doc["reviewed"]
    guards = {}
    for key, mutate in (("企图改已复核摘要", lambda x: x["reviewed"].update({"actor": "fixture"})),
                        ("企图改另一个待审字段", lambda x: x["pending"].update({"actor": "fixture"}))):
        altered = copy.deepcopy(brief_doc)
        mutate(altered)
        brief.write_bytes(helper.dump(altered, fmt))
        try:
            r.validate_terminal_brief(root, t, before_state)
        except ValueError as exc:
            guards[key] = str(exc)
        else:
            raise AssertionError(key)
    print(json.dumps({"原实际文件": names[1:], "原程序派生字段数": n, "精确单指针允许": True,
                      "已复核值原样": True, "旁路拒绝": guards,
                      "终态实际采用": False}, ensure_ascii=False, indent=2))
