#!/usr/bin/env python3
"""831 外部核验（由 GitHub Actions 在 GitHub 服务器上运行；授课会话经代理不能触发、改写或伪造运行结果）。

逐项重核 831 仓库最新保存：受保护文件字节、放行日志只追加与编号、放行时间与 GitHub 服务器推送时间、
会话放行与日志一致、审查与冷读回执齐全且身份分离、闸门程序改动。结果写入 核验结果/<提交>.json，
有问题时以非零退出，使检查结论为 failure。
只用标准库；对目标仓库只读。
"""
import argparse
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import urllib.request
import urllib.parse
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

LOG = '发送闸门放行日志'
COLD_TYPES = ('开场', '续段开场', '讲解', '重讲', '专练', '补救', '答疑', '核答反馈', '小结', '同型框架', '收口')
PROTECTED = {
    '方案/课堂执行/正式课堂运行证据R5.json': '045a23d59195208404f9e12fd1ed2932444f1ba111df67e3dfa9b34c15156529',
    '方案/课堂执行/课堂准入核验R5.py': '136b7a43daaf79fdcfecebd6b1059dbde260042331b527446ad35c70d34c97c8',
}
CONFIG = '发送闸门/外部校验/核验配置.json'
WORKFLOW = '.github/workflows/verify-831.yml'
VERIFIER = '发送闸门/外部校验/核验.py'
# 旧线上版本只能提供已经观测到的日志头。它没有逐条保留 GitHub 推送时间，也没有核全父边。
LEGACY_CHECK = ('20c2cb22153113b6a5257ac323598bfa836b53a8e9449ca11d8564b04d2563dd',
                '16e9dbd5ef46f3bda33d7ab63dc80e212dd52ae8a94d22959b64e4265d188c7d')
# 34b2b65 上已上线的核验按 attempt 归档并核全历史父边及服务器时间。
PRE_T6_CHECK = ('0fa61e5a2771731bbe56fd0f4434a2e51379c0d8aec81c75a78b09091fe8fc8e',
                '257548477cc9cd5a545de353f417f117607a016f4e103dfdd10a9b9eb15f2703')
# 沿用已上线的上一版核验原件。旧成功运行继续承接，当前回执重新检查实际入库下界。
PRE_DELIVERY_CLOCK_CHECK = ('0fa61e5a2771731bbe56fd0f4434a2e51379c0d8aec81c75a78b09091fe8fc8e',
                            'd304d10f66e046181d886783a397f7a5310b92d182fe96049140db14b253ff61')
# 7446d89 在施工分支经 GitHub 成功核验，供分路核验更新后的历史承接。
PRE_COLD_ROUTE_CHECK = ('0fa61e5a2771731bbe56fd0f4434a2e51379c0d8aec81c75a78b09091fe8fc8e',
                        'c1d2fbbbe02b4634c729da92f7fdefbeb97062dd08242dcb7b4600f04db81d8f')
OID = re.compile(r'[0-9a-f]{40}')
ZERO = '0' * 40
SESSIONS = '发送闸门/会话/'
PREP = '发送闸门/备课'
DRAFTS = SESSIONS + '草稿'
ARCHIVE = '交接/Claude施工'
T9 = '678e52af22684537c406b5e5ff7f5d80edba7989'
COLD_FILE = re.compile(r'.+\.冷读-.*\.json')
COURSE_DAY = re.compile(r'第(\d+)天')
HEX = re.compile(r'[0-9a-f]{64}')
COLD_PUNCT = re.compile(r'[\s，。、；：！？,.;:!?（）()【】\[\]“”"‘’\'《》<>—\-…·]+')
# 与 T9 冷读包的学生侧展示内容及已入库的缺天试点指纹一致。
SEND_TIME = {
    '小结': '学生交了本段接手题、教师单发核答之后，学生说“继续”才发',
    '同型框架': '核答之后、学生说“继续”才发',
    '核答反馈': '学生交卷后，针对学生原答单发',
    '收口': '当天最后一项核完后',
    '开场': '当天第一条',
}
COLD_REQUEST = (
    '你只拿到这份冷读包，不读任何规则文件。按“学生已学”、“学生此前读过的本段各条”、“发送时点”和“学生原话”设想学生此刻的知识，'
    '从头逐句读正文：每读一句写下学生此时在做什么、能否看懂、卡在哪个没学过或没交代的词。'
    '对照“学生原话”逐条判断学生说过的问题会不会再出现。'
    '把会让学生看不懂或再犯原问题的地方列进“必须改”，可改可不改的列进“可改”。'
    '回执照抄冷读包SHA256、草稿SHA256、天、阶段和整个“冷读轮”对象，并写冷读者（稳定号）、冷读会话、逐句（至少3条，每条含原句和学生此时）、'
    '必须改（列表）、可改（列表）、结论（必须改为空才写过）。')
# 未改 T6 的已归档提交及其祖先按当时的包重建，旧稿上的自报版本不能降级协议。
PRE_T6 = 'd9bea1913d41176c94dc217d6dd596b3b006b14c'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
PROFILE = '学习记录/个人档案/学习卡点与教学响应.json'
JOURNALS = '学习记录/每日学习'
COURSE_RULES = '方案/带学规则.json'
T6_REQUEST = COLD_REQUEST.replace('“学生已学”、', '“学生已学”、“忘过的词”、').replace(
    '对照“学生原话”', '“忘过的词”列出学生此前自述有时想不起的内容。空表表示此前没有已核实可列的记录。'
    '写出“最早断点”的正文原句；没有就填空字符串。对照“学生原话”')
A1_RESTART_SOURCE = '材料 R5-FIRST:A1#TEACH::teacher-first-goal｜字段 1｜块 5-6'
A1_FIRST_HANDOFF = A1_RESTART_SOURCE + ' ＋接手 材料 R5-FIRST:A1#WRITE::clean-first-task｜全部主字段'
RESTART_ROUTE_FIELD = '已核答后重启路线'
PREVIEW_MESSAGE_TYPES = ('开场', '续段开场')
RESTART_BODY_TIME = 'A1原接手题已有可信核答。重启接续讲解，前两块实收后单发本条。'
RESTART_SUMMARY_TIME = 'A1原接手题已有可信核答。本轮讲解正文完整实收后，等学生本次说“继续”才发。'
ROUTE_REQUIREMENT = (
    '包顶层的本段前文、已学术语和发送时点对应首学。请按“已核答后重启路线”独立冷读同一组正文原句。'
    '用顶层的“逐句、最早断点、必须改、可改、结论”填写首学判断，在回执的“已核答后重启路线”对象中再填写同样五项。'
    '每条路线至少检查三句，并在“学生此时”写明该路线的阅读依据。两条路线都能看懂才能通过。')
PILOT = ('R5-FIRST:A1#TEACH', '5bdf8b59575a1a74f0b8a673c2ff11261c001fbccf09f70dbf7c2366c3fcf4f7',
         '8d4e6a7a7ec19f5e8381f9a1373839fe8f54d2619bc40396b0713706013ce2aa')
HOST = '手机课堂记录/本地宿主/'
SIDES = ('GPT', 'Claude')
DATABASES = {
    '收件.sqlite3': ('reservation', 'delivery', 'reservation_clock', 'media', 'student', 'student_label',
                    'student_context', 'summary_continuation_input', 'summary_continuation_opening',
                    'summary_continuation_reservation'),
    '本地输入服务.sqlite3': ('review_number', 'intent', 'attestation', 'requirement', 'opening'),
    '时钟观察.sqlite3': ('opening',),
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def stamp(text):
    value = datetime.fromisoformat(text.replace('Z', '+00:00'))
    require(value.tzinfo is not None, '时间缺时区')
    return value


def git(root, *args, binary=False):
    out = subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True).stdout
    return out if binary else out.decode()


def show(root, rev, path):
    try:
        return git(root, 'show', f'{rev}:{path}', binary=True)
    except subprocess.CalledProcessError:
        return None


def paths(root, rev, *names):
    return git(root, 'ls-tree', '-rz', '--name-only', rev, '--', *names).split('\0')[:-1]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(value):
    text = re.sub(r'[（(][^）)]*[）)]', '', str(value or ''))
    text = re.sub(r'(独立)?(子代理|会话|审查者|冷读者|运行)', '', text)
    return re.sub(r'[\s:：,，、]+', '', text).lower()


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(urllib.parse.urlsplit(newurl).scheme == 'https', 'GitHub 下载重定向必须使用 HTTPS')
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect is not None and urllib.parse.urlsplit(newurl).netloc != 'api.github.com':
            redirect.remove_header('Authorization')
        return redirect


def github_response(repo, path):
    url = path if path.startswith('https://') else f'https://api.github.com/repos/{repo}/{path}'
    require(urllib.parse.urlsplit(url).netloc == 'api.github.com', 'GitHub 分页链接来源不符')
    request = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json'})
    if token := os.environ.get('GH_TOKEN'):
        request.add_unredirected_header('Authorization', 'Bearer ' + token)
    return urllib.request.build_opener(GitHubRedirect()).open(request, timeout=30)


def api_pages(repo, path):
    seen = set()
    while path:
        require(path not in seen, 'GitHub 分页链接循环')
        seen.add(path)
        with github_response(repo, path) as response:
            data = json.load(response)
            following = re.search(r'<(https://[^>]+)>;\s*rel="next"', response.headers.get('Link', ''))
        yield data
        path = following[1] if following else None


def earliest(times, edge, at):
    if edge not in times or stamp(at) < stamp(times[edge]):
        times[edge] = at


def push_times(repo, branch, prior):
    """反向读活动直到已完整查过的原行，并保留每条精确边的最早时间。"""
    ref = 'refs/heads/' + branch
    query = urllib.parse.urlencode(dict(ref=ref, direction='desc', per_page=100))
    anchor = prior['活动锚']
    times = dict(prior['首推边'])
    newest = None
    for rows in api_pages(repo, 'activity?' + query):
        require(isinstance(rows, list), 'GitHub 分支活动响应无效')
        for row in rows:
            if row.get('ref') != ref or row.get('activity_type') not in ('push', 'branch_creation'):
                continue
            at, before, after, kind = (row[k] for k in ('timestamp', 'before', 'after', 'activity_type'))
            stamp(at)
            require(OID.fullmatch(before) and OID.fullmatch(after), 'GitHub 分支活动的提交不符')
            if type(row.get('id')) is int:
                evidence = [row['id'], at, before, after, kind]
                if newest is None:
                    newest = evidence
                if evidence == anchor:
                    return {'活动锚': newest, '首推边': times}
            earliest(times, before + after, at)
    return {'活动锚': newest or anchor, '首推边': times}


def ledger(root, head):
    problems, events, previous, counts, keys = [], [], None, {}, set()
    for line in git(root, 'rev-list', '--reverse', '--parents', head).splitlines():
        oid, *parents = line.split()
        if parents != ([previous] if previous else []):
            problems.append('放行日志不是单一只追加链：' + oid[:8])
        listing = git(root, 'ls-tree', '-z', oid)
        require(re.fullmatch(r'100644 blob [0-9a-f]+\tevent\.json\x00', listing), '日志提交只能含普通 event.json')
        event = json.loads(show(root, oid, 'event.json'))
        k = event.get('key')
        require(event.get('schema') == 1 and isinstance(k, str) and k and k not in keys, '日志版本或键无效')
        keys.add(k)
        if event.get('kind') == 'probe':
            require(k.startswith('probe:') and event.get('side') in SIDES, '日志探针无效')
        else:
            require(event.get('kind') == 'release', '未知日志事件')
            record = event['record']
            day, m = record['day'], record['M']
            require(type(day) is int and day > 0 and type(m) is int and m == counts.get(day, 0) + 1
                    and k == f'release:{day}:{m}', '放行编号不连续或键不符：' + k)
            counts[day] = m
            require(sha(event['body'].encode()) == record.get('正文SHA256'), k + ' 正文摘要不符')
        events.append((oid, event))
        previous = oid
    return events, problems


def ancestor(root, older, newer):
    return bool(isinstance(older, str) and OID.fullmatch(older)
                and subprocess.run(['git', '-C', str(root), 'merge-base', '--is-ancestor', older, newer],
                                   capture_output=True).returncode == 0)


def prior_artifact(repo, run, legacy):
    oid, run_id = run['head_sha'], run['id']
    name = '核验结果-' + oid
    if not legacy:
        name += '-' + str(run['run_attempt'])
    query = urllib.parse.urlencode(dict(name=name, per_page=100))
    artifacts = [item for page in api_pages(repo, f'actions/runs/{run_id}/artifacts?{query}')
                 for item in page['artifacts'] if item['name'] == name and item['expired'] is False]
    require(len(artifacts) == 1 and type(artifacts[0]['id']) is int, '前次成功核验的结果归档缺失、过期或重复')
    limit = 6 * 1024 * 1024
    with github_response(repo, f'actions/artifacts/{artifacts[0]["id"]}/zip') as response:
        raw = response.read(limit + 1)
    require(len(raw) <= limit, '前次核验结果归档过大')
    digest = artifacts[0].get('digest')
    require(not digest or digest == 'sha256:' + sha(raw), '前次核验结果归档摘要不符')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = ['最新.json', oid + '.json']
        infos = [entry for entry in archive.infolist() if entry.filename in names]
        require(sorted(i.filename for i in infos) == sorted(names) and all(i.file_size <= limit for i in infos),
                '前次核验结果归档缺目标文件或文件过大')
        data = archive.read(names[0])
        require(data == archive.read(names[1]), '前次核验的两个结果字节不同')
    last = json.loads(data)
    require(isinstance(last, dict) and last.get('通过') is True and last.get('问题') == []
            and last.get('目标提交') == oid and last.get('运行') == str(run_id)
            and '日志头' in last and (last['日志头'] is None or OID.fullmatch(last['日志头'])),
            '前次核验结果未绑定同一真实运行或目标提交')
    return last


def verify_run_identity(run, repo, ref, workflow_id):
    require(type(run['id']) is int and type(run['run_number']) is int
            and type(run['run_attempt']) is int and run['run_attempt'] > 0
            and run['workflow_id'] == workflow_id and run['head_branch'] == ref.removeprefix('refs/heads/')
            and run['event'] == 'push' and OID.fullmatch(run['head_sha'])
            and run['head_repository']['full_name'].casefold() == repo.casefold()
            and run['path'] in (WORKFLOW, WORKFLOW + '@' + ref), 'GitHub 核验运行身份不符')


def merge_activity(current, other):
    for edge, at in other['首推边'].items():
        require(re.fullmatch(r'[0-9a-f]{80}', edge), '已核日志推送边无效')
        stamp(at)
        earliest(current['首推边'], edge, at)
    anchor = other['活动锚']
    if anchor is not None:
        require(isinstance(anchor, list) and len(anchor) == 5 and type(anchor[0]) is int
                and OID.fullmatch(anchor[2]) and OID.fullmatch(anchor[3])
                and anchor[4] in ('push', 'branch_creation') and anchor[2] + anchor[3] in other['首推边'],
                '已核日志活动锚无效')
        at = stamp(anchor[1])
        if current['活动锚'] is None or at > stamp(current['活动锚'][1]):
            current['活动锚'] = anchor


def previous_result(root, repo, rev, ref, before, current_id, current_number, current_attempt):
    branch = ref.removeprefix('refs/heads/')
    with github_response(repo, f'actions/runs/{current_id}') as response:
        active = json.load(response)
    workflow_id = active['workflow_id']
    require(active['id'] == current_id and active['run_number'] == current_number and active['head_sha'] == rev
            and active['run_attempt'] == current_attempt and type(workflow_id) is int, '本次 GitHub 核验运行身份不符')
    verify_run_identity(active, repo, ref, workflow_id)
    live_workflow = show(root, rev, WORKFLOW)
    require(live_workflow is not None, '缺本次核验工作流')
    current = (sha(live_workflow), sha(Path(__file__).read_bytes()))
    # GitHub 给带 branch/event/status 参数的查询限 1000 项。逐页读未过滤的列表，
    # 才能看到较早启动、较晚完成，以及最新重试改变结论前的成功运行。
    workflow = f'actions/workflows/{workflow_id}/runs?per_page=100'
    runs = {run['id']: run for page in api_pages(repo, workflow) for run in page['workflow_runs']
            if run['head_branch'] == branch and run['event'] == 'push' and run['run_number'] < current_number}
    runs[current_id] = active
    baseline, heads, recorded, covered = None, set(), {}, set()
    activity = {'活动锚': None, '首推边': {}}
    for run in sorted(runs.values(), key=lambda r: r['run_number'], reverse=True):
        verify_run_identity(run, repo, ref, workflow_id)
        run_id, oid = run['id'], run['head_sha']
        latest_attempt = run['run_attempt'] - int(run_id == current_id)
        for attempt in range(latest_attempt, 0, -1):
            identity = (run_id, attempt)
            if identity in covered:
                continue
            completed = run
            if attempt != run['run_attempt']:
                with github_response(repo, f'actions/runs/{run_id}/attempts/{attempt}') as response:
                    completed = json.load(response)
                verify_run_identity(completed, repo, ref, workflow_id)
                require((completed['id'], completed['run_attempt'], completed['head_sha'], completed['run_number'])
                        == (run_id, attempt, oid, run['run_number']), '前次 GitHub 核验运行尝试身份不符')
            if completed['status'] != 'completed' or completed['conclusion'] != 'success':
                continue
            boundary = rev if run_id == current_id else before or rev
            require(ancestor(root, oid, boundary), '当前分支移除了前次成功核验的 Git 历史')
            files = [show(root, oid, name) for name in (WORKFLOW, VERIFIER)]
            fingerprint = tuple(sha(data) if data is not None else None for data in files)
            require(fingerprint in (LEGACY_CHECK, PRE_T6_CHECK, PRE_DELIVERY_CLOCK_CHECK, PRE_COLD_ROUTE_CHECK, current),
                    '前次 GitHub 核验程序或工作流版本无法确认')
            legacy = fingerprint == LEGACY_CHECK
            require(not legacy or attempt == 1, '旧核验结果无法绑定重试尝试')
            last = prior_artifact(repo, completed, legacy)
            if last['日志头'] is not None:
                heads.add(last['日志头'])
            covered.add(identity)
            if legacy:
                continue
            require(last.get('核验分支') == ref and last.get('历史边已核') is True
                    and last.get('核验运行尝试') == attempt and isinstance(last.get('日志推送时间'), dict)
                    and isinstance(last.get('已承接成功运行'), list) and isinstance(last.get('日志活动前像'), dict),
                    '前次成功核验结果缺分支、运行尝试、历史链或时间记录')
            if baseline is None and ancestor(root, oid, before or rev):
                baseline = oid
            for evidence in last['已承接成功运行']:
                require(isinstance(evidence, list) and len(evidence) == 2
                        and all(type(n) is int and n > 0 for n in evidence) and tuple(evidence) != identity,
                        '已承接成功运行身份无效')
                covered.add(tuple(evidence))
            for oid_time, at in last['日志推送时间'].items():
                require(OID.fullmatch(oid_time), '已核日志提交不符')
                stamp(at)
                earliest(recorded, oid_time, at)
            merge_activity(activity, last['日志活动前像'])
    return dict(目标提交=baseline, 历史边已核=baseline is not None, 历次日志头=heads, 日志推送时间=recorded,
                日志活动前像=activity, 已承接成功运行=sorted(covered))


def github_context(repo, rev):
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        return None, None, None, None, None
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
    ref, before = event['ref'], event['before']
    require(os.environ['GITHUB_EVENT_NAME'] == 'push' and event['deleted'] is False
            and ref == os.environ['GITHUB_REF'] and ref.startswith('refs/heads/')
            and event['after'] == rev == os.environ['GITHUB_SHA']
            and event['repository']['full_name'].casefold() == repo.casefold() and OID.fullmatch(before),
            '当前 GitHub 推送事件、分支或提交不符')
    return (ref, None if before == ZERO else before, int(os.environ['RUN_ID']),
            int(os.environ['GITHUB_RUN_NUMBER']), int(os.environ['GITHUB_RUN_ATTEMPT']))


@lru_cache(maxsize=32)
def cold_tree(root, rev, scope):
    rows = git(root, 'ls-tree', '-rz', rev, '--', PREP, scope, ARCHIVE, '发送闸门/规则.json',
               PROFILE, JOURNALS, COURSE_RULES).split('\0')[:-1]
    entries = {}
    for row in rows:
        entry, name = row.split('\t', 1)
        entries[name] = entry.split()
    return entries


@lru_cache(maxsize=4096)
def original_blob(root, oid):
    return git(root, 'cat-file', 'blob', oid, binary=True)


def prep_day(name):
    path = Path(name)
    match = COURSE_DAY.fullmatch(path.parent.name)
    return int(match[1]) if match and str(path.parent.parent) == PREP else None


class ColdTree:
    """只从原 Git 树及放行日志固定的现场差异读冷读输入。"""
    def __init__(self, root, rev, draft, day, stage, overlay=None):
        self.root, self.rev, self.draft = root, rev, Path(draft)
        self.prior_receipts = {}
        self.day, self.stage = day, stage
        self.folder, self.scope = str(self.draft.parent), str(self.draft.parent.parent)
        folder_day = COURSE_DAY.search(self.draft.parent.name)
        self.folder_day = int(folder_day[1]) if folder_day else 0
        self.entries = cold_tree(root, rev, self.scope)
        self.overlay = {}
        if overlay is not None:
            require(isinstance(overlay, dict) and set(overlay) == {'基准提交', '差异字节'}
                    and overlay['基准提交'] == rev and isinstance(overlay['差异字节'], dict), '冷读前像基准或格式不符')
            for name, raw in overlay['差异字节'].items():
                file = Path(name)
                require(file.as_posix() == name and '..' not in file.parts and self.relevant(name),
                        '冷读前像含范围外文件：' + name)
                self.overlay[name] = None if raw is None else base64.b64decode(raw, validate=True)
        self.names = sorted((self.entries.keys() | self.overlay.keys()) - {n for n in self.overlay if self.overlay[n] is None})

    def receipt(self, name):
        p = Path(name)
        if not COLD_FILE.fullmatch(p.name):
            return False
        if self.stage:
            return name.startswith((self.scope + '/', ARCHIVE + '/'))
        return str(p.parent) == self.folder and p.name.startswith(self.draft.stem + '.冷读-')

    def relevant(self, name):
        p = Path(name)
        day = prep_day(name)
        return (p == self.draft or self.receipt(name) or str(p.parent) == self.folder and
                (p.suffix == '.md' or COLD_FILE.fullmatch(p.name))
                or day is not None and (p.suffix == '.md' and day <= self.day
                                        or self.stage and p.name == '备课来源.json'))

    def read(self, name):
        if name in self.overlay:
            return self.overlay[name]
        entry = self.entries.get(name)
        if entry is None:
            return None
        mode, kind, oid = entry
        require(kind == 'blob' and mode in ('100644', '100755'), '冷读输入须为 Git 普通文件：' + name)
        return original_blob(self.root, oid)

    def own_receipts(self):
        for name in self.names:
            p = Path(name)
            if str(p.parent) == self.folder and COLD_FILE.fullmatch(p.name) and p.name.startswith(self.draft.stem + '.冷读-'):
                raw = self.read(name)
                rv = json.loads(raw)
                require(isinstance(rv, dict), '冷读原回执须为对象：' + name)
                yield name, raw, rv

    def archived_days(self):
        days = {}
        for name in self.names:
            if Path(name).name != '备课来源.json' or (day := prep_day(name)) is None:
                continue
            source = json.loads(self.read(name))
            if str(source.get('day')) != str(day):
                continue
            for row in source.get('items', []):
                if row.get('stage') == self.stage:
                    days.setdefault((row['file'], row['draft']), set()).add(str(day))
        return days

    def attributed_receipts(self):
        origin = None
        for name in self.names:
            if not self.receipt(name):
                continue
            try:
                raw = self.read(name)
                rv = json.loads(raw)
            except (UnicodeError, ValueError):
                continue
            if not isinstance(rv, dict) or rv.get('阶段', '') != self.stage:
                continue
            day = str(rv.get('天', ''))
            if not day:
                if (self.stage, rv.get('草稿SHA256'), rv.get('冷读包SHA256')) == PILOT:
                    day = '1'
                else:
                    if origin is None:
                        origin = self.archived_days()
                    possibilities = origin.get((Path(name).name.split('.冷读-', 1)[0] + '.md', rv.get('草稿SHA256')), set())
                    if len(possibilities) == 1:
                        day, = possibilities
            if day:
                yield (name, raw), day

    def receipt_history(self):
        rows = dict(git_cold_receipts(self.root, self.rev, str(self.draft), self.day, self.stage))
        rows.update(self.prior_receipts)
        # 先按原件出现时的来源定日。现场改来源或移动同一份原件不能给它换天。
        assigned = {raw: day for (_, raw), day in rows.items()}
        for (name, raw), day in self.attributed_receipts():
            rows[name, raw] = assigned.get(raw, day)
        return rows

    def receipts(self):
        seen = set()
        for (name, raw), day in self.receipt_history().items():
            if day == str(self.day) and self.receipt(name) and raw not in seen:
                rv = json.loads(raw)
                if rv.get('阶段', '') == self.stage:
                    seen.add(raw)
                    yield rv


@lru_cache(maxsize=128)
def git_cold_receipts(root, rev, draft, day, stage):
    # 沿可达父边读改过回执或归属来源的原树，保留已删和原路径被复用的字节。
    tree = ColdTree(root, rev, draft, day, stage)
    scope = tree.scope if stage else tree.folder
    specs = [f':(glob){scope}/**/*.冷读-*.json']
    if stage:
        specs.extend([f':(glob){ARCHIVE}/**/*.冷读-*.json', f':(glob){PREP}/第*天/备课来源.json'])
    revisions = git(root, 'log', '--full-history', '--reverse', '--topo-order', '--format=%H',
                    rev, '--', *specs).splitlines()
    rows, assigned = {}, {}
    for commit in revisions:
        historical = ColdTree(root, commit, draft, day, stage)
        for (name, raw), assigned_day in historical.attributed_receipts():
            rows[name, raw] = assigned.setdefault(raw, assigned_day)
    return rows


def cold_draft(tree, name):
    raw = tree.read(name)
    require(raw is not None, '缺冷读原稿：' + name)
    text = raw.decode()
    header_text, marker, body = text[4:].partition('\n---\n')
    require(text.startswith('---\n') and marker and header_text, '冷读原稿教师头不符：' + name)
    header = {}
    for line in header_text.split('\n'):
        if line.strip():
            match = re.fullmatch(r'([^：:]+)[：:](.*)', line)
            require(match is not None, '冷读原稿教师头字段不符：' + name)
            header[match[1].strip()] = match[2].strip()
    return header, body, sha(raw)


@lru_cache(maxsize=256)
def pre_t6(root, rev):
    return ancestor(root, rev, PRE_T6)


# 这份真实日结在 22:31 的叙述中记录了 22:33 的学生原话。
R13_JOURNAL_SHA = '02b2c1082942a448878983dc379327854f4f8b693c24bd72f1b21278d7180e80'


def journal_confirms(raw, quote, historic_r13, name):
    if not raw:
        return False
    if historic_r13 and hashlib.sha256(raw).hexdigest() == R13_JOURNAL_SHA:
        return True
    # 历史简式原件整页只记学生事件；常规日结只从日标题下直属的“学生原话”栏取证。
    event = re.compile(r'(?:[01]\d|2[0-3]):[0-5]\d 学生(?:同意；)?自述“[^“”\n]+”')
    lines = raw.decode('utf-8-sig').splitlines()
    def reports(rows):
        words = [re.sub(r'^[-*+] ', '', line) for line in rows if line.strip()]
        return quote in words and all(event.fullmatch(word) for word in words)

    if reports(lines):
        return True
    section, in_day, entries = False, False, []
    date = re.search(r'/第(\d+)天-(\d{4}-\d\d-\d\d)\.md$', name)
    fence = ''
    comment = False
    for line in lines:
        if comment:
            comment = '-->' not in line
            continue
        if '<!--' in line:
            comment = '-->' not in line.split('<!--', 1)[1]
            continue
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = ''
            continue
        if marker:
            fence = marker[1]
            continue
        # HTML 注释或原文区块可跨行覆盖标题，不能从中取证。
        if re.match(r'^ {0,3}<(?:pre|script|style|textarea|blockquote)(?:\s|>)', line, re.I):
            return False
        heading = re.fullmatch(r'(#{1,6})\s+(.+?)\s*', line)
        if heading:
            if len(heading[1]) == 1:
                title = re.fullmatch(r'第(\d+)天\s+(\d{4}-\d\d-\d\d)\s+学习情况(?:（日结分析(?:[，、](?:GPT|Claude)端)?）)?', heading[2])
                in_day = bool(date and title and int(title[1]) == int(date[1]) and title[2] == date[2])
            section = in_day and heading[1] == '##' and heading[2] == '学生原话'
        elif section:
            entries.append(line)
    return reports(entries) and sum(quote in line for line in lines) == 1


def historical_forgotten_terms(tree, glossary, prior=None):
    # 从原放行基准的 Git 普通文件复核；只接纳学生自述栏与当日日结共同支持的词名。
    available = {}
    for name in tree.names:
        date = re.fullmatch(JOURNALS + r'/第(\d+)天-(\d{4}-\d\d-\d\d)\.md', name)
        if date:
            available.setdefault(date[2], []).append((int(date[1]), name))
    profile = json.loads(tree.read(PROFILE) or b'{}')
    prior_reports = json.loads((saved_cold_blob(tree.root, prior, PROFILE) if prior else None) or b'{}').get('selfReported', [])
    source_fields = ('id', 'evidenceStatus', 'barrier')
    prior_ids = {tuple(report.get(k) for k in source_fields) for report in prior_reports}
    found = set()
    for card in profile.get('selfReported', []):
        when = re.fullmatch(r'用户(\d{4}-\d\d-\d\d) ((?:[01]\d|2[0-3]):[0-5]\d)自述，待任务验证', card.get('evidenceStatus', ''))
        if not when or not re.fullmatch(r'R\d+', card.get('id', '')):
            continue
        candidates = available.get(when[1], [])
        if len(candidates) != 1:
            continue
        source_day, name = candidates[0]
        if not 1 <= source_day <= tree.day:
            continue
        if source_day == tree.day:
            before_draft = prior and tuple(card.get(k) for k in source_fields) in prior_ids
            restarted = False
            if tree.day == 1 and (when[1], when[2]) < ('2026-11-18', '05:27'):
                policy = json.loads(tree.read(COURSE_RULES) or b'{}').get('currentUserDayAndDailyImprovement20261116', {})
                restarted = policy.get('day1Restart20261118', '').startswith(
                    '第1天重启（用户原话：“我打算重启第一天，从开场白开始重新教我”，2026-11-18 05:27）')
            if not before_draft and not restarted:
                continue
        statement = card.get('barrier', '')
        direct = re.fullmatch(r'(?:我)?(?:有时|曾经)?(?:忘记了?|忘了|想不起)(.+?)(?:的意思)?', statement)
        if direct and direct[1] in {*glossary, '求导公式'}:
            label = direct[1]
            quote = f'{when[2]} 学生自述“{statement}”'
        elif (card['id'], when[1], when[2], statement) == (
                'R13', '2026-11-11', '22:33', '会求导，但有时忘记求导公式或求错'):
            label = '求导公式'
            quote = '22:33 学生同意；自述“会求导，有时忘记公式或求错”'
        else:
            continue
        historic_r13 = card['id'] == 'R13' and label == '求导公式' and not direct
        if (journal_confirms(tree.read(name), quote, historic_r13, name)
                and (source_day < tree.day or restarted or journal_confirms(saved_cold_blob(tree.root, prior, name), quote, historic_r13, name))):
            found.add(label)
    return sorted(found)



@lru_cache(maxsize=512)
def before_live_draft(root, rev, name):
    """时间顺序取自 Git 父边。稿与证据一同首存、多处独立首存均不能证明证据更早。"""
    born = git(root, '--literal-pathspecs', 'log', '--full-history', '--no-renames',
               '--diff-filter=A', '--format=%H', rev, '--', name).splitlines()
    if len(born) == 1:
        edge = git(root, 'rev-list', '-1', '--parents', born[0]).split()
        if len(edge) == 2:
            return edge[1]
    return None


@lru_cache(maxsize=512)
def saved_cold_blob(root, rev, name):
    entry = git(root, '--literal-pathspecs', 'ls-tree', '-z', rev, '--', name)
    metadata, _, found = entry.removesuffix('\0').partition('\t')
    fields = metadata.split()
    if found == name and len(fields) == 3 and fields[:2] in (['100644', 'blob'], ['100755', 'blob']):
        return original_blob(root, fields[2])
    return None


@lru_cache(maxsize=128)
def delivered_cold_context(root, prior, day):
    confirmed = []
    for n, session in saved_sessions(root, prior).items():
        if n < 1 or n > day:
            continue
        receipts = saved_receipts(session)
        for row in session['releases']:
            number = row['M']
            ack, _ = receipts[f'release:{n}:{number}']
            path = row.get('草稿', '')
            if (not path.startswith((draft_folder(n, True) + '/', draft_folder(n, False) + '/'))
                    or not path.endswith('.md') or '..' in Path(path).parts or row.get('day') != n
                    or ack.get('delivered') is not True or ack.get('noUnapprovedEvents') is not True):
                continue
            source = saved_cold_blob(root, prior, path)
            version = prior
            if source is None or sha(source) != row['草稿SHA256']:
                for version in git(root, '--literal-pathspecs', 'log', '--full-history', '--format=%H',
                                   prior, '--', path).splitlines():
                    source = saved_cold_blob(root, version, path)
                    if source is not None and sha(source) == row['草稿SHA256']:
                        break
            if source is None or sha(source) != row['草稿SHA256']:
                continue
            tree = ColdTree(root, version, path, n, row.get('阶段', ''))
            header, body, _ = cold_draft(tree, path)
            wire = dict(text=body + f'\n\n✅ 第{n}天·第{number}条', attachments=ack.get('displayedAttachments'))
            if (header.get('阶段', '') == row.get('阶段', '') and sha(body.encode()) == row['正文SHA256']
                    and isinstance(wire['attachments'], list) and sha(encoded(wire)) == ack['payloadSHA256']):
                confirmed.append((n, number, path, row['草稿SHA256'], header.get('阶段', ''), header.get('类型'), body))
    return sorted(confirmed)


R11_ROUTE_FIELD = '条件补桥路线'
R11_ROUTE_TITLE = '本包路线'
R11_ROUTE_REQUIREMENT = (
    '这是按登记推演的阅读路线。只有前文列出的材料可用于当前判读。'
    '同题补桥属于原冻结稿上的复做，即便原规范答案未展示，也已经读题并有首次稿。'
    '如有“条件补桥路线”，逐条另写同一组正文原句的逐句、最早断点、必须改、可改、结论，'
    '用相同路线名称放进回执的“条件补桥路线”对象。任何一路的必须改未清都不得通过。')
R11_MAIN_CLOSING = '本段接手原稿已冻结；同一条核答与规范答卷确已实收，学生本次说“继续”后才发。'
R11_BRIDGE = '接手原稿已冻结，确认真实断点并完成付费定位后才进入补桥。当前讲解使用示范题。'
R11_LOCAL_CHECK = '补桥后撤下示范和新增提示，单发同一道原净题复做；本次新稿另行提交并冻结，全部输出核答后才发。'
R11_LOCAL_RETURN = R11_LOCAL_CHECK + ' 本条框架用于随本次新稿核答衔接回原目标。'


def depth_cold_specs(register):
    """首日两条补救用核答宿主锚定，取原课序和分支动作的登记身份。"""
    stages = {s['stageId']: s for a in register.get('activities', []) for s in a['stages']}
    specs = []
    for raw in register.get('R11DepthRecoverySpecs', []):
        if raw.get('taskId') not in ('R11-DEPTH-B2', 'R11-DEPTH-B3'):
            continue
        write = raw['originalWriteStageId']
        teach, = (p['stageId'] for p in stages[write]['prerequisites'])
        actions = {a['actionId']: a['materialId'] for a in raw['actions']}
        label = raw['taskId'].removeprefix('R11-DEPTH-')
        specs.append((label, (teach, write, raw['originStageId']), actions, raw['beforeEventId']))
    return specs


def depth_cold_context(rows, day, stage, specs):
    """先按主线阶段和补救动作拆路；登记顺序只用于同一动作内的分块。"""
    current = next((spec for spec in specs if stage in spec[1]), None) if day == 1 else None
    if current is None:
        return {}

    def row_order(row):
        _, _, _, kind, _, _ = row
        if kind == '小结':
            return 2
        if kind == '规范答卷':
            return 1
        return 0

    _, (_, _, current_origin), current_actions, _ = current
    own = {mid: action for action, mid in current_actions.items()}
    conditional_ids = {mid for spec in specs for mid in spec[2].values()}
    targets = [row for row in rows if row[0] == day and row[2] == stage]
    result = {}
    for target in targets:
        action = own.get(target[4])
        label = current[0]
        # 主线讲解的前文仍由正常先修词汇补充；桥内关联的是同一题原讲解及本次桥，不是同阶段稿件集合。
        previous_routes = [('', [])]
        for prior_label, prior_stages, prior_actions, next_stage in specs:
            if next_stage not in current[1]:
                continue
            prior_main = [row for row in rows if row[0] == day and row[2] in prior_stages
                          and row[4] not in conditional_ids and row[3] in ('讲解', '规范答卷', '小结', '同型框架')]
            prior_main.sort(key=row_order)
            prior_branch = [row for row in rows if row[0] == day and row[4] in
                            {prior_actions[k] for k in ('bridge', 'write', 'check', 'return')}]
            prior_lessons = [row for row in prior_main if row[3] == '讲解']
            previous_routes = [
                (f'（{prior_label}直接回主线）', prior_main),
                (f'（{prior_label}补桥，桥前未实收原答卷）', prior_lessons + prior_branch),
                (f'（{prior_label}补桥，桥前已实收原答卷）', prior_main + prior_branch),
            ]

        if action:
            main_lessons = [row for row in rows if row[0] == day and row[2] == current[1][0]
                            and row[3] == '讲解' and row[4] not in conditional_ids]
            first_answer = [row for row in rows if row[0] == day and row[2] == current_origin
                            and row[3] in ('规范答卷', '同型框架') and row[4] not in conditional_ids]
            prior_branch = [row for row in rows if row[0] == day and row[4] in own and row[1] < target[1]]
            timing = {'check': R11_LOCAL_CHECK, 'return': R11_LOCAL_RETURN}.get(action, R11_BRIDGE)
            current_routes = [
                (f'{label}补桥，未实收原答卷', main_lessons + prior_branch, timing),
                (f'{label}补桥，已实收原答卷', main_lessons + first_answer + prior_branch, timing),
            ]
        else:
            before = [row for row in targets if row[4] not in conditional_ids and row[1] < target[1]]
            timing = None
            if target[3] == '小结':
                before += [row for row in rows if row[0] == day and row[2] == current_origin
                           and row[3] in ('规范答卷', '同型框架') and row[4] not in conditional_ids]
                next_main = '接下来的主线是三商品讲解。' if label == 'B2' else '接下来的主线是三商品真题。'
                timing = R11_MAIN_CLOSING + next_main + '实际发现适用断点时，先按已登记条件补桥，再回主线。'
            current_routes = [(f'{label}主线', before, timing)]

        paths = {}
        for prior_name, prior in previous_routes:
            for title, before, timing in current_routes:
                paths[title + prior_name] = ([(row[3], row[5]) for row in prior + before], timing)
        result[target[1]] = paths
    return result


def depth_cold_packet(content, paths, terms, established, *, exclude_preview=False):
    if not paths:
        return
    projected = {}
    for name, (messages, timing) in paths.items():
        shown = [body for _, body in messages]
        known = '\n'.join([established, *(body for kind, body in messages
                                         if not exclude_preview or kind not in PREVIEW_MESSAGE_TYPES)])
        projected[name] = {
            '学生此前读过的本段各条': '\n\n——（下一条）——\n\n'.join(shown),
            '学生已学': sorted(t for t in terms if t in known),
            '发送时点': timing or content['发送时点'],
        }
    main = next(iter(projected))
    content.update(projected.pop(main))
    content[R11_ROUTE_TITLE] = main
    if projected:
        content[R11_ROUTE_FIELD] = projected
    content['作答要求'] += R11_ROUTE_REQUIREMENT


def prepared_context(tree, with_routes=False, with_depth=False, exclude_preview=False):
    # 从原规则树的阶段依赖独立追溯；工作树差异只能给出当次备课原件。
    raw = saved_cold_blob(tree.root, tree.rev, REGISTRY)
    register = json.loads(raw or b'{}')
    edges = {s['stageId']: s.get('prerequisites', []) for activity in register.get('activities', [])
             for s in activity['stages']}
    todo, route = [tree.stage], set()
    while todo:
        sid = todo.pop()
        if sid not in route:
            route.add(sid)
            todo.extend(p['stageId'] for p in edges.get(sid, []))
    route.discard(tree.stage)
    plan, depth_rows = [], []
    specs = depth_cold_specs(register) if with_depth else []
    depth_stages = {sid for _, stages, _, _ in specs for sid in stages}
    first_name, restart_piece = None, None
    for n in range(1, tree.day + 1):
        source = draft_folder(n, True) + '/备课来源.json'
        data = tree.read(source)
        if data is None:
            continue
        index = json.loads(data)
        if index.get('day') != n:
            continue
        for item in index.get('items', []):
            name = item['file']
            if (item.get('stage') not in route and item.get('stage') not in (tree.stage, '开场')
                    and not (tree.day == n == 1 and tree.stage in depth_stages and item.get('stage') in depth_stages)
                    or Path(name).name != name or not name.endswith('.md')):
                continue
            path = str(Path(source).with_name(name))
            data = tree.read(path)
            if data is None or sha(data) != item.get('draft'):
                continue
            hdr, message, _ = cold_draft(tree, path)
            sid = hdr.get('阶段', '')
            if sid != item.get('stage') or int(hdr.get('天') or n) != n:
                continue
            kind = hdr.get('类型')
            if tree.day == n == 1 and tree.stage in depth_stages and sid in depth_stages:
                mid = hdr.get('来源', '').partition('｜')[0].removeprefix('材料 ')
                if mid != item.get('material') or not mid.startswith(('R5-FIRST:', 'R11:DEPTH:')):
                    continue
                depth_rows.append((n, name, sid, kind, mid, message))
            row = (n, name, sid, kind, message)
            if with_routes and n == 1 and kind == '讲解':
                if hdr.get('来源') == A1_RESTART_SOURCE:
                    restart_piece = row
                    continue
                if hdr.get('来源') == A1_FIRST_HANDOFF:
                    first_name = name
            plan.append(row)

    def contexts(rows):
        earlier, segment_terms, segment, result = [], [], [], {}
        for n, name, sid, kind, message in rows:
            if n == tree.day and sid == tree.stage:
                result[name] = ('\n'.join(earlier + segment_terms), '\n\n——（下一条）——\n\n'.join(segment))
                segment.append(message)
                if not exclude_preview or kind not in PREVIEW_MESSAGE_TYPES:
                    segment_terms.append(message)
            elif sid in route and kind == '讲解' or not exclude_preview and n == tree.day and sid == kind == '开场':
                earlier.append(message)
        return result

    alternate = {}
    if first_name and restart_piece:
        alternate = contexts(restart_piece if row[:2] == (1, first_name) else row for row in plan)
    depths = depth_cold_context(depth_rows, tree.day, tree.stage, specs)
    base = '\n'.join(message for n, _, sid, kind, message in plan if sid not in depth_stages
                     and (sid in route and kind == '讲解'
                          or not exclude_preview and n == tree.day and sid == kind == '开场')) if depths else ''
    return contexts(plan), alternate, depths, base


def cold_content(tree, target):
    draft = tree.draft.name
    cohort = {draft: target}
    for name in tree.names:
        p = Path(name)
        if (p.name == draft or p.suffix != '.md' or str(p.parent) != tree.folder
                or not tree.stage and p.name >= draft):
            continue
        row = cold_draft(tree, name)
        if row[0].get('阶段', '') == tree.stage and int(row[0].get('天') or tree.folder_day) == tree.day:
            cohort[p.name] = row
    earlier, same_day = [], []
    last = max(cohort)
    modern = not pre_t6(tree.root, tree.rev)
    prepared = prep_day(str(tree.draft)) is not None
    for name in tree.names if not modern else ():
        p = Path(name)
        day = prep_day(name)
        if day is not None and p.suffix == '.md' and (day < tree.day or day == tree.day and p.name < last):
            text = cold_draft(tree, name)[1]
            if day < tree.day:
                earlier.append(text)
            else:
                same_day.append((p.name, text))
    terms = json.loads(tree.read('发送闸门/规则.json'))['术语表']
    forgotten = historical_forgotten_terms(tree, terms) if modern else []
    # 以原规则提交中的程序标记选协议，现场差异和回执里的自报字段不能改写历史。
    protocol = saved_cold_blob(tree.root, tree.rev, '发送闸门/冷读.py') or b''
    with_routes = prepared and modern and b'\nA1_COLD_ROUTES = 1\n' in protocol
    with_depth = prepared and modern and b'\nR11_DEPTH_COLD_ROUTES = 1\n' in protocol
    exclude_preview = modern and b'\nOPENING_PREVIEW_TERMS = 1\n' in protocol
    planned, restarted, depth_routes, depth_base = (
        prepared_context(tree, with_routes, with_depth, exclude_preview) if prepared and modern else ({}, {}, {}, ''))
    packets, preceding = {}, []
    for name, (header, body, digest) in sorted(cohort.items()):
        if tree.stage or name == draft:
            learned_from = earlier + [text for p, text in same_day if p < name]
            known_forgotten = forgotten
            if modern and prepared:
                restart_only = name not in planned and name in restarted
                seen, previous = (restarted if restart_only else planned).get(name, ('', ''))
            elif modern:
                path = tree.folder + '/' + name
                confirmed = delivered_cold_context(tree.root, tree.rev, tree.day)
                earlier_live, same_stage = [], []
                for n, number, sent, fingerprint, sid, kind, message in confirmed:
                    if n == tree.day and sent == path and fingerprint == digest:
                        break
                    if not exclude_preview or kind not in PREVIEW_MESSAGE_TYPES:
                        earlier_live.append(message)
                    if n == tree.day and tree.stage and sid == tree.stage:
                        same_stage.append(message)
                seen = '\n'.join(earlier_live)
                previous = '\n\n——（下一条）——\n\n'.join(same_stage)
                prior = before_live_draft(tree.root, tree.rev, path)
                if prior:
                    known_forgotten = historical_forgotten_terms(tree, terms, prior)
            else:
                seen = '\n'.join(learned_from)
                previous = '\n\n——（下一条）——\n\n'.join(preceding) if preceding else (learned_from[-1] if learned_from else '')
            typ = header.get('类型', '')
            packets[name] = {'学生此前读过的本段各条': previous, '发送时点': SEND_TIME.get(typ, '按课堂顺序发送'),
                             '草稿': name, '草稿SHA256': digest, '类型': typ, '天': str(tree.day), '阶段': tree.stage,
                             '正文': body, '学生已学': sorted(t for t in terms if t in seen),
                             '学生原话': [header['学生原话']] if '学生原话' in header else [], '作答要求': COLD_REQUEST}
            if modern:
                packets[name].update(忘过的词=known_forgotten, 作答要求=T6_REQUEST)
            if with_routes and restart_only:
                packets[name]['发送时点'] = RESTART_BODY_TIME
            elif with_routes and name in restarted:
                alt_seen, alt_previous = restarted[name]
                variant = {'学生此前读过的本段各条': alt_previous,
                           '学生已学': sorted(t for t in terms if t in alt_seen),
                           '发送时点': RESTART_SUMMARY_TIME if typ == '小结' and alt_previous != previous
                           else packets[name]['发送时点']}
                if any(packets[name][key] != value for key, value in variant.items()):
                    packets[name][RESTART_ROUTE_FIELD] = variant
                    packets[name]['作答要求'] += ROUTE_REQUIREMENT
            depth_cold_packet(packets[name], depth_routes.get(name), terms, depth_base,
                             exclude_preview=exclude_preview)
        preceding.append(body)
    return packets


def cold_round(receipt):
    mark = receipt.get('冷读轮')
    if mark is None:
        return None
    require(isinstance(mark, dict), '冷读轮字段无效')
    keys = ('阶段草稿SHA256', '前轮名单SHA256') if '前轮名单SHA256' in mark else ('阶段草稿SHA256',)
    require(set(mark) == {'序号', *keys} and type(mark['序号']) is int and mark['序号'] > 0
            and all(isinstance(mark[k], str) and HEX.fullmatch(mark[k]) for k in keys), '冷读轮字段无效')
    return (mark['序号'], *(mark[k] for k in keys))


def cold_packet(tree, target):
    packets = cold_content(tree, target)
    stage_sha = sha(encoded(packets))
    retained = [(cold_round(rv), rv) for rv in tree.receipts()]
    numbers = {mark[0] for mark, _ in retained if mark}
    last = max(numbers, default=0)
    require(last == len(numbers), '冷读轮序号不连续')
    active = {mark for mark, _ in retained if mark and mark[0] == last}
    require(len(active) == 1, '本阶段缺唯一的当前冷读轮')
    mark, = active
    previous = sorted({key(rv.get(k)) for old, rv in retained if old != mark for k in ('冷读者', '冷读会话')} - {''})
    require(mark == (last, stage_sha, sha(encoded(previous))), '本阶段当前冷读轮与实际整段草稿、先修或前轮名单不符')
    prior_marks = {prior for prior, _ in retained if prior and prior[0] == last - 1}
    if len(prior_marks) == 1:
        prior, = prior_marks
        older_names = sorted({key(rv.get(k)) for old, rv in retained if old not in (prior, mark)
                              for k in ('冷读者', '冷读会话')} - {''})
        require(prior[1:] != (stage_sha, sha(encoded(older_names))), '冷读轮在整段与原前轮名单不变时虚增')
    stamp = dict(序号=last, 阶段草稿SHA256=stage_sha, 前轮名单SHA256=mark[2])
    return dict(packets[tree.draft.name], 冷读轮=stamp, 前轮冷读者=previous)


def clause_matches(quote, body):
    bounds = set('。！？；，、：\n）)】]# ')
    offset = body.find(quote)
    while offset >= 0:
        end = offset + len(quote)
        if (offset == 0 or body[offset - 1] in bounds) and (end == len(body) or quote[-1] in '。！？；，：）)】' or body[end] in bounds):
            return True
        offset = body.find(quote, offset + 1)
    return False


def cold_readings(receipt, body):
    readings = {}
    lines = receipt.get('逐句')
    for line in lines if isinstance(lines, list) else []:
        if not isinstance(line, dict):
            continue
        quote, state = line.get('原句'), line.get('学生此时')
        if not isinstance(quote, str) or not isinstance(state, str):
            continue
        source = COLD_PUNCT.sub('', quote)
        reading = COLD_PUNCT.sub('', state)
        if len(source) >= 6 and len(reading) >= 6 and clause_matches(quote.strip(), body):
            readings.setdefault(source, reading)
    return readings


def checked_cold(tree, record, taken, binding, *, legacy=False):
    draft = str(tree.draft)
    header, body, digest = cold_draft(tree, draft)
    require(digest == record['草稿SHA256'] and sha(body.encode()) == record['正文SHA256']
            and int(header.get('天') or tree.folder_day) == tree.day and header.get('阶段', '') == tree.stage
            and header.get('类型') == record['类型'], '冷读原稿与条目的日号、阶段、类型或摘要不符：' + draft)
    packet = None if legacy else cold_packet(tree, (header, body, digest))
    stamp = packet['冷读轮'] if packet else None
    matches = [(name, raw, rv) for name, raw, rv in tree.own_receipts()
               if rv.get('草稿SHA256') == digest and rv.get('冷读轮') == stamp]
    require(len(matches) == 1, '当前稿和冷读轮须恰有一份冷读回执：' + draft)
    name, raw, rv = matches[0]
    digest = rv.get('冷读包SHA256')
    require(isinstance(digest, str) and HEX.fullmatch(digest), '冷读包摘要不符：' + draft)
    if packet:
        require(binding == dict(file=name, sha256=sha(raw), 冷读包SHA256=sha(encoded(packet)), 冷读轮=stamp)
                and digest == binding['冷读包SHA256'], '冷读原件、条目绑定或重建包摘要不符：' + draft)
    readings = cold_readings(rv, body)
    require(len(readings) >= 3, '冷读缺逐句正文原句：' + draft)
    taken = taken | {key(header.get(k)) for k in ('写稿人', '写稿会话')}
    if '最早断点' in rv or packet and '忘过的词' in packet:
        require(rv.get('最早断点') == '', '通过的冷读回执须明确最早断点为空：' + draft)
    if packet:
        taken.update(packet['前轮冷读者'])
    reader, run = key(rv.get('冷读者')), key(rv.get('冷读会话'))
    require(reader and run and not {reader, run} & taken and rv.get('必须改') == [] and rv.get('结论') == '过'
            and rv.get('天') == str(tree.day) and rv.get('阶段') == tree.stage,
            '冷读身份、日期、阶段或结论不符：' + draft)
    if packet and RESTART_ROUTE_FIELD in packet:
        require(isinstance(rv.get('可改'), list), '首学路线须填写可改列表：' + draft)
        alternate = rv.get(RESTART_ROUTE_FIELD)
        require(isinstance(alternate, dict) and isinstance(alternate.get('可改'), list)
                and alternate.get('最早断点') == '' and alternate.get('必须改') == [] and alternate.get('结论') == '过',
                '已核答后重启路线缺完整独立冷读通过判读：' + draft)
        other_readings = cold_readings(alternate, body)
        require(other_readings.keys() == readings.keys()
                and all(other_readings[k] != v for k, v in readings.items()),
                '首学和重启须各自判读同一组正文原句：' + draft)

    if packet and R11_ROUTE_TITLE in packet:
        variants = packet.get(R11_ROUTE_FIELD, {})
        alternatives = rv.get(R11_ROUTE_FIELD, {})
        require(isinstance(rv.get('可改'), list) and isinstance(alternatives, dict)
                and alternatives.keys() == variants.keys(), '条件补桥须完整填写包内各路线的独立判读')
        for alternate in alternatives.values():
            require(isinstance(alternate, dict) and isinstance(alternate.get('可改'), list)
                    and alternate.get('最早断点') == '' and alternate.get('必须改') == [] and alternate.get('结论') == '过',
                    '条件补桥路线缺完整独立冷读通过判读：' + draft)
            other = cold_readings(alternate, body)
            require(other.keys() == readings.keys() and other != readings,
                    '条件补桥路线须独立判读同一组正文原句并写出阅读依据：' + draft)


def checked_reviews(root, rev, record, hosts):
    draft = record.get('草稿') or ''
    typ = record['类型']
    rows = record.get('审查') or []
    count = 2 if draft.startswith('发送闸门/备课/') or typ in ('核答反馈', '小结') else int(typ not in ('事务', '接手报告', '纯判定'))
    require(len(rows) == count, '放行所需审单数量不符')
    taken, reviewers = set(), set()
    for row in rows:
        data = show(root, rev, row['file'])
        require(data is not None and sha(data) == row['sha256'], '审单缺失或字节不符：' + row['file'])
        rv = json.loads(data)
        author, reviewer = key(rv.get('写稿人')), key(rv.get('审查者'))
        require(rv.get('结论') == '通过' and rv.get('草稿SHA256') == record['草稿SHA256'], '审单未通过或稿件不符')
        require(author and reviewer and reviewer != author and reviewer not in reviewers, '审查身份缺失或重复')
        reviewers.add(reviewer)
        taken.update(key(rv.get(k)) for k in ('写稿人', '写稿会话', '审查者', '审查会话', '宿主审查号'))
        taken.update(key(row.get(k)) for k in ('principal', 'runId'))
        rid = rv.get('宿主审查号') or ''
        if rid.startswith('local-rv-'):
            issued = hosts.get((rv.get('审查端'), '本地输入服务.sqlite3'), {}).get('review_number', {})
            binding = issued.get((rid,))
            require(binding and binding['used'] == sha(encoded(rv)) and binding['draft'] == draft
                    and key(binding['reviewer']) == reviewer and key(binding['author']) == author
                    and binding['model'] == rv.get('模型') and binding['effort'] == rv.get('强度')
                    and row.get('runId') == rid, '本地审查号与原审单不符：' + rid)
    return taken


def draft_folder(day, sealed):
    return f'{PREP if sealed else DRAFTS}/第{day:02d}天'


def checked_draft_path(name, day, sealed):
    folder = draft_folder(day, sealed)
    require(isinstance(name, str) and name.startswith(folder + '/') and Path(name).as_posix() == name
            and '..' not in Path(name).parts and (not sealed or re.fullmatch(re.escape(folder) + r'/[^/]+\.md', name)),
            '冷读条目草稿路径与日号或放行方式不符')


def seal_path(day):
    return draft_folder(day, True) + '/封存清单.json'


@lru_cache(maxsize=64)
def read_seal(root, rev, day):
    path = seal_path(day)
    data = ColdTree(root, rev, path, day, '').read(path)
    require(data is not None, '缺放行所指的原封存清单')
    seal = json.loads(data)
    require(seal.get('day') == day and isinstance(seal.get('items'), list) and seal['items'], '封存清单日号或条目无效')
    drafts = set()
    for index, item in enumerate(seal['items'], 1):
        require(type(item['序号']) is int and item['序号'] == index and item['草稿'] not in drafts,
                '封存条目序号或稿件重复、错置')
        checked_draft_path(item['草稿'], day, True)
        drafts.add(item['草稿'])
    return sha(data), seal


@lru_cache(maxsize=32)
def cold_save_origins(root, rev, day):
    path = SESSIONS + f'第{day:02d}天.json'

    @lru_cache(maxsize=128)
    def rows(commit):
        raw = show(root, commit, path)
        return json.loads(raw)['releases'] if raw is not None else []

    origins = {}
    for commit in git(root, 'log', '--full-history', '--topo-order', '--reverse',
                      '--format=%H', rev, '--', path).splitlines():
        releases = rows(commit)
        inherited = 0
        for parent in git(root, 'rev-list', '-n', '1', '--parents', commit).split()[1:]:
            prior = rows(parent)
            require(releases[:len(prior)] == prior, '放行首存链有删除或改写')
            inherited = max(inherited, len(prior))
        for number in range(inherited + 1, len(releases) + 1):
            require(number not in origins, '同一放行存在多个独立首存提交')
            origins[number] = commit
    # 合并可能与带入条目的父树完全相同，按路径简化的 Git 历史会省去这种合并。
    joins = {}
    for line in git(root, 'rev-list', '--merges', '--parents', rev).splitlines():
        merge, *parents = line.split()
        count = len(rows(merge))
        if not count:
            continue
        counts = [len(rows(parent)) for parent in parents]
        for n in range(min(counts) + 1, max(counts) + 1):
            joins.setdefault(n, set()).update(parent for parent, total in zip(parents, counts) if total < n)
    return [(origins[n], joins.get(n, set())) for n in range(1, len(rows(rev)) + 1)]


@lru_cache(maxsize=256)
def legacy_commit(root, rev):
    # 只有实际 T9 之前的祖先实物可走旧协议。以后引用一个旧规则头不构成历史旧放行。
    return rev != T9 and ancestor(root, rev, T9)


def check_tracked_overlay(tree, first, overlay, binding):
    tracked_changes = {name for name in tree.overlay if name in tree.entries and
                       (name.endswith('.md') or Path(name).name == '备课来源.json')}
    if not tracked_changes:
        return
    args = (str(tree.draft), tree.day, tree.stage)
    saved = ColdTree(tree.root, first, *args)
    for name in tracked_changes:
        require(tree.read(name) == saved.read(name), '已入库冷读输入的现场改动缺首存字节佐证：' + name)
    parent = ColdTree(tree.root, tree.rev, *args)
    parent.prior_receipts = tree.prior_receipts
    if any(cold_round(rv) == cold_round(binding) for rv in parent.receipts()):
        # 当前工作区可以改稿；旧轮不能覆盖直接父提交已经改变的整段。
        unchanged = {n: v for n, v in overlay['差异字节'].items() if n not in tracked_changes}
        prior = ColdTree(tree.root, tree.rev, *args, dict(基准提交=tree.rev, 差异字节=unchanged))
        prior_packets = cold_content(prior, cold_draft(prior, str(tree.draft)))
        require(sha(encoded(prior_packets)) == binding['冷读轮']['阶段草稿SHA256'],
                '既有冷读轮不能覆盖已提交的整段改动')


def release_cold(root, rev, record, taken, cold_history=None, anchors=()):
    if record['类型'] not in COLD_TYPES:
        return
    day, draft, stage = record['day'], record['草稿'], record.get('阶段', '')
    revisions = cold_save_origins(root, rev, day)
    number = record['M']
    require(0 < number <= len(revisions), '缺放行首存的 Git 前像')
    first, merge_bases = revisions[number - 1]
    original = record.get('放行前', {}).get('ruleHead')
    require(ancestor(root, original, first) and original != first, '冷读放行缺原规则提交祖先')
    sealed = '封存序号' in record or '封存清单SHA256' in record
    checked_draft_path(draft, day, sealed)
    binding = record.get('冷读证据')
    legacy = binding is None and legacy_commit(root, first)
    require(isinstance(binding, dict) or legacy, '新放行缺冷读原件绑定')
    overlay = record.get('冷读前像')
    if not legacy:
        parents = git(root, 'rev-list', '--parents', '-n', '1', first).split()[1:]
        require(parents == [original], '冷读基准须为放行首存的唯一直接父提交')
        for anchor in (set(anchors) - {None}) | merge_bases:
            require(ancestor(root, first, anchor) or ancestor(root, anchor, original),
                    '放行首存父树未承接 GitHub 推送或已核分支基准')
    if sealed:
        digest, seal = read_seal(root, original, day)
        require(digest == record.get('封存清单SHA256') and stamp(seal['sealedAt']) <= stamp(record.get('放行时间') or record['at']),
                '封存清单摘要或原封存时点不符')
        index = record.get('封存序号')
        require(type(index) is int and 1 <= index <= len(seal['items']), '放行未绑定原封存序号')
        item = seal['items'][index - 1]
        fields = ('草稿', '草稿SHA256', '正文SHA256', '类型', '阶段', '审查', '冷读证据')
        require(all(item.get(k) == record.get(k) for k in fields) and overlay is None, '放行与原封存条目或冷读绑定不符')
    else:
        require(isinstance(overlay, dict) or legacy, '现场放行缺原冷读前像')
        if legacy:
            original = first
    tree = ColdTree(root, original, draft, day, stage, overlay)
    if cold_history is not None:
        tree.prior_receipts = cold_history
    if overlay is not None:
        check_tracked_overlay(tree, first, overlay, binding)
    checked_cold(tree, record, taken, binding, legacy=legacy)
    if cold_history is not None:
        cold_history.update(tree.receipt_history())


def check_seals(root, rev, hosts):
    for path in paths(root, rev, PREP):
        if Path(path).name != '封存清单.json' or (day := prep_day(path)) is None or path != seal_path(day):
            continue
        origin = git(root, 'log', '-1', '--first-parent', '--format=%H', rev, '--', path).strip()
        _, seal = read_seal(root, origin, day)
        for item in seal['items']:
            if item['类型'] not in COLD_TYPES:
                continue
            binding = item.get('冷读证据')
            legacy = binding is None and legacy_commit(root, origin)
            require(isinstance(binding, dict) or legacy, '新封存缺冷读原件绑定')
            tree = ColdTree(root, origin, item['草稿'], day, item.get('阶段', ''))
            taken = checked_reviews(root, origin, item, hosts)
            checked_cold(tree, item, taken, binding, legacy=legacy)


def snapshot(blob, name):
    """只读 Git blob；按 SQLite 的真实主键索引并保留行序，不比较数据库页布局。"""
    with closing(sqlite3.connect(':memory:')) as con:
        con.deserialize(blob)
        con.execute('PRAGMA trusted_schema=OFF')
        con.execute('PRAGMA query_only=ON')
        require(con.execute('PRAGMA integrity_check').fetchall() == [('ok',)], 'SQLite 库损坏')
        schema, tables = {}, {}
        for table, sql in con.execute("SELECT name,sql FROM sqlite_schema WHERE type='table'"):
            require(re.fullmatch(r'[a-z_]+', table) and sql.upper().startswith('CREATE TABLE '), '宿主表无效')
            schema[table] = sql
            info = con.execute(f'PRAGMA table_info("{table}")').fetchall()
            columns = [row[1] for row in info]
            keys = [row[1] for row in sorted(info, key=lambda r: r[5]) if row[5]]
            require(keys and 'rowid' not in columns, '宿主表缺主键或行号异常：' + table)
            records = {}
            for values in con.execute(f'SELECT rowid,* FROM "{table}" ORDER BY rowid'):
                row = dict(zip(['rowid', *columns], values, strict=True))
                pk = tuple(row[k] for k in keys)
                require(None not in pk and pk not in records, '宿主主键无效或重复：' + table)
                records[pk] = row
            tables[table] = records
        require(set(DATABASES[name]) <= tables.keys(), '宿主库缺必要表：' + name)
        return schema, tables


def append_only(previous, current):
    old_schema, old_tables = previous
    schema, tables = current
    for table, records in old_tables.items():
        require(schema.get(table) == old_schema[table], '旧表结构改变：' + table)
        new = tables[table]
        require(list(new)[:len(records)] == list(records), '旧行被删或顺序变动：' + table)
        for pk, old in records.items():
            row = new[pk]
            if row == old:
                continue
            # 两个正式协议均只允许由 NULL 填一次；已填过的终态必须逐字节保留。
            final = {'delivery': 'receipt', 'review_number': 'used'}.get(table)
            require(final and old[final] is None and row[final] is not None and dict(row, **{final: None}) == old,
                    '宿主历史行被修改：' + table)


def host_databases(root, rev, parents):
    hosts = {}
    for name in paths(root, rev, HOST):
        if re.search(r'\.sqlite3-(wal|shm|journal)$', name):
            raise ValueError('宿主库含未合入的并行事务文件：' + name)
    for side in SIDES:
        for name in DATABASES:
            path = HOST + side + '/' + name
            blob = show(root, rev, path)
            current = snapshot(blob, name) if blob is not None else None
            for parent in parents:
                old = show(root, parent, path)
                if old is not None and old != blob:
                    require(current is not None, '宿主库被删除：' + path)
                    append_only(snapshot(old, name), current)
            if current is not None:
                hosts[side, name] = current[1]
    return hosts


def saved_sessions(root, rev):
    sessions = {}
    for path in paths(root, rev, SESSIONS):
        match = re.fullmatch(SESSIONS + r'第(\d+)天\.json', path)
        if match:
            day = int(match[1])
            session = json.loads(show(root, rev, path))
            require(session.get('day') == day and path == SESSIONS + f'第{day:02d}天.json'
                    and isinstance(session.get('releases'), list), '已保存会话的日号或放行清单不符')
            sessions[day] = session
    return sessions


def check_history(root, rev, before, last):
    require(before is None or ancestor(root, before, rev), '目标提交未保留本次推送前的 Git 历史')
    baseline = last['目标提交'] if last and last.get('历史边已核') is True else None
    require(baseline is None or ancestor(root, baseline, before or rev), '目标提交未保留已核 Git 基准')
    # 没有新版成功基准时补核完整可达历史，避免失败推送后再推无关提交掩盖中间删改。
    commits = git(root, 'rev-list', '--parents', '--topo-order', '--reverse',
                  f'{baseline}..{rev}' if baseline else rev).splitlines()
    for line in commits:
        child, *parents = line.split()
        for parent in parents:
            changed = git(root, 'diff', '--no-renames', '--name-only', '-z', parent, child, '--', HOST, SESSIONS)
            paths_changed = changed.split('\0')[:-1]
            if any(path.startswith(HOST) for path in paths_changed):
                host_databases(root, child, [parent])
            if any(path.startswith(SESSIONS) for path in paths_changed):
                current = saved_sessions(root, child)
                for day, old in saved_sessions(root, parent).items():
                    for field in ('releases', '投递回执', '接管回执'):
                        prefix = old.get(field, [])
                        require(current.get(day, {}).get(field, [])[:len(prefix)] == prefix,
                                '删改已保存的会话放行或回执：' + field)


def saved_receipts(session):
    releases = session['releases']
    recovered = {}
    for row in session.get('接管回执', []):
        number = row['record']
        require(type(number) is int and 1 <= number <= len(releases) and number not in recovered
                and row['宿主回执'].get('recoveredAt'), '接管回执编号重复或缺失')
        recovered[number] = row['宿主回执']
    direct = session.get('投递回执', [])
    require(len(direct) + len(recovered) == len(releases), '已保存放行与回执数量不同')
    proofs = iter(direct)
    result, seen = {}, set()
    for number, record in enumerate(releases, 1):
        receipt = recovered[number] if number in recovered else next(proofs)
        message = receipt.get('messageId')
        require(type(message) in (str, int) and message and message not in seen and record['M'] == number
                and record['投递SHA256'] == receipt.get('payloadSHA256'), '会话投递回执映射错或重复')
        seen.add(message)
        result[f'release:{session["day"]}:{number}'] = receipt, number in recovered
    return result


def utc_stamp(text):
    require(isinstance(text, str), '教学时间缺可信UTC')
    value = stamp(text)
    require(value.utcoffset() == timezone.utc.utcoffset(value), '教学时间须明确为UTC')
    return value


def delivery_observation(record, read_snapshot):
    observed = record.get('teachingObservedAtUTC')
    snapshot = record.get('运行账快照')
    if snapshot is not None:
        digest = (record.get('放行前') or {}).get('runtimeSHA256')
        day = record['day']
        require(isinstance(digest, str) and HEX.fullmatch(digest), '教学放行缺运行账快照摘要')
        require(snapshot == SESSIONS + f'运行账快照/第{day:02d}天/{digest}.json', '教学放行运行账快照路径不符')
        raw = read_snapshot(snapshot) if read_snapshot is not None else None
        if raw is not None:
            require(sha(raw) == digest, '教学放行运行账快照字节不符')
            runtime_snapshot = json.loads(raw)
            clock = runtime_snapshot['occupiedClock']
            last = clock['lastObservedAtUTC']
            require(runtime_snapshot['day'] == clock['day'] == day
                    and utc_stamp(clock['startedAtUTC']) <= utc_stamp(last), '教学放行时钟快照日号或观察顺序不符')
            require('teachingObservedAtUTC' not in record or observed == last, '教学放行观察与原快照不符')
            observed = last
    return utc_stamp(observed) if observed is not None or 'teachingObservedAtUTC' in record else None


def verify_delivery(side, db, entry, oid, event, saved, *, read_snapshot=None):
    record, k = event['record'], event['key']
    reservation = db['reservation'].get((k,))
    require(reservation and record['端'] == side and reservation['reservation'] == record['宿主预留']
            and reservation['wire'] == entry['wire'] and sha(entry['wire']) == record['投递SHA256'],
            '预约或原信封与日志不符')
    wire = json.loads(entry['wire'])
    require(wire['text'] == event['body'] + f'\n\n✅ 第{record["day"]}天·第{record["M"]}条', '原文与投递编号不同')
    identity = dict(side=side, key=k, reservation=record['宿主预留'], eventSHA256=sha(encoded(event)),
                    payloadSHA256=record['投递SHA256'], releaseCommit=oid, remoteRef='refs/heads/' + LOG)
    if '同型框架继续凭据' in record:
        require(record['类型'] == '同型框架' and '小结继续凭据' not in record
                and record['同型框架继续凭据']['binding']['schema'] == 'framework-continuation-v1',
                '框架继续凭据与原放行类型不符')
    if '净题继续凭据' in record:
        require(record['类型'] == '净题' and '小结继续凭据' not in record
                and record['净题继续凭据']['binding']['schema'] == 'next-question-continuation-v1',
                '净题继续凭据与原放行类型不符')
    if '学生上条凭据' in record:
        require('小结继续凭据' not in record and '净题继续凭据' not in record
                and record['学生上条凭据']['binding']['schema'] == 'lecture-reply-v1',
                '相邻讲解学生上条凭据类型不符')
    for field in ('小结继续凭据', '同型框架继续凭据', '净题继续凭据', '学生上条凭据'):
        if field not in record:
            continue
        proof = record[field]
        identity['summaryContinuationSHA256'] = sha(encoded(proof))
        claim = db['summary_continuation_reservation'].get((proof['binding']['studentMessageId'],))
        require(claim and claim['closing_key'] == k and claim['proof'] == encoded(proof), '缺原继续预约')
    require(entry['identity'] == encoded(identity), '投递未绑定原日志提交与端别')
    attachments = wire['attachments']
    require(isinstance(attachments, list), '信封附件无效')
    stored = sorted((index, sha(row['content'])) for (message, index), row in db['media'].items() if message == k)
    require(stored == [(i, a['sha256']) for i, a in enumerate(attachments)], '入库附件与信封不符')
    deadline = record.get('teachingDeadlineUTC')
    clock = db['reservation_clock'].get((k,))
    require((clock['deadlineUTC'] if clock else None) == deadline, '预约时限与原放行不符')
    at = stamp(entry['at']) if deadline is None else utc_stamp(entry['at'])
    if deadline is not None:
        released = stamp(record.get('放行时间') or record['at'])
        observed = delivery_observation(record, read_snapshot)
        require(at < utc_stamp(deadline), '实际入库不早于教学截止')
        require(at >= released, '实际入库早于原放行时间')
        require(observed is None or at >= observed, '实际入库早于原时钟观察')
    if entry['receipt'] is None:
        require(saved is None, '已保存放行缺最终投递回执')
        return
    raw_receipt = entry['receipt']
    proof = json.loads(raw_receipt)
    require(isinstance(proof, dict) and type(raw_receipt) is bytes and raw_receipt == encoded(proof),
            '最终回执不是宿主规范 BLOB 原字节')
    require(proof.get('delivered') is True and proof.get('noUnapprovedEvents') is True and proof.get('messageId')
            and proof.get('payloadSHA256') == record['投递SHA256'] and proof.get('displayedAttachments') == attachments
            and proof.get('summaryContinuationSHA256') == identity.get('summaryContinuationSHA256')
            and proof.get('teachingDeadlineUTC') == deadline and (deadline is None or utc_stamp(proof['acceptedAtUTC']) == at),
            '最终回执与原信封、显示或时限不符')
    if saved is not None:
        receipt, recovered = saved
        if recovered:
            fields = ('messageId', 'payloadSHA256', 'acceptedAtUTC', 'teachingDeadlineUTC', 'summaryContinuationSHA256')
            require(all(encoded(proof.get(f)) == encoded(receipt.get(f)) for f in fields)
                    and stamp(receipt['recoveredAt']) >= at,
                    '接管回执与实际收件不符')
        else:
            require(raw_receipt == encoded(receipt), '已存会话回执与实际收件不符')


def check_hosts(hosts, events, saved, *, read_snapshot=None):
    delivered = set()
    for side in SIDES:
        db = hosts.get((side, '收件.sqlite3'), {})
        provider = hosts.get((side, '本地输入服务.sqlite3'), {})
        require(not db.get('student_label') and all(id.startswith('student-') for id, in db.get('student', {})),
                '正式宿主库混入演练输入')
        require(db.get('student_context', {}).keys() <= db.get('student', {}).keys()
                and db.get('summary_continuation_input', {}).keys() <= db.get('student', {}).keys(),
                '学生消息原件与关联表不符')
        for row in provider.get('review_number', {}).values():
            require(row['used'] is None or re.fullmatch(r'[a-f0-9]{64}', row['used']), '审查号终态缺原审单摘要')
        require(provider.get('intent', {}).keys() <= db.get('student', {}).keys(), '登记意图缺原实收学生消息')
        for (k,), row in db.get('reservation', {}).items():
            # 预约可发生在独立日志写入之前。凡已有日志，都须与原预约一致。
            if k in events:
                _, event = events[k]
                rec = event['record']
                require(rec['端'] == side and rec['宿主预留'] == row['reservation']
                        and rec['投递SHA256'] == sha(row['wire']), '正式预约与日志不一致：' + k)
        require(db.get('reservation_clock', {}).keys() <= db.get('reservation', {}).keys(), '教学时限缺预约')
        for (k,), row in db.get('delivery', {}).items():
            require(k in events, '实际投递缺原放行日志：' + k)
            require(k not in delivered, '同一放行在两端入库：' + k)
            delivered.add(k)
            oid, event = events[k]
            verify_delivery(side, db, row, oid, event, saved.get(k), read_snapshot=read_snapshot)
        require(all((k,) in db['delivery'] for k, _ in db.get('media', {})), '附件缺原投递')
    for k in saved:
        rec = events[k][1]['record']
        if rec.get('hostKind') == 'local-teacher-host' or str(rec.get('宿主预留', '')).startswith('local-res-'):
            require(k in delivered and (rec['端'], '本地输入服务.sqlite3') in hosts, '已保存本地放行缺正式宿主库或投递：' + k)


def verify(root, repo, config, last, rev, *, before=None, ref=None, attempt=None):
    prior = last or {}
    activity = prior.get('日志活动前像', {'活动锚': None, '首推边': {}})
    result = dict(目标提交=rev, 核验时间=datetime.now(timezone.utc).isoformat(), 运行=os.environ.get('RUN_ID'),
                  核验运行尝试=attempt, 核验分支=ref, 历史边已核=False, 日志推送时间={}, 日志活动前像=activity,
                  已承接成功运行=prior.get('已承接成功运行', []), 检查={}, 问题=[], 待另一端复核=[])
    checks, problems = result['检查'], result['问题']
    try:
        committed_config = json.loads(show(root, rev, CONFIG) or b'{}')
    except (UnicodeError, ValueError):
        committed_config = None
    if not isinstance(config, dict):
        config = {}
    if not isinstance(committed_config, dict) or committed_config != config or config.get('受保护') != PROTECTED:
        problems.append('配置的受保护文件或固定摘要缺失、改变')
    for path, expected in PROTECTED.items():
        data = show(root, rev, path)
        checks['受保护:' + path] = data is not None and sha(data) == expected
        if not checks['受保护:' + path]:
            problems.append('受保护文件缺失或字节改变：' + path)
    try:
        head = git(root, 'rev-parse', '--verify', 'refs/remotes/origin/' + LOG).strip()
    except subprocess.CalledProcessError:
        head = None
    result['日志头'] = head
    try:
        prior_heads = prior.get('历次日志头', [prior['日志头']] if prior.get('日志头') else [])
        require(all(head and ancestor(root, seen, head) for seen in prior_heads), '日志删除或改写了已核过的历史')
        entries, issues = ledger(root, head) if head else ([], [])
        problems.extend(issues)
        events = {event['key']: (oid, event) for oid, event in entries if event['kind'] == 'release'}
        recorded = prior.get('日志推送时间', {})
        require(isinstance(recorded, dict) and recorded.keys() <= {oid for oid, _ in events.values()},
                '前次推送时间记录超出当前独立日志')
        if events:
            checks['放行时间不晚于服务器推送'] = False
            edges, previous = {}, ZERO
            for oid, event in entries:
                if event['kind'] == 'release':
                    edges[oid] = previous + oid
                previous = oid
            pushed = dict(recorded)
            if any(oid not in pushed and edge not in activity['首推边'] for oid, edge in edges.items()):
                activity = push_times(repo, LOG, activity)
                result['日志活动前像'] = activity
            for oid, edge in edges.items():
                if edge in activity['首推边']:
                    earliest(pushed, oid, activity['首推边'][edge])
            for k, (oid, event) in events.items():
                record = event['record']
                require(oid in pushed, '缺 GitHub 服务器推送时间：' + k)
                require(stamp(record.get('放行时间') or record['at']) <= stamp(pushed[oid]), '放行晚于 GitHub 推送：' + k)
                result['日志推送时间'][oid] = pushed[oid]
            checks['放行时间不晚于服务器推送'] = True
        check_history(root, rev, before, last)
        result['历史边已核'] = True
        hosts = host_databases(root, rev, [])
        check_seals(root, rev, hosts)
        sessions = saved_sessions(root, rev)
        saved = {}
        cold_bases = (before, prior.get('目标提交') if prior.get('历史边已核') is True else None)
        for day, session in sessions.items():
            cold_history = {}
            for number, record in enumerate(session['releases'], 1):
                k = f'release:{day}:{number}'
                require(k in events and events[k][1]['record'] == record, '已保存放行与日志不一致：' + k)
                taken = checked_reviews(root, rev, record, hosts)
                release_cold(root, rev, record, taken, cold_history, cold_bases)
            saved.update(saved_receipts(session))
        @lru_cache(maxsize=32)
        def read_snapshot(path):
            return show(root, rev, path)
        check_hosts(hosts, events, saved, read_snapshot=read_snapshot)
        checks['已核正式宿主数据库'] = len(hosts)
        checks['已核保存放行'] = len(saved)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, subprocess.CalledProcessError) as exc:
        problems.append('日志、会话或正式宿主核验失败：' + str(exc))
    base = config.get('已复核程序提交')
    try:
        require(isinstance(base, str) and re.fullmatch(r'[a-f0-9]{40}', base), '缺有效的已复核程序提交')
        require(subprocess.run(['git', '-C', str(root), 'merge-base', '--is-ancestor', base, rev]).returncode == 0,
                '已复核程序提交不是本提交祖先')
        changed = git(root, 'diff', '--no-renames', '--name-only', '-z', base, rev, '--',
                      '发送闸门.py', '协作同步.py', '.github/', '发送闸门/').split('\0')[:-1]
        result['待另一端复核'] = [p for p in changed if p.startswith('.github/') or p.endswith('.py')
                              or p.startswith(('发送闸门/外部校验/', '发送闸门/追加/')) or p.count('/') <= 1]
    except (ValueError, subprocess.CalledProcessError) as exc:
        problems.append(str(exc))
    result['通过'] = not problems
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
    root = Path(a.目标)
    rev = git(root, 'rev-parse', a.提交).strip()
    ref, before, last, attempt, history_error = None, None, None, None, None
    try:
        ref, before, run_id, number, attempt = github_context(a.仓库, rev)
        if ref:
            last = previous_result(root, a.仓库, rev, ref, before, run_id, number, attempt)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError,
            zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        history_error = 'GitHub 前次核验承接失败：' + str(exc)
    result = verify(root, a.仓库, config, last, rev, before=before, ref=ref, attempt=attempt)
    if history_error:
        result['问题'].append(history_error)
        result['通过'] = False
    text = json.dumps(result, ensure_ascii=False, indent=1) + '\n'
    (out / (result['目标提交'] + '.json')).write_text(text, encoding='utf-8')
    latest.write_text(text, encoding='utf-8')
    print(json.dumps({'通过': result['通过'], '问题': result['问题'], '待另一端复核': result['待另一端复核']}, ensure_ascii=False, indent=1))
    return 0 if result['通过'] else 1


if __name__ == '__main__':
    sys.exit(main())
