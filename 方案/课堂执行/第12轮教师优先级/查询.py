"""只读教师决策索引；不发材料，不改排程，不登记学习事实。"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / '协作入口.md').is_file())


def query(day=None, activity=None):
    doc = json.loads((HERE / '分值优先级表.json').read_text(encoding='utf-8'))
    for rel, expected in doc['sourceHashes'].items():
        p = ROOT / rel
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != expected:
            raise ValueError('优先级索引与当前来源不符，先重新生成并核对：' + rel)
    rows = [r for r in doc['activities'] if (day is None or r['day'] == day)
            and (activity is None or r['activityId'] == activity)]
    if not rows:
        raise ValueError('没有匹配的当前活动')
    return {'teacherOnly': True, 'readOnly': True, 'classroomAdmissionGranted': False,
            'boundary': '索引不授改日序、删内容、材料释放或学习成果；分值是整题分值，不可跨行重复累计，未知不等于零。',
            'activities': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--day', type=int, choices=range(1, 31), metavar='1..30')
    group.add_argument('--activity')
    args = parser.parse_args()
    try:
        print(json.dumps(query(args.day, args.activity), ensure_ascii=False, indent=1))
    except (ValueError, KeyError, OSError) as exc:
        raise SystemExit('停止：' + str(exc))


if __name__ == '__main__':
    main()
