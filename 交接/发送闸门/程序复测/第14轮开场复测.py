"""取首日真实开场，在同一检查入口复测附录 E 的三种缺块。"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import types


def gate(root, revision=None):
    path = root / "发送闸门.py"
    code = (subprocess.check_output(["git", "-C", root, "show", revision + ":发送闸门.py"])
            if revision else path.read_bytes())
    mod = types.ModuleType("opening_gate")
    mod.__file__ = str(path)
    exec(compile(code, str(path), "exec"), mod.__dict__)
    return mod


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("候选", type=Path)
    root = parser.parse_args().候选.resolve()
    old = gate(root, "b11b7b0")
    new = gate(root)
    opening = next(row["body"] for row in new.prepared_plan(1).values() if row["kind"] == "开场")
    names = new.rules()["开场节名"]
    cases = {"登记开场原文": opening}
    for name, start, end in [("任务只剩标题", names[0], names[1]),
                             ("倒推只剩顺序", names[1], "所以今天按这个顺序学"),
                             ("交付只剩计划时长", names[3], "计划时长：")]:
        head, marker, rest = opening.partition(start)
        _, next_marker, tail = rest.partition(end)
        assert marker and next_marker
        cases[name] = head + marker + "\n\n" + next_marker + tail
    report = {}
    for label, text in cases.items():
        prior = old.check_opening(text, 1, old.rules())
        current = new.check_opening(text, 1, new.rules())
        assert not prior and bool(current) == (label != "登记开场原文"), (label, prior, current)
        report[label] = {"修前": prior, "修后": current}
    registry = new.registry()
    scope = new.opening_question_scope(registry, 1)
    assert len(scope["准许预告"]) == len(scope["独写时才给"]) == 1
    leaked = opening.replace("↑ 需要按题给的偏好比较买得起的组合",
                             "↑ 独立真题给每种商品的单价都相同，而且两件商品的效用只看买得更多的那一种")
    assert leaked != opening
    for label, body in [("首日原开场", opening), ("明示独写题条件", leaked),
                        ("提前逐字发布独写题", opening + "\n" + scope["独写时才给"][0]["原文"])]:
        flags = new.opening_preview_problems(body, scope)
        assert bool(flags) == (label != "首日原开场"), (label, flags)
        report[label] = {"修后": flags}
    daily = {}
    for day in range(1, 31):
        try:
            current = new.opening_question_scope(registry, day)
        except new.GateError as exc:
            daily[day] = {"登记题源拒因": str(exc)}
            continue
        text = (root / new.OPENING.format(day)).read_text()
        daily[day] = {"预告字段": len(current["准许预告"]), "独写字段": len(current["独写时才给"]),
                      "预告边界检查": new.opening_preview_problems(text, current)}
    print(json.dumps({"来源": "第14轮执行指令 §4.2、§6.2、§9.3、附录E", "检查": "开场 → F15", "30日题源": daily,
                      "首日登记开场SHA256": hashlib.sha256(opening.encode()).hexdigest(), "实测": report},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
