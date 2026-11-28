#!/usr/bin/env python3
"""831 外部核验（由 GitHub Actions 在 GitHub 服务器上运行；授课会话经代理不能触发、改写或伪造运行结果）。

逐项重核 831 仓库最新保存：受保护文件字节、放行日志只追加与编号、放行时间与 GitHub 服务器推送时间、
会话放行与日志一致、审查与冷读回执齐全且身份分离、闸门程序改动。结果写入 核验结果/<提交>.json，
有问题时以非零退出，使检查结论为 failure。
只用标准库；对目标仓库只读。
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

LOG = '发送闸门放行日志'
COLD_TYPES = ('开场', '续段开场', '讲解', '重讲', '专练', '补救', '答疑', '核答反馈', '小结', '同型框架', '收口')
GATE_FILES = ('发送闸门.py', '发送闸门/放行证据.py', '发送闸门/经济学核验.py', '发送闸门/冷读.py', '协作同步.py',
              '发送闸门/规则.json', '发送闸门/说明.md')


def git(root, *args, binary=False):
    out = subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True).stdout
    return out if binary else out.decode()


def show(root, rev, path):
    try:
        return git(root, 'show', f'{rev}:{path}', binary=True)
    except subprocess.CalledProcessError:
        return None


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(value):
    text = re.sub(r'[（(][^）)]*[）)]', '', str(value or ''))
    text = re.sub(r'(独立)?(子代理|会话|审查者|冷读者|运行)', '', text)
    return re.sub(r'[\s:：,，、]+', '', text).lower()


def api(repo, path):
    token = os.environ.get('GH_TOKEN', '')
    request = urllib.request.Request(f'https://api.github.com/repos/{repo}/{path}',
                                     headers={'Accept': 'application/vnd.github+json',
                                              **({'Authorization': 'Bearer ' + token} if token else {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def push_times(repo, branch):
    """GitHub 服务器记录的每次推送：after 提交 → 推送时间（服务器时间，授课端改不了）。"""
    times = {}
    page = 1
    while page <= 10:
        rows = api(repo, f'activity?ref=refs/heads/{urllib.request.quote(branch)}&per_page=100&page={page}')
        if not rows:
            break
        for row in rows:
            times[row['after']] = row['timestamp']
        page += 1
    return times


def ledger(root, head):
    problems, events, previous, counts, keys = [], [], None, {}, set()
    for line in git(root, 'rev-list', '--reverse', '--parents', head).splitlines():
        oid, *parents = line.split()
        if parents != ([previous] if previous else []):
            problems.append('放行日志不是单一只追加链：' + oid[:8])
        names = git(root, 'ls-tree', '--name-only', oid).split()
        if names != ['event.json']:
            problems.append('日志提交只能含 event.json：' + oid[:8])
        event = json.loads(show(root, oid, 'event.json') or b'{}')
        k = event.get('key')
        if not k or k in keys:
            problems.append('日志键缺失或重复：' + oid[:8])
        keys.add(k)
        if event.get('kind') == 'release':
            record = event.get('record', {})
            day, m = record.get('day'), record.get('M')
            if m != counts.get(day, 0) + 1 or k != f'release:{day}:{m}':
                problems.append(f'第{day}天编号不连续：{k}')
            counts[day] = m if isinstance(m, int) else counts.get(day, 0)
            if sha((event.get('body') or '').encode()) != record.get('正文SHA256'):
                problems.append(f'{k} 正文与正文SHA256不符')
        events.append((oid, event))
        previous = oid
    return events, problems


def check_reviews(root, rev, record):
    problems = []
    rows = record.get('审查') or []
    author = None
    reviewers = []
    for row in rows:
        data = show(root, rev, row.get('file', ''))
        if data is None or sha(data) != row.get('sha256'):
            problems.append('审单缺失或字节不符：' + str(row.get('file')))
            continue
        rv = json.loads(data)
        author = author or rv.get('写稿人')
        reviewers.append(key(rv.get('审查者')))
        if not rv.get('审查者') or key(rv.get('审查者')) == key(rv.get('写稿人')):
            problems.append('审查者与写稿人相同或缺失：' + row['file'])
    if len(set(reviewers)) != len(reviewers):
        problems.append('同一放行的两份审查出自同一审查者')
    if rows and record.get('类型') in COLD_TYPES:
        draft = record.get('草稿') or ''
        stem = draft[:-3] if draft.endswith('.md') else draft
        folder = str(Path(draft).parent)
        listing = git(root, 'ls-tree', '--name-only', rev, folder + '/').split('\n') if folder else []
        colds = [n for n in listing if Path(n).name.startswith(Path(stem).name + '.冷读-')]
        good = []
        for name in colds:
            rv = json.loads(show(root, rev, name) or b'{}')
            if rv.get('草稿SHA256') == record.get('草稿SHA256'):
                good.append(rv)
        if len(good) != 1:
            problems.append('冷读回执不是恰好一份：' + draft)
        else:
            reader = key(good[0].get('冷读者'))
            if not reader or reader in set(reviewers) | {key(author)} or good[0].get('必须改') != [] \
                    or good[0].get('结论') != '过':
                problems.append('冷读者与写稿人或审查者相同，或冷读未过：' + draft)
    return problems


def verify(root, repo, config, last, rev):
    result = dict(目标提交=rev, 核验时间=datetime.now(timezone.utc).isoformat(), 运行=os.environ.get('RUN_ID'),
                  检查={}, 问题=[], 待另一端复核=[])
    # 1 受保护字节
    for path, expected in config.get('受保护', {}).items():
        data = show(root, rev, path)
        ok = data is not None and sha(data) == expected
        result['检查']['受保护:' + path] = ok
        if not ok:
            result['问题'].append('受保护文件被改动：' + path)
    # 2 放行日志
    try:
        head = git(root, 'rev-parse', 'origin/' + LOG).strip()
    except subprocess.CalledProcessError:
        head = None
    events = []
    if head:
        events, problems = ledger(root, head)
        result['问题'] += problems
        if last and last.get('日志头'):
            if subprocess.run(['git', '-C', str(root), 'merge-base', '--is-ancestor', last['日志头'], head]).returncode:
                result['问题'].append('放行日志改写了已核过的历史')
        # 3 服务器推送时间
        try:
            pushed = push_times(repo, LOG)
            late = []
            for oid, event in events:
                at = (event.get('record') or {}).get('放行时间') or (event.get('record') or {}).get('at')
                server = pushed.get(oid)
                if at and server and datetime.fromisoformat(at.replace('Z', '+00:00')) > \
                        datetime.fromisoformat(server.replace('Z', '+00:00')):
                    late.append(event.get('key'))
            result['检查']['放行时间不晚于服务器推送'] = not late
            if late:
                result['问题'].append('放行记录时间晚于 GitHub 服务器推送时间：' + '、'.join(late[:5]))
        except OSError as exc:
            result['检查']['服务器推送时间'] = '未取到：' + str(exc)
    result['日志头'] = head
    # 4 会话与日志一致 + 5 审查与冷读
    by_day = {}
    for _, event in events:
        if event.get('kind') == 'release':
            by_day.setdefault(event['record']['day'], []).append(event['record'])
    for day, records in by_day.items():
        data = show(root, rev, f'发送闸门/会话/第{day:02d}天.json')
        saved = json.loads(data)['releases'] if data else []
        if records[:len(saved)] != saved:
            result['问题'].append(f'第{day}天会话放行与远端日志不一致')
        for record in saved:
            result['问题'] += [f'第{day}天第{record.get("M")}条：' + p for p in check_reviews(root, rev, record)]
    # 6 闸门程序改动
    base = config.get('已复核程序提交')
    if base:
        result['待另一端复核'] = [f for f in GATE_FILES + ('发送闸门/外部校验/核验.py', '.github/workflows/verify-831.yml')
                              if show(root, base, f) != show(root, rev, f)]
    result['通过'] = not result['问题']
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--目标', required=True); p.add_argument('--结果目录', required=True)
    p.add_argument('--配置', required=True); p.add_argument('--仓库', required=True)
    p.add_argument('--提交', default='origin/main')
    a = p.parse_args()
    out = Path(a.结果目录)
    out.mkdir(parents=True, exist_ok=True)
    config = json.loads(Path(a.配置).read_text(encoding='utf-8'))
    latest = out / '最新.json'
    last = json.loads(latest.read_text(encoding='utf-8')) if latest.is_file() else None
    rev = git(Path(a.目标), 'rev-parse', a.提交).strip()
    result = verify(Path(a.目标), a.仓库, config, last, rev)
    text = json.dumps(result, ensure_ascii=False, indent=1) + '\n'
    (out / (result['目标提交'] + '.json')).write_text(text, encoding='utf-8')
    latest.write_text(text, encoding='utf-8')
    print(json.dumps({'通过': result['通过'], '问题': result['问题'], '待另一端复核': result['待另一端复核']}, ensure_ascii=False, indent=1))
    return 0 if result['通过'] else 1


if __name__ == '__main__':
    sys.exit(main())
