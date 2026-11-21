"""只读核对政策版本、各版冻结实物、独审和装入读回。正式接续另核同批课堂准入。"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
CHAIN = '方案/会话交接/政策版本链.json'
V1 = '方案/会话交接/20261110-模型切换规则补充'
V2 = '方案/会话交接/20261121-模型政策v2'
GATE = '方案/课堂执行/R5当前升级准入.json'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
R12 = '方案/课堂执行/核验R12当前接续.py'
POLICY_ID = '831-MODEL-POLICY-20261110-01'
LIVE = {
    'AGENTS.override.md', '方案/课堂执行/模型与强度切换规则.md',
    '方案/课堂执行/模型与强度切换规则.json', '方案/课堂执行/正式教学新会话交接-模型策略补充.md',
}
EVIDENCE = ('政策冻结清单.json', '非作者审查.json', '安装与读回.json', '装后独立读回.json')
LEGACY = {
    '政策冻结清单.json': 'f85b8218f38c9eeebab6955c26cbf84d5f4ccf1be6b0aec7279423f0a29ff2af',
    '非作者审查.json': 'c974e8e3191e28db54289c357e11d0a4dcea0a7fdc11542f3ce8e832a5517e9d',
    '安装与读回.json': 'd4cb92791fedc6ff51cf5797fadbed597de4f62c33b7bdec620dc5a89a423381',
    '装后独立读回.json': 'd4cf8253bebc1e8e492519ae1a38673942c02edd70055a2296a0d9c998fa297c',
}
LIVE_JSON = '方案/课堂执行/模型与强度切换规则.json'
STATE = {'formalStarted': 'formalStarted', 'formalStartDate': 'formalStartDate', 'currentFormalDay': 'day'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def node_hash(node):
    raw = json.dumps(node, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def nodes(data):
    require(isinstance(data, dict) and set(data) == {'format', 'versions'} and
            data['format'] == '831-policy-chain-v1' and isinstance(data['versions'], list),
            '政策版本链结构不符')
    return data['versions']


def git_history(root, current):
    # ZIP installations are anchored by the classroom admission's approved bytes.
    if not (root / '.git').exists():
        return
    def git(*args):
        return subprocess.check_output(['git', '--no-optional-locks', *args], cwd=root)
    seen = []
    for oid in git('log', '--first-parent', '--reverse', '--format=%H', 'HEAD', '--', CHAIN).splitlines():
        committed = nodes(json.loads(git('show', oid.decode() + ':' + CHAIN)))
        require(committed[:len(seen)] == seen and len(committed) >= len(seen),
                '已提交政策链改写或截短')
        seen = committed
    require(current[:len(seen)] == seen and len(current) >= len(seen), '工作区政策链改写或截短')


def version_files(rd, entry, active):
    number, directory = entry['version'], entry['directory']
    manifest_path = directory + '/' + EVIDENCE[0]
    mf = rd.load(manifest_path)
    require(rd.sha(manifest_path) == entry['manifestSHA256'] and
            mf.get('policyId') == POLICY_ID and mf.get('scope') == 'model-routing-only' and
            mf.get('approvesTeachingPreparation') is False, '政策清单的身份或哈希不符')
    extras = {'核验模型策略接续.py', '给新会话的指令.txt'}
    if number == 1:
        extras.add('本次授权与采用边界.md')
    else:
        require(mf.get('version') == number, '冻结清单版本号不符')
    expected = LIVE | {directory + '/' + name for name in extras}
    files = mf['files']
    require(isinstance(files, dict) and set(files) == expected, '该版本冻结文件集合不符')
    observed = []
    for rel, checksum in files.items():
        path = rel
        if rel in LIVE:
            path = (V2 + '/v1原件/' if number == 1 else directory + '/冻结源/') + rel
        require(rd.sha(path) == checksum, '版本快照漂移：' + path)
        observed.append(path)
        if active and rel in LIVE:
            require(rd.sha(rel) == checksum, '现行文件偏离最新冻结版本：' + rel)
            observed.append(rel)
    return files, observed


def verify_evidence(rd, entry, files, phase):
    directory = entry['directory']
    def path(name):
        return directory + '/' + name
    mf_name, review_name, install_name, reread_name = EVIDENCE
    if entry['version'] == 1:
        for name, sha in LEGACY.items():
            require(rd.sha(path(name)) == sha, 'v1 冻结签字或读回字节漂移：' + name)
    if phase == 'before-review':
        return []
    review = rd.load(path(review_name))
    require(review.get('policyId') == POLICY_ID and review.get('scope') == 'model-routing-only' and
            review.get('manifestSHA256') == rd.sha(path(mf_name)) and
            review.get('reviewedHashes') == files and review.get('passed') is True and
            review.get('nonAuthor') is True and review.get('errors') == [] and
            review.get('teachingPreparationApprovedByThisReview') is False and
            bool(review.get('reviewer')), '非作者审查未精确批准本版实物')
    if phase == 'before-readback':
        return [path(review_name)]
    install = rd.load(path(install_name))
    require(install.get('policyId') == POLICY_ID and install.get('scope') == 'model-routing-only' and
            install.get('passed') is True and install.get('actualHashes') == files and
            install.get('manifestSHA256') == rd.sha(path(mf_name)) and
            install.get('reviewSHA256') == rd.sha(path(review_name)) and
            install.get('studentFactsWritten') is False and install.get('recoveryPerformed') is False,
            '安装读回未核齐冻结实物与原独审')
    receipt = rd.load(path(reread_name))
    require(receipt.get('passed') is True and receipt.get('fullAdopted') is True and
            receipt.get('policyId') == POLICY_ID and receipt.get('scope') == 'model-routing-only' and
            receipt.get('studentFactsWritten') is False and receipt.get('recoveryPerformed') is False and
            receipt.get('errors') == [] and bool(receipt.get('reviewer')) and
            receipt.get('bindings') == {name: rd.sha(path(name)) for name in EVIDENCE[:3]},
            '独立装后读回未绑定该版冻结、审查及安装记录')
    return [path(name) for name in EVIDENCE[1:]]


def verify_policy(rd, phase='full'):
    require(phase in ('full', 'before-review', 'before-readback'), '未知政策核验阶段')
    versions = nodes(rd.load(CHAIN))
    require(len(versions) >= 2, '政策链须含已建立的v1、v2节点')
    git_history(rd.root, versions)
    protected = {CHAIN}
    previous, seen_dirs = None, set()
    for index, entry in enumerate(versions, 1):
        require(isinstance(entry, dict) and set(entry) == {
            'version', 'directory', 'manifestSHA256', 'previousNodeSHA256'
        } and type(entry['version']) is int and entry['version'] == index and
            entry['previousNodeSHA256'] == previous, '政策链版本或前驱不符')
        directory = entry['directory']
        require(isinstance(directory, str) and directory.startswith('方案/会话交接/') and
                len(directory.split('/')) == 3 and directory.split('/')[-1] not in ('', '.', '..') and
                directory not in seen_dirs, '政策节点目录不符或重复')
        require(index != 1 or directory == V1, '政策链首节点须为原v1')
        require(index != 2 or directory == V2, '政策链第二节点须为v2')
        seen_dirs.add(directory)
        files, paths = version_files(rd, entry, index == len(versions))
        protected.update(paths)
        protected.add(directory + '/' + EVIDENCE[0])
        protected.update(verify_evidence(rd, entry, files, phase if index == len(versions) else 'full'))
        previous = node_hash(entry)
    policy = rd.load(LIVE_JSON)
    runtime = rd.load(RUNTIME)
    values = {}
    for key, field in STATE.items():
        require(policy[key] == {'file': RUNTIME, 'jsonPointer': '/' + field},
                '模型政策的开课状态须指向真实运行账：' + key)
        values[key] = runtime[field]
    if phase == 'full':
        approved = rd.load(GATE)['approvedSourceHashes']
        for rel in sorted(protected):
            require(approved.get(rel) == rd.sha(rel), '政策证据未受本次装入封签：' + rel)
    return dict(versions=len(versions), latestDirectory=versions[-1]['directory'],
                activeNodeSHA256=previous, stateFromRuntime=values, phase=phase,
                approvedSourceCount=len(protected) if phase == 'full' else 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--phase', choices=['before-review', 'before-readback', 'full'], default='full')
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        spec = importlib.util.spec_from_file_location('r12_policy_continuity', root / R12)
        continuity = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(continuity)
        if args.phase == 'full':
            result = continuity.inspect(root)
        else:
            rd = continuity.Reader(root)
            result = verify_policy(rd, args.phase)
            require(not rd.unchanged(), '核验期间政策文件发生变化')
            result.update(passed=True, adopted=False, studentFactsWritten=False, readOnly=True)
    except Exception as exc:
        result = dict(passed=False, adopted=False, readOnly=True, studentFactsWritten=False, error=str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
