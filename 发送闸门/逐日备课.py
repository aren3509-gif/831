"""按当前课堂登记、真实字段及既有分块语法读出任一日的完整待审消息。"""
from collections import defaultdict
import hashlib
import importlib.util
import json
from pathlib import Path


def _sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _field(row, start, end):
    return {'file': row['file'], 'pointer': row['pointer'], 'channel': row['channel'],
            'valueSHA256': row['valueSHA256'], 'start': start, 'end': end}


def feedback_kind(field, gate):
    if gate.teaching_summary_start(field['text']) is not None:
        return '小结'
    path = [part.lower() for part in field['pointer'].split('/')]
    lines = field['text'].strip().splitlines()
    title = lines[0].strip(' #*：:') if lines else ''
    return ('同型框架' if any(p in ('framework', 'afterfeedbackframework') for p in path)
            or title.startswith('同型框架') else '小结')


def build_day(root, day, gate=None):
    """返回有序 items 和 excluded，文稿与引用不写入磁盘。每个字段区间含起点、不含终点。"""
    root = Path(root).resolve()
    if type(day) is not int or day < 1:
        raise ValueError('课程日应为正整数')
    if gate is None:
        spec = importlib.util.spec_from_file_location('_day_preparation_gate', root / '发送闸门.py')
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
    elif Path(gate.ROOT).resolve() != root:
        raise ValueError('传入的闸门不属于指定仓库')
    reg = json.loads((root / gate.REGISTRY).read_bytes().decode('utf-8-sig'))
    activities = [a for a in reg['activities'] if a['day'] == day]
    if not activities:
        raise ValueError('此日没有实际登记的课堂活动')
    stages = [s for a in activities for s in a['stages']]
    by_stage = defaultdict(list)
    for material in reg['materials']:
        by_stage[material['stageId']].append(material)
    items = []
    excluded = []

    def add(stage, mid, kind, source, body, fields, first=True):
        if not body.strip():
            raise ValueError('发出字段为空：' + source)
        items.append({'filename': f'{len(items)+1:03d}-{kind}.md', 'stage': stage,
                      'material_id': mid, 'kind': kind, 'source': source, 'body': body,
                      'body_sha256': _sha(body), 'fields': fields, 'first_block': first})

    opening = gate.OPENING.format(day)
    body = (root / opening).read_bytes().decode('utf-8')
    add('开场', '', '开场', '文件 '+opening, body, [
        {'file': opening, 'pointer': '', 'channel': 'primary', 'valueSHA256': _sha(body),
         'start': 0, 'end': len(body)}])
    cache = {}
    depth = {'inspect': 0, 'bridge': 1, 'write': 2, 'freeze': 3, 'check': 4, 'return': 5}
    def order(m):
        mid = m['materialId']
        return (1, mid.rsplit(':', 1)[0], depth[mid.rsplit(':', 1)[1]]) if mid.startswith('R11:DEPTH:') else (0, mid, 0)
    n_materials = 0
    for stage in stages:
        sid = stage['stageId']
        for m in sorted(by_stage[sid], key=order):
            n_materials += 1
            mid = m['materialId']
            fields, errors = gate.material_fields(m, cache)
            if errors:
                raise ValueError(mid+'：'+'；'.join(errors))
            if not fields:
                excluded.append(mid)
                continue
            source = '材料 '+mid+'｜'
            if m['audience'] == 'student' and m['contentType'] in ('netQuestion', 'neutralTimerAdministration'):
                if any(f['channel'] != 'primary' for f in fields):
                    raise ValueError(mid+'：学生净题含核后字段')
                guided = ('guided' in stage['kind'] or 'GUIDED-WRITE' in sid
                          or m['role'] in ('clean-first-task','clean-guided-task','recovery-local-task','ability-recovery-write','conditional-recovery-rewrite'))
                add(sid, mid, '接手题' if guided else '净题', source+'全部主字段',
                    '\n\n'.join(f['text'] for f in fields), [_field(f, 0, len(f['text'])) for f in fields])
                continue
            if m['contentType'] not in ('teaching', 'answer'):
                raise ValueError(mid+'：尚无发送分类的实际非空材料 '+m['contentType'])
            i = 0
            while i < len(fields):
                f = fields[i]
                if m['contentType'] == 'answer' and f['channel'] == 'after-feedback':
                    kind = feedback_kind(f, gate)
                    stop = i+1
                    while (stop < len(fields) and fields[stop]['channel'] == 'after-feedback'
                           and feedback_kind(fields[stop], gate) == kind):
                        stop += 1
                    if stop > i+1:
                        group=fields[i:stop]
                        add(sid,mid,kind,source+f'字段 {i+1}-{stop}',
                            '\n\n'.join(v['text'] for v in group), [_field(v,0,len(v['text'])) for v in group])
                        i=stop
                        continue
                pieces = gate.blocks(f['text'])
                if ''.join(pieces) != f['text']:
                    raise ValueError(mid+'：结构块未覆盖整个原字段')
                kind = '讲解' if m['contentType'] == 'teaching' else (
                    feedback_kind(f, gate) if f['channel'] == 'after-feedback' else '规范答卷')
                summary_start = gate.teaching_summary_start(f['text']) if kind == '讲解' else None
                message_limit = len(pieces) if summary_start is None else summary_start
                per_message = len(pieces) if kind in ('小结', '同型框架') else 2
                offset = 0
                for start in range(0,message_limit,per_message):
                    stop = min(start+per_message,message_limit)
                    chunk = ''.join(pieces[start:stop])
                    add(sid, mid, kind, source+f'字段 {i+1}｜块 {start+1}-{stop}', chunk,
                        [_field(f,offset,offset+len(chunk))], start==0)
                    offset += len(chunk)
                if summary_start is not None:
                    add(sid, mid, '小结', source+f'字段 {i+1}｜块 {summary_start+1}-{len(pieces)}',
                        ''.join(pieces[summary_start:]), [_field(f,offset,len(f['text']))], False)
                i += 1
    # 首日B2/B3补桥与撤桥复作分别是原R11有价动作，不能作为同条放行。
    separate_rewrites = {a['materialId'] for spec in reg.get('R11DepthRecoverySpecs', [])
                         if spec['taskId'] in ('R11-DEPTH-B2', 'R11-DEPTH-B3')
                         for a in spec['actions'] if a['actionId'] == 'write'}
    # 一份正文只能接同活动同阶段或紧接讲解目标的原登记甲型题。
    materials = {m['materialId']: m for m in reg['materials']}
    by_id = {s['stageId']: s for s in stages}
    combined = []
    restart_a1 = None
    restart_a1_original = None
    for item in items:
        if item['kind'] == '接手题':
            question = materials[item['material_id']]
            if question['materialId'] in separate_rewrites:
                item['kind'] = '净题'
                combined.append(item)
                continue
            previous = next((part for part in reversed(combined) if part['kind'] == '讲解'
                             and '接手题绑定' not in part and gate.handoff_pair(
                                 materials[part['material_id']], question, by_id[item['stage']], reg)), None)
            if previous:
                if day == 1 and previous['source'] + gate.HANDOFF_JOIN + item['source'] == gate.A1_FIRST_HANDOFF:
                    restart_a1 = dict(previous, fields=list(previous['fields']))
                    restart_a1_original = previous
                previous['source'] += gate.HANDOFF_JOIN + item['source']
                previous['body'] = gate.handoff_body(previous['body'], item['body'])
                previous['body_sha256'] = _sha(previous['body'])
                previous['fields'] += item['fields']
                previous['接手题绑定'] = [gate.handoff_binding(question, item['body'])]
                continue
        combined.append(item)
    items = combined
    for index, item in enumerate(items, 1):
        item['filename'] = f"{index:03d}-{item['kind']}.md"
    if day == 1:
        if restart_a1 is None:
            raise ValueError('第1天缺可逐字复用的A1重启纯讲解原块')
        restart_a1['restart_variant_of'] = restart_a1_original['filename']
        restart_a1['filename'] = f"{len(items)+1:03d}-讲解.md"
        items.append(restart_a1)
    return {'day':day, 'items':items, 'excluded':excluded, 'activity_count':len(activities),
            'stage_count':len(stages), 'material_count':n_materials}
