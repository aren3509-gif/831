"""在固定无远端检出用原命令录入新说明逐对核查，导出精确的五条追加。"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys


BASE = '8f6a9876fafa8f21fe87479dbf68d5ee63b3397e'
GUIDE = '发送闸门/说明.md'
TARGET = '发送闸门/追加/对照确认.json'
CHECKS = ('F12', 'F16', 'F17', 'F26')
SUBJECT = '3cfbd6-507337469d99ac8b'
SECTIONS = ('## 首次接手与开课', '## 每条消息如何发送', '## 审查来源、考核和上课端验证', '## 规则变化、交接和日结')
SIGNER = 'GPT Codex（说明协作撰写及本次逐项对照复核）'
REASON = '可见正文、段首承上及先小结后段尾走F16。随文或同教稿后续配图走F12，保持原图身份和实际呈现。净题原图走F17。已审正文和配图按F26核原审单，合并小结同一正文和放行号。'

# 对固定提交原文逐对核读后填写。编号绑定原文及其来源文件。
DECISIONS = {
    'a54ff1-a2cad01da8918f9b': '现行完成条件另要非作者审查、主控核实物和安装读回。本处普通消息及配图的审单和发送用法不授整批验收。',
    'a54ff1-db13f6ed5aebf4e5': '精确字节复用、作者与独审分立适用于现有教学稿和改动。本处原图、原稿顺序与原审单许可仍照该规范核对。',
    'a54ff1-c8f3c9bd78c192ff': 'GPT 执行入口要求取/核、本端审、按编号与图位发送并回读。新增说明细化有字讲课、同段图位及小结放行。',
    '6ebdb6-c8f3c9bd78c192ff': 'Claude 同步入口规定通过同一闸门和本端审查，新增的段首、配图和同号小结照同一取核标准。',
    '34e390-40ae6c8bf971e267': '仍实际显示并用文字解释轴、单位、变量和图意。配图可随已审正文或从本章后续登记块取，答案图的冻结和阶段限制仍适用。',
    '34e390-041ecadf5096b9c7': '此条要求主控验原文、实际产物和装后证据，新增说明登记发送方式，学科与整批验收继续各取实证。',
    '34e390-b9e073fc0da6811e': '此条按难度安排审查资源、复用同字节和保必要审查。配图与合并小结的审查按各原型别执行。',
    '606fff-0600f8c8e392abda': '模型升降和确定性核验须保数学、图义、教学实审。新文字检测及图片队列只负责可见正文与呈现，图义仍独审。',
    '2ce56e-c8f3c9bd78c192ff': '协作入口要求取核、本人端独审、照编号与图位投递及回读；本处补充同一登记课段内的真实发送次序。',
    'a6dbb5-c8f3c9bd78c192ff': '讲课框架的闸门说明仍要求来源、双审、编号与后续回读。配图单取和一条小结均依该路径。',
    'a6dbb5-b8006871670433cc': '看图提示及原图仍相邻，课件解释轴、单位与图意。辅助图随后可作为已审同章图块取，正文证明保留。',
    'a6dbb5-36f51cf430972964': '本条检查公式显示、全中文和前文图后文次序。先正文后同目标登记配图保序，原图仍须实际显示且解释。',
    '508cc1-5f00ac58c4b779da': '维护端亲改、自审并另请非作者实审继续适用。此说明用法复核仅登记受影响的检查和章节。',
    '3f2b8d-52864a8a85cddec7': '课中讲法变动和日结记账仍按原事实接口。小结与段尾合并只改变一条已审教学消息组织，逐输出、冻结和事务保真仍逐项做。',
    '3f2b8d-5edd20b623523c5f': '备课须查图数据、实际呈现和轴说明。新增配图取用须先讲解，照片答案图仍受原作答冻结阶段保护。',
    '3f2b8d-7982de9139c1229f': '内容走查、授权、前置、逐输出、冻结和图/数学审查均继续按原条件。本处合并小结和补发图不改变相应准入。',
    'e259a1-83f77efb5ebc7bcd': '课堂发送前仍按段型并只取已过闸双审的准入材料。讲解后才取配图及小结是这一入口内的前置要求。',
    '1d2391-2fdb71ab6fc7f9f7': '历史R5教案与当前运行账边界、三表命中和自动日结保持。新增的是课堂消息放行细节，运行事实仍取原账。',
    '9e963d-fe51245432aa13a9': '历史索引只定位来源且不输出课堂内容；当前教学用原准入及双审封存。净题原图仍只取登记且满足本次保护条件者。',
    '3cfbd6-bd73240868ad3ff6': '同节表头定义消息类型、备课审查和使用路径；新增段落对应既有行所涵盖的讲解、图与小结。',
    '3cfbd6-e95973c0bfa9ba1c': '已审讲解、净题、规范答卷和小结全部维持双审封存；同一小结成品先小结后段尾，原题图仍只准登记原图。',
    '3cfbd6-2c67b4962cbe384d': '现场新写重讲、补救等仍按核的一份独审，取原成品仍双审；讲解更改为可见文字不改变消息类型和审查数量。',
    '3cfbd6-faf6843d2d3dfaf4': '照片核答是一份带原图独审，文字纯判定有严格例外。新增的是讲解图和合并小结用法，核答门和原话绑定继续适用。',
    '3cfbd6-4d69de8ba86e40a3': '无需审的自动接手报告和纯事务须用可信事实与模板。配图和小结仍归教学成品，仍按原类审查及放行。',
    '3cfbd6-e9c6fea837684b42': '正文、次序和适用检查变化仍须重审重封，已封存材料只用取。新增段尾组织和登记配图均走这套顺序。',
    '3cfbd6-c94e3ea7c5b80645': '取核逐条连续编号、写远端日志并核实际投递。合并小结作为唯一正文有一个编号，独立配图为已登记另一条且须核上图回执。',
    '3cfbd6-fd559b2c2173be02': '独立运行、作者、稿哈希、分项论据和考核仍完整绑定，单发图和合并小结按普通审查验证。',
    'a4acf1-fd38b27a0855d3cd': '附录A第一段从头讲起，其后承接前一明确结论。新增下一段承上的可见正文检查落实同一段首结构。',
    '581863-fb4ac1198e5c43c1': '重要讲解保作者和独审分开，新增可见文字检查与登记图取用依原独审。',
    '581863-c387a93e212583b5': '主控仍读实际稿件、落点及实物，登记说明与逐项对照输出自身不授整体采纳。',
    '581863-651c67294d2758a5': '原条要求如实记录能力不可用并续做必要核验；新增内容仍照原图回执和既有独审门执行。',
    '581863-2319ebf830a235f6': '学科原文和推导仍由主控核，并按风险做独立复核；有字正文检查仅控制呈现和流程。',
    '581863-0bd45b1893b48f06': '此维护义务涉及修改自审、非作者独审和正式验收后推送；新增说明对照只确定现有执行落点。',
    '581863-0d93a0492c4e1d9d': '示意/精确图和四宽仍按内容核，原图仍实显再发下一条，独练继续排除任何解题提示。',
    '581863-859905459dba1118': '这是模型和独审不可用情形的分类。新增说明不赋予课堂宿主或独审在缺回执状态的放行路径。',
    '581863-b1f7da8708c318b7': '此项是额度或工具中断的触发。顺序约束和原图回读在实际重试中仍走原保真与待核逻辑。',
    '581863-a993895081cebc89': '作者和本端审查独立；封存双审与现场相应审查数照常，合并小结或独立登记配图仍是已审产品。',
    '581863-be35f2624645f76f': '必要独审、当前活动与已封存稿顺序照常。先讲解再取同目标图，继续后取小结，均细化此原顺序。',
    '581863-fc903d3790452632': '作者自报或模型档位仍不能作为课前证据。登记后的课堂文本、双审和实际显示仍取原回执。',
    '581863-8a789b56a05dfe66': '登记图仍逐张嵌入各自绑定编号的实际消息并读回，先配好文字解释、完整推导和四宽。单独取图仍有当前消息的内嵌原图。',
    '581863-bf7693db3bac73ce': '实际内嵌登记图并读轴、变量和闭合仍照用；新增说明要求文字正文，图只说明而不承担独立推导。',
    'cd5bfa-8b896b2459d1f2b8': 'S28防止用自报、额度中断、只有摘要或他系统通过代验。说明和对照登记不代主控实际取用及可信审查。',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    root, output = args.checkout.resolve(), args.output.resolve()
    assert root.is_relative_to('/tmp') and not output.is_relative_to(root)
    output.mkdir(parents=True, exist_ok=True)

    def git(*argv):
        return subprocess.check_output(['git', '-C', root, *argv])

    spec = importlib.util.spec_from_file_location('guide_confirmation', root / '发送闸门.py')
    g = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = g
    assert not git('remote') and git('rev-parse', 'HEAD').decode().strip() == BASE and not git('status', '--porcelain')
    spec.loader.exec_module(g)
    event_log = []

    def command(*argv):
        ran = subprocess.run([sys.executable, '-B', '发送闸门.py', *argv], cwd=root,
                             capture_output=True, text=True)
        event_log.append(dict(参数=argv, 退出码=ran.returncode, 标准输出=ran.stdout, 标准错误=ran.stderr))
        assert ran.returncode == 0, ran.stdout + ran.stderr
        return ran.stdout

    before_raw = (root / TARGET).read_bytes()
    before = json.loads(before_raw)
    before_hash = g.sha_bytes(before_raw)
    assert len(before['items']) == 4171 and before_hash == '5c7f4f50ccdad3dab92d03be3fde22df0a062dd9f0222c167740d20c27212863'
    section_ids = ['SEC:' + GUIDE + '｜' + k for k in SECTIONS]
    problems = [(p, x['id']) for p,x in g.mapping_problems()]
    assert set(problems) == {('未确认', SUBJECT), *[('节指纹变化未确认', s) for s in section_ids]}, problems
    source_before = git('show', 'HEAD^:' + GUIDE)
    source_after = (root / GUIDE).read_bytes()
    monitor = g.rules()['监控']
    old_items = g.monitored_file_items(GUIDE, source_before.decode(), monitor)
    new_items = g.monitored_file_items(GUIDE, source_after.decode(), monitor)
    old_fps = g.confirmations()
    new_fps = g.section_fps()
    section_audit = []
    for title, sid in zip(SECTIONS, section_ids, strict=True):
        earlier = [x for x in old_items if x['section'] == title]
        current = [x for x in new_items if x['section'] == title]
        assert [x for x in current if x['id'] != SUBJECT] == earlier
        old_fp = g.evidence.digest([g.sha_bytes(source_before), [x['fp'] for x in earlier]])
        assert old_fps[sid]['fp'] == old_fp and old_fp != new_fps[sid[4:]]
        section_audit.append(dict(id=sid, 旧指纹=old_fp, 新指纹=new_fps[sid[4:]],
                                  原条目数=len(earlier), 当前条目数=len(current), 既有条文逐字同序=True))
    subject, = [x for x in new_items if x['id'] == SUBJECT]
    candidates = g.conflict_candidates(subject, CHECKS)
    assert {x['id'] for x in candidates} == set(DECISIONS) and len(candidates) == len(DECISIONS)
    assert not [x['id'] for x in candidates if g.obligation_conflicts(subject,x)]
    command('对照表','--未确认')
    dispositions = [arg for x in candidates for arg in ('--冲突处置', x['id']+'=不冲突，'+DECISIONS[x['id']])]
    command('确认对照', SUBJECT, '--检查', ','.join(CHECKS), '--理由', REASON, '--确认人', SIGNER, *dispositions)
    for sid in section_ids:
        command('确认对照',sid,'--确认人',SIGNER)
    assert not command('对照表','--未确认').strip()
    assert not g.mapping_problems()
    after_raw = (root / TARGET).read_bytes()
    after = json.loads(after_raw)
    added = after['items'][len(before['items']):]
    assert [x['id'] for x in added] == [SUBJECT, *section_ids]
    assert after['items'][:len(before['items'])] == before['items']
    assert before_raw.endswith(b']}\n') and after_raw == before_raw[:-3] + b',' + g.evidence.encoded(added)[1:] + b'}\n'
    assert (root / GUIDE).read_bytes() == source_after
    assert git('diff','--name-only','-z').decode().split('\0') == [TARGET,'']
    delta = dict(基准提交=BASE, 目标=TARGET, 追加前SHA256=before_hash, 追加前条数=len(before['items']),
                 追加后SHA256=g.sha_bytes(after_raw), 追加后条数=len(after['items']), 新行=added)
    report = dict(基准提交=BASE, 说明SHA256=g.sha_bytes(source_after), 说明前像SHA256=g.sha_bytes(source_before),
        逐对=[dict(id=x['id'],文件=x['file'],节=x['section'],原文SHA256=x['fp'],理由=DECISIONS[x['id']]) for x in candidates],
        节前后像=section_audit, 前置待确认=problems, 原命令=event_log, 原历史字节前缀保留=True,
        只有对照文件变化=True, 原门确认后待处理=0, 追加成品定位=str(root/TARGET), 追加成品SHA256=delta['追加后SHA256'])
    for name, value in [('新说明对照确认增量.json',delta), ('新说明对照确认日志.json',report)]:
        (output/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    print(delta['追加后SHA256'])


if __name__ == '__main__':
    main()
