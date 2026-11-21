"""按当前来源准备一天的待审稿。内容修改仍在权威教学源受保护装入。"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import uuid


def content_sha(raw):
    return hashlib.sha256(raw).hexdigest()


def render(row):
    lines = ['---', '类型：' + row['kind'], '阶段：' + row['stage'], '来源：' + row['source'],
             '写稿人：现行教学源逐日投影', '备课端：GPT', '---', '']
    return ('\n'.join(lines) + row['body']).encode()


def reconcile_directory(gate, day, plan, quiet):
    """调用方持有检出互斥锁。两次改名之间中断时按同一事务原样恢复。"""
    if plan.get('day') != day or not plan['items']:
        raise ValueError('没有可核的当天登记材料')
    base = gate.ROOT / '发送闸门/备课'
    base.mkdir(parents=True, exist_ok=True)
    if base.resolve() != base:
        raise ValueError('备课目录须为仓库内的真实目录')
    folder = base / ('第%02d天' % day)
    if folder.is_symlink():
        raise ValueError('备课日目录不能是链接')
    admin = gate.git_dir() / '831-逐日备课'
    admin.mkdir(exist_ok=True)
    journal = admin / ('第%d天.json' % day)
    def finish_pending():
        if not journal.exists():
            return
        tx = json.loads(journal.read_bytes())
        ident = tx['id']
        if not re.fullmatch('[0-9a-f]{32}', ident):
            raise ValueError('备课事务编号不符')
        temporary = base / ('.备课-' + ident)
        archive = admin / ident
        if not folder.exists() and archive.is_dir():
            os.replace(archive, folder)
        if temporary.exists():
            shutil.rmtree(temporary)
        # 已换入的新目录完整可见。旧审查与正文保留到本次装入验收。
        journal.unlink()
    finish_pending()
    if folder.exists() and (not folder.is_dir() or any(p.is_symlink() or not p.is_file() for p in folder.iterdir())):
        raise ValueError('当天候选目录内须为普通的材料和审查文件')
    manifest_name = '备课来源.json'
    manifest_file = folder / manifest_name
    prior = json.loads(manifest_file.read_bytes()) if manifest_file.exists() else {}
    recorded = {x['file']:x['draft'] for x in prior.get('items', [])}
    originals = {p.name:p.read_bytes() for p in folder.glob('*')}
    old = {k:v for k,v in originals.items() if k.endswith('.md')}
    rules = gate.rules()
    fingerprints = gate.question_fingerprints()
    question_sets = {kind: {q['id']:fingerprints[q['id']] for q in gate.questions_for(kind, rules)}
                     for kind in {x['kind'] for x in plan['items']}}
    mechanics = gate.load_json(gate.ADD/'机械规则.json', default={'items':[]})['items']
    checks = {kind:gate.evidence.digest([rules['机械检查'], [m for m in mechanics if kind in m['类型']],
                                        question_sets[kind]]) for kind in question_sets}
    desired = {}
    rows = []
    for item in plan['items']:
        name = item['filename']
        if not re.fullmatch(r'[0-9]{3,}-[^./\\\n]+\.md', name) or name in desired:
            raise ValueError('当天候选文件名不合法或重复')
        raw = render(item)
        if name in old:
            header, body = gate.parse_draft(old[name].decode('utf-8'))
            if (body, header.get('类型'), header.get('阶段'), header.get('来源')) == (
                    item['body'], item['kind'], item['stage'], item['source']):
                raw = old[name]  # 保持已写稿者、端及逐字格式。
        desired[name] = raw
        rows.append({'file':name, 'material':item['material_id'], 'stage':item['stage'],
                     'source':item['source'], 'fields':item['fields'], 'draft':content_sha(raw), 'checks':checks[item['kind']]})
    changes = {k for k in set(old) | set(desired) if old.get(k) != desired.get(k)}
    for name in sorted(changes & old.keys()):
        if recorded.get(name) != content_sha(old[name]):
            raise ValueError('发现独立修改的候选，须先核源合并并保存：' + name)
    previous_rows = {x['file']:x for x in prior.get('items',[])}
    affected = changes | {x['file'] for x in rows if x['file'] in previous_rows and x != previous_rows[x['file']]}
    manifest = {'schema':1,'day':day,'items':rows,'excluded':plan['excluded']}
    if not changes and prior == manifest:
        if not quiet:print('第%d天已与现行来源一致，共%d份稿。' % (day, len(rows)))
        return 0
    ident = uuid.uuid4().hex
    temp = base / ('.备课-' + ident)
    # 只有被改变的稿件和审单停止沿用。其余文件保留原字节。
    archive = admin / ident
    try:
        temp.mkdir()
        invalid_stems = {Path(k).stem for k in affected}
        for p in folder.glob('*'):
            if p.name in old or p.name == manifest_name:
                continue
            if affected and (p.name == '封存清单.json' or p.name.split('.审查-', 1)[0] in invalid_stems):
                continue
            shutil.copy2(p, temp/p.name)
        for name, raw in desired.items():
            (temp/name).write_bytes(raw)
        gate.evidence.store(temp/manifest_name, manifest)
        # 对照输入前像。保存期间即使外部编辑器改了一个旧稿也不会覆盖。
        if {p.name:p.read_bytes() for p in folder.glob('*')} != originals:
            raise ValueError('备课过程中原稿发生并发修改')
        gate.evidence.store(journal, {'id':ident})
        if folder.exists():
            os.replace(folder, archive)
        os.replace(temp, folder)
        journal.unlink()
        if archive.exists() and not affected:
            shutil.rmtree(archive)
    except BaseException:
        finish_pending()
        if temp.exists():
            shutil.rmtree(temp)
        raise
    if not quiet:
        print('第%d天生成或更新%d份，共%d份；当日封存须经程序核查和独立审查。' % (day,len(changes),len(rows)))
    return 0


def prepare_day(gate, day, quiet=False):
    if type(day) is not int or day < 1:
        raise ValueError('备课日号须为正整数')
    name = gate.ROOT/'发送闸门/逐日备课.py'
    spec = importlib.util.spec_from_file_location('daily_course_material', name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return reconcile_directory(gate, day, module.build_day(gate.ROOT, day), quiet)
