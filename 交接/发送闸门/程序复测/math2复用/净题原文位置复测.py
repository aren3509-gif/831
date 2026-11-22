"""对照数二的净题原文位置回归，检查 831 改前、改后和全部登记净题。"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import types


def load_gate(root, revision=None):
    path = root / "发送闸门.py"
    source = subprocess.check_output(["git", "-C", root, "show", revision + ":发送闸门.py"]) if revision else path.read_bytes()
    module = types.ModuleType("question_gate")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def cases(g):
    conditions = "两种商品的价格相同。"
    option = "甲的需求增加。"
    paper = "## 题目\n\n" + conditions + "\n\n" + option
    originals = {g.canon(conditions), g.canon(option)}
    results = {}
    for name, text, allowed in [
        ("原题题干及选项", paper, originals),
        ("第二次重复选项", paper + "\n\n" + option, originals),
        ("原题本有两处同文", paper + "\n\n" + option, {g.canon(conditions): 1, g.canon(option): 2}),
        ("冒用下一道题标题", paper + "\n## 作答要求\n## 【独立作答】2020年微观第1题\n" + option,
         {g.canon(conditions): 1, g.canon(option): 2}),
        *[(marker + "下挪用尚未引用的选项", conditions + "\n" + marker + "\n" + option, originals)
          for marker in ["## 作答要求", "【作答要求】", "作答要求："]],
    ]:
        hits, review, extra = g.check_net_question(text, g.rules(), allowed, {})
        results[name] = dict(须独审=review, 额外文字=extra, 拦截码=[h["code"] for h in hits])
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    before = load_gate(args.root, "db3fcde63f3ae812fc06e37f75f32f5fda328c02")
    after = load_gate(args.root)
    old, new = cases(before), cases(after)
    for name, result in new.items():
        assert result["须独审"] == (name not in ("原题题干及选项", "原题本有两处同文")), (name, result)
    assert not old["第二次重复选项"]["须独审"]
    reg, rules = after.registry(), after.rules()
    accepted_before = accepted_after = count = 0
    changed = []
    for day in range(1, 31):
        for row in after.prepared_plan(day).values():
            if row["kind"] != "净题":
                continue
            m = after.material_by_id(reg, row["material_id"])
            body = row["body"]
            old_hits, old_extra, _ = before.check_net_question(body, rules, before.original_sentences(reg, m), {})
            new_hits, new_extra, _ = after.check_net_question(body, rules, after.original_sentences(reg, m), {}, m)
            count += 1
            accepted_before += not (old_hits or old_extra)
            accepted_after += not (new_hits or new_extra)
            if (bool(old_hits), old_extra) != (bool(new_hits), new_extra):
                changed.append(dict(日=day, 来源=row["source"], 原须独审=old_extra, 现须独审=new_extra,
                                    原有硬拒因=bool(old_hits), 现有硬拒因=bool(new_hits)))
    print(json.dumps(dict(数学二原版="30ce39e5582576a935b451ecce93c1749860bc5c",
                          原测试="工具/净题和考核原文回归.py", 改前=old, 改后=new, 已核登记净题=count,
                          原无额外文字或拒因=accepted_before, 现无额外文字或拒因=accepted_after, 判定改变=changed,
                          运行账SHA256=hashlib.sha256((args.root / after.RUNTIME).read_bytes()).hexdigest()),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
