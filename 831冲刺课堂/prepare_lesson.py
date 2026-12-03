"""教师使用的备课工作台。独立于学习账，不会开课。"""
import argparse
import json
from pathlib import Path

from classroom import source_root
from preparation_status import status
from storage import machine_home
from teacher_pipeline import TeacherGate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("backlog")
    q=sub.add_parser("generate")
    q.add_argument("spec",type=Path)
    q.add_argument("--parent")
    for name in ("review","freeze","inspect"):
        q=sub.add_parser(name)
        q.add_argument("id")
    args=p.parse_args()
    if args.cmd=="backlog":
        return status()
    gate=TeacherGate(source_root(),machine_home()/"教师审查",mode="LIVE")
    if args.cmd=="generate":
        spec=json.loads(args.spec.read_bytes())
        if not spec.get("exam_question_id") or not any("book" in r for r in spec["sources"]["textbook"]):
            raise ValueError("正式备课需绑定确切真题图与指定书目的实页")
        return {"candidate":gate.generate(spec,parent=args.parent)}
    if args.cmd=="review":
        r=gate.review(args.id)
        return {"candidate":args.id,"allowed":r["allowed"],"archive":str(gate.store)}
    if args.cmd=="freeze":
        return {"freeze":gate.freeze(args.id)}
    return gate.release(args.id)


if __name__=="__main__":
    from prep_backup import backup
    import sys
    try:
        print(json.dumps(main(),ensure_ascii=False,indent=2))
    finally:
        if sys.argv[1:2] in (["generate"],["review"],["freeze"]):
            print(json.dumps({"teacherBackup":backup()},ensure_ascii=False),file=sys.stderr)
