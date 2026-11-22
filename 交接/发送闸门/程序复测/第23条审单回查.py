"""只读回查原审查端，复用候选的审查包与原生验签入口。"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True


def load_gate(root):
    spec = importlib.util.spec_from_file_location('gate831_review_readback', root / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


def original_packet(gate, draft, report):
    seal = gate.last_saved_seal(draft.parent)
    item = next((row for row in seal.get('items', []) if row['草稿'] == gate.rel(draft)), None)
    gate.need(item is not None, 'Git 中没有这份草稿的原封存')
    item = gate.recover_original_packets(item)
    report_name = gate.rel(report)
    row = next((r for r in item['审查'] + item.get('补审', []) if r['file'] == report_name), None)
    gate.need(row and row['sha256'] == gate.sha_file(report), '审单未在原封存绑定或原字节有变')
    if report_name in item['原签审查包']:
        encoded = item['原签审查包'][report_name]
    else:
        encoded = row['审查包']
    return gate.decode_review_packet(encoded)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--候选', required=True, type=Path)
    cli.add_argument('--草稿', required=True, type=Path)
    cli.add_argument('--审单', required=True, type=Path)
    cli.add_argument('--端', required=True, choices=('GPT', 'Claude'))
    cli.add_argument('--原封存', action='store_true', help='使用 Git 原封存内的整稿原签或补审原包')
    args = cli.parse_args()

    root = args.候选.resolve()
    gate = load_gate(root)
    result = dict(原端通过=False)
    try:
        draft, raw, _, body = gate.read_draft(root / args.草稿)
        report = root / args.审单
        gate.need(report.is_file() and not report.is_symlink() and report.resolve().parent == draft.parent.resolve()
                  and report.suffix == '.json'
                  and report.name.startswith((draft.stem + '.审查-', draft.stem + '.补审-')),
                  '审单须是同稿旁的普通 JSON 文件')
        report_bytes = report.read_bytes()
        review = json.loads(report_bytes.decode('utf-8-sig'))
        gate.need(isinstance(review, dict), '审单须为 JSON 对象')
        result.update(草稿=gate.rel(draft), 草稿SHA256=gate.sha_text(raw),
                      审单=gate.rel(report), 审单文件SHA256=gate.sha_bytes(report_bytes),
                      审单JSON_SHA256=gate.evidence.digest(review), 审单草稿SHA256=review.get('草稿SHA256'))
        if args.原封存:
            packet = original_packet(gate, draft, report)
            gate.need(packet['草稿'] == gate.rel(draft) and packet['草稿SHA256'] == result['草稿SHA256']
                      and packet['正文'] == body and packet.get('正文有序附件', []) == gate.attachment_manifest(body),
                      '本次草稿、正文或有序附件已偏离原签')
        else:
            gate.need('补审依据' not in review, '补审回查请使用已保存的原封存')
            packet = gate.make_packet(draft, review.get('审查序号', 1), review['考核池长度'])
        result['审查包SHA256'] = gate.evidence.digest(packet)
        observed, problems = gate.verify_review_file(report, review, packet, args.端)
        if problems:
            result['原因'] = [x['msg'] for x in problems]
        else:
            gate.need(gate.sha_file(draft) == result['草稿SHA256']
                      and gate.sha_file(report) == observed['sha256'] == result['审单文件SHA256'],
                      '回查期间草稿或审单变化')
            result.update(原端通过=True, 端=args.端, 实际型号=review['模型'], 实际强度=review['强度'],
                          原端审查号=review['宿主审查号'], 原端运行=observed['runId'],
                          原端挑战=observed['challengeId'])
    except (gate.GateError, gate.evidence.EvidenceError, OSError, TypeError, ValueError, KeyError) as exc:
        result['原因'] = [str(exc)]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(not result['原端通过'])


if __name__ == '__main__':
    sys.exit(main())
