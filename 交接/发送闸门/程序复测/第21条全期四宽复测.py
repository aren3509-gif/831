#!/usr/bin/env python3
"""对已装入原文和逐日程序重建的待审消息复测四宽，只在指定仓外目录写证据。"""

import argparse
from collections import Counter
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    instance = importlib.util.module_from_spec(spec)
    sys.modules[name] = instance
    spec.loader.exec_module(instance)
    return instance


def pointer_value(obj, pointer):
    for raw in pointer[1:].split('/') if pointer else ():
        key = raw.replace('~1', '/').replace('~0', '~')
        obj = obj[int(key)] if isinstance(obj, list) else obj[key]
    return obj


def measure_all(gate, texts, size):
    """个别无效图片或文稿不能使同批其他消息的结果遗失。"""
    texts = sorted(set(texts))
    unavailable = {}

    def measure(group):
        try:
            gate.measure_bodies(group)
        except (gate.GateError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            if len(group) == 1:
                unavailable[group[0]] = type(exc).__name__ + ' ' + str(exc).splitlines()[0]
                return
            pivot = len(group) // 2
            measure(group[:pivot])
            measure(group[pivot:])

    for start in range(0, len(texts), size):
        measure(texts[start:start + size])
        print('整稿实测进度', min(start + size, len(texts)), '/', len(texts), file=sys.stderr, flush=True)
    equations = sorted({(tex.strip(), kind == 'display')
                        for text in texts for kind, tex in gate.maths(text)})
    result = gate.measure_widths(equations)
    if result is None or any(len(result[w]) != len(equations) for w in gate.WIDTHS):
        raise RuntimeError('原逐式四宽未获得完整测量')
    for index, key in enumerate(equations):
        gate._MEASURED[key] = {str(w): result[w][index] for w in gate.WIDTHS}
    return unavailable, equations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('installed', 'candidate', 'published', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--batch', default=300, type=int)
    args = parser.parse_args()
    installed, candidate, published, output = (getattr(args, name).resolve()
                                              for name in ('installed', 'candidate', 'published', 'output'))
    if args.batch < 1 or output.is_relative_to(installed) or output.is_relative_to(candidate):
        parser.error('批量须为正数，证据须在两个检出之外')
    output.mkdir()
    gate_path = candidate / '发送闸门.py'
    gate = module(gate_path, 'article21_gate')
    planner = module(candidate / '发送闸门/逐日备课.py', 'article21_planner')
    gate.ROOT = installed
    reg = gate.registry()
    rules = gate.rules()
    by_material = {m['materialId']: m for m in reg['materials']}
    published_raw = published.read_bytes()
    rows = json.loads(published_raw)
    files = {}
    for row in rows:
        name = row['file']
        if name not in files:
            data = (installed / name).read_bytes()
            files[name] = (sha(data), json.loads(data))
        fingerprint, obj = files[name]
        if (fingerprint != row['sourceSHA256'] or pointer_value(obj, row['pointer']) != row['text']
                or sha(row['text'].encode()) != row['valueSHA256']):
            raise ValueError('发布字段和实际来源不一致 ' + name + row['pointer'])
    plans = [planner.build_day(installed, day, gate) for day in range(1, 31)]
    texts = [row['text'] for row in rows] + [item['body'] for plan in plans for item in plan['items']]
    unavailable, equations = measure_all(gate, texts, args.batch)

    def width_detail(text):
        if text in unavailable:
            return {}, ['F11'], unavailable[text]
        hits, _ = gate.check_width(text)
        return gate._FULL_WIDTH[text], sorted({h['code'] for h in hits}), None

    field_details = []
    for row in rows:
        width, flags, error = width_detail(row['text'])
        field_details.append(dict(file=row['file'], pointer=row['pointer'], sha256=row['valueSHA256'],
                                  days=sorted({m['day'] for m in row['materials']}),
                                  widths=width, codes=flags, renderError=error))
    message_details = []
    for plan in plans:
        for item in plan['items']:
            text, kind = item['body'], item['kind']
            material = by_material.get(item['material_id'])
            originals = gate.original_sentences(reg, material) if kind == '净题' and material else ()
            figures = (gate.question_figures(material) if kind in ('净题', '接手题')
                       else gate.figure_registry(reg, material))
            hits = gate.check_generic(text, rules, originals) + gate.check_images(text, figures, kind)
            width, flags, error = width_detail(text)
            codes = sorted(set(flags) | {h['code'] for h in hits if h['code'] in
                                         ('F03', 'F04', 'F05', 'F06', 'F09', 'F12')})
            message_details.append(dict(day=plan['day'], name=item['filename'], kind=kind,
                                        source=item['source'], stage=item['stage'],
                                        sha256=item['body_sha256'], widths=width,
                                        imageRefs=len(gate.images(text)), codes=codes, renderError=error))

    def counts(details):
        return dict(total=len(details), displayChecksClear=sum(not d['codes'] for d in details),
                    rejected=sum(bool(d['codes']) for d in details),
                    renderErrors=sum(bool(d['renderError']) for d in details),
                    codes=dict(sorted(Counter(code for d in details for code in d['codes']).items())),
                    wholeBodyWidthFindings={str(w): sum(
                        r[1] > r[0] or any(r[2:]) for d in details if (r := d['widths'].get(str(w))))
                        for w in gate.WIDTHS})

    detail = encoded(dict(fields=field_details, messages=message_details))
    (output / '逐项显示读回.json.gz').write_bytes(gzip.compress(detail, mtime=0))
    source_hashes = {name: value[0] for name, value in files.items()}
    source_hashes.update({gate.OPENING.format(day): sha((installed / gate.OPENING.format(day)).read_bytes())
                          for day in range(1, 31)})
    source_hashes[gate.REGISTRY] = sha((installed / gate.REGISTRY).read_bytes())
    images = {}
    for text in set(texts):
        for _, name, _ in gate.images(text):
            path = (installed / name).resolve()
            images[name] = sha(path.read_bytes()) if path.is_relative_to(installed) and path.is_file() else None
    summary = dict(publishedSHA256=sha(published_raw), sourceFiles=source_hashes, referencedImageSHA256=images,
                   gateSHA256=sha(gate_path.read_bytes()),
                   layoutSHA256=sha((candidate / '发送闸门/完整正文排版.py').read_bytes()),
                   katexPackFileSHA256=sha(gate.KATEX.read_bytes()),
                   chromium=subprocess.check_output([gate.chrome_path(), '--version'], text=True).strip(),
                   pandoc=subprocess.check_output(['pandoc', '--version'], text=True).splitlines()[0],
                   positiveMeans='仅上述显示检查过。释放仍须实际日、节、准入、双审及封存。',
                   fieldsWidthOnly=counts(field_details), plannedMessagesDisplay=counts(message_details),
                   distinctBodies=len(set(texts)), distinctEquations=len(equations),
                   dayCounts={str(plan['day']): counts([d for d in message_details if d['day'] == plan['day']])
                              for plan in plans},
                   perEquation={str(w): dict(overflow=sum(r[str(w)][0] > r[str(w)][1] for r in gate._MEASURED.values()),
                                             parseError=sum(r[str(w)][0] == -1 for r in gate._MEASURED.values()))
                                for w in gate.WIDTHS},
                   detailUncompressedSHA256=sha(detail))
    (output / '全期显示汇总.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: summary[key] for key in ('fieldsWidthOnly', 'plannedMessagesDisplay', 'perEquation')},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
