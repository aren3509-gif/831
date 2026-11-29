#!/usr/bin/env python3
"""把闸门审查包转成审查子代理好读的任务文件：条文去重成编号表，逐项只列条文编号。

审查包原样另存，审查者以审查包为准；本文件只是阅读顺序，不增减任何问题或条文。
用法：python3 -B 审查任务.py 审查包.json 任务.md
      python3 -B 审查任务.py --合并 任务.md 包1.json 包2.json …   # 同一位审查者连审几条，条文表只出现一次
"""
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote


REPO_ROOT = Path(__file__).resolve().parents[3]
IMAGE = re.compile(r'!\[([^\]]*)\]\(([^)]*)\)')


def body_and_figures(packet, repo_root, out, assets):
    body = packet['正文']
    manifest = packet.get('正文有序附件')
    if not manifest:
        if '正文阅图要求' in packet:
            raise ValueError('正文阅图任务缺有序附件')
        return ['## 正文（逐字）', '', '````', body, '````', '']
    matches = list(IMAGE.finditer(body))
    if [(m.start(), m.end()) for m in matches] != [(row['start'], row['end']) for row in manifest]:
        raise ValueError('正文附件位置与原包不符')
    points = [point['id'] for point in packet['逐处'] if point['kind'] == '图']
    if '正文阅图要求' in packet and len(points) != len(manifest):
        raise ValueError('正文附件没有一一对应的图检查点')
    fragments, links = [], []
    cursor = 0
    for index, (match, row) in enumerate(zip(matches, manifest)):
        relative = Path(row['path'])
        source = repo_root / relative
        if relative.is_absolute() or '..' in relative.parts or not source.resolve().is_relative_to(repo_root) or source.is_symlink():
            raise ValueError('附件不在原检出的普通文件中：' + str(relative))
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != row['sha256']:
            raise ValueError('附件字节与原包指纹不符：' + str(relative))
        suffix = source.suffix.lower()
        if not re.fullmatch(r'\.[a-z0-9]{1,8}', suffix):
            raise ValueError('附件没有可用的图片扩展名：' + str(relative))
        target = Path(out.name + '.附件') / (digest + suffix)
        assets[target] = data
        href = quote(target.as_posix())
        fragments.extend((body[cursor:match.start(2)], href))
        cursor = match.end(2)
        point = points[index] if len(points) == len(manifest) else '图 %d' % (index + 1)
        links.append(f'- [{point} 打开出站图原件]({href})')
    fragments.append(body[cursor:])
    return ['## 正文（原位置附图）', '', ''.join(fragments), '', '## 正文有序附件', '',
            packet.get('正文阅图要求', '依原包逐图核对出站原件。'), '', *links,
            '', '````json', json.dumps(manifest, ensure_ascii=False, indent=1), '````', '']


def write_task(out, lines, assets):
    for relative, data in assets.items():
        path = out.parent / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError('任务附件不能写入符号链接：' + str(path))
        try:
            with path.open('xb') as destination:
                destination.write(data)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError('任务附件原件已有不同内容：' + str(path))
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main(packet_path, out_path, *, repo_root=REPO_ROOT):
    out, assets = Path(out_path), {}
    d = json.loads(Path(packet_path).read_text(encoding='utf-8'))
    clauses, index = [], {}
    for it in d['逐项']:
        for c in it['条文']:
            if c['原文'] not in index:
                index[c['原文']] = 'L%04d' % (len(clauses) + 1)
                clauses.append((index[c['原文']], c['文件'], c['原文']))
    lines = ['# 审查任务（由审查包生成，原包：%s）' % Path(packet_path).name, '',
             '草稿：%s　类型：%s　写稿人：%s　草稿SHA256：%s' % (d['草稿'], d['类型'], d['写稿人'], d['草稿SHA256']),
             '考核池长度：%s　考核池前缀SHA256：%s' % (d['考核池长度'], d['考核池前缀SHA256']), '',
             '## 作答要求', '', d['作答要求'], '', d.get('本条作答要求', ''), '']
    lines += body_and_figures(d, repo_root, out, assets)
    if d.get('学生原答'):
        lines += ['## 学生原答', '', '````', d['学生原答'], '````', '']
    if d.get('分条独审依据'):
        lines += ['## 分条独审依据', '', '````json', json.dumps(d['分条独审依据'], ensure_ascii=False, indent=1), '````', '']
    lines += ['## 逐项（每项都要答）', '']
    for it in d['逐项']:
        ids = sorted({index[c['原文']] for c in it['条文']})
        lines += ['### %s　锚节：%s　可不适用：%s' % (it['id'], it['锚节'], '是' if it['可不适用'] else '否'), '',
                  it['问题'], '', '条文：' + '、'.join(ids), '']
    lines += ['## 逐处（每处都要答）', '']
    for x in d['逐处']:
        lines.append('- %s｜%s｜%s' % (x['id'], x['kind'], x['text']))
    lines += ['', '## 考核两段', '']
    for c in d['考核']:
        lines.append('- %s：%s' % (c['id'], c['片段']))
    lines += ['', '## 公共条文目录（考核引用编号用）', '', '````json',
              json.dumps(d['公共条文目录'], ensure_ascii=False, indent=0), '````', '',
              '## 条文全文（去重编号）', '']
    for lid, file, text in clauses:
        lines.append('%s［%s］%s' % (lid, file, text))
    write_task(out, lines, assets)
    print(len(clauses), sum(len(t) for _, _, t in clauses))


def merged(out_path, packets, *, repo_root=REPO_ROOT):
    """几份审查包合成一个任务：公共条文表只列一次，每条稿件各自一节（问题、锚节、逐处、考核、要写的审单路径另给）。"""
    out, assets = Path(out_path), {}
    clauses, index, parts = [], {}, []
    for packet_path in packets:
        d = json.loads(Path(packet_path).read_text(encoding='utf-8'))
        for it in d['逐项']:
            for c in it['条文']:
                if c['原文'] not in index:
                    index[c['原文']] = 'L%04d' % (len(clauses) + 1)
                    clauses.append((index[c['原文']], c['文件'], c['原文']))
        lines = ['# 稿件 %s（审查包 %s）' % (d['草稿'], Path(packet_path).name), '',
                 '类型：%s　写稿人：%s　草稿SHA256：%s　考核池长度：%s　考核池前缀SHA256：%s' %
                 (d['类型'], d['写稿人'], d['草稿SHA256'], d['考核池长度'], d['考核池前缀SHA256']), '',
                 d.get('本条作答要求', ''), '']
        lines += body_and_figures(d, repo_root, out, assets)
        if d.get('学生原答'):
            lines += ['## 学生原答', '', '````', d['学生原答'], '````', '']
        if d.get('分条独审依据'):
            lines += ['## 分条独审依据', '', '````json', json.dumps(d['分条独审依据'], ensure_ascii=False, indent=1), '````', '']
        lines += ['## 逐项', '']
        for it in d['逐项']:
            ids = sorted({index[c['原文']] for c in it['条文']})
            lines += ['### %s　锚节：%s　可不适用：%s' % (it['id'], it['锚节'], '是' if it['可不适用'] else '否'), '',
                      it['问题'], '', '条文：' + '、'.join(ids), '']
        lines += ['## 逐处', ''] + ['- %s｜%s｜%s' % (x['id'], x['kind'], x['text']) for x in d['逐处']]
        lines += ['', '## 考核两段', ''] + ['- %s：%s' % (c['id'], c['片段']) for c in d['考核']] + ['']
        parts.append('\n'.join(lines))
        catalog, rule = d['公共条文目录'], d['作答要求']
    head = ['# 合并审查任务（%d 条稿件；每条各写一份审单，互不影响）' % len(packets), '', '## 作答要求（各条通用）', '', rule, '']
    tail = ['## 公共条文目录（考核引用编号用）', '', '````json', json.dumps(catalog, ensure_ascii=False, indent=0), '````', '',
            '## 条文全文（去重编号，各稿共用）', ''] + ['%s［%s］%s' % c for c in clauses]
    write_task(out, head + parts + tail, assets)
    print(len(packets), len(clauses), sum(len(c[2]) for c in clauses))


if __name__ == '__main__':
    if sys.argv[1] == '--合并':
        merged(sys.argv[2], sys.argv[3:])
    else:
        main(*sys.argv[1:3])
