"""正式独审先交学生图文，再以同一人首次顺读原件领取后卷。"""
import json
import os
from pathlib import Path
import re
import shlex
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from uuid import uuid4
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile


正文文件 = '学生正文.md'
禁止冷读夹带 = re.compile(r'他稿|他审|别稿|其他稿|其他审|另一稿|另一审|判词|审查包|正式回执|独审回执|考核')


def 逐件摘要(gate, 文件):
    return {名: gate.sha_bytes(数据) for 名, 数据 in 文件.items()}


def 学生图文(gate, roles, 本次):
    正文 = 本次['正文']
    图序 = 本次['附件顺序']
    图名 = iter(项['包内文件'] for 项 in 图序)
    可见正文 = gate.IMAGE.sub(lambda 图: f'![{图[1]}]({quote(next(图名))})', 正文)
    gate.need([目标 for _, 目标, 是图 in roles.local_links(可见正文) if 是图]
              == [项['包内文件'] for 项 in 图序], '学生正文实际图序与本稿附件不同')
    文件 = {正文文件: 可见正文.encode('utf-8')}
    for 来源, 项 in zip(本次['正文附件'], 图序, strict=True):
        实物 = gate.ROOT / 来源['path']
        gate.need(实物.resolve() == 实物 and 实物.is_file(), '首读图须为仓内普通出站图')
        数据 = 实物.read_bytes()
        gate.need(gate.sha_bytes(数据) == 项['SHA256'], '首读图字节发生变化：' + 实物.name)
        文件[项['包内文件']] = 数据
    return 文件


def 冻结(gate, 索引, 类型, 数据, 草稿摘要):
    已有 = gate.review_event(索引, 类型)
    gate.need(已有 is None or 已有[1] == 数据, '仓外已保全不同字节，不能改件：' + 类型)
    if 已有 is None:
        gate.append_review_event(索引, 类型, 数据, {'草稿SHA256': 草稿摘要})


def 首读索引(gate, roles, 本次, packet, 接收者):
    组号 = gate.evidence.digest(roles.独审派发组(本次, packet))
    别名 = {gate.cold.name_key(值) for 值 in 接收者.values()}
    return [本次['路径'].with_name(f'.独审首读-{组号}-{gate.sha_text(名)}.json') for 名 in sorted(别名)]


def 首读登记(gate, 索引, 绑定, 首读):
    条目 = [gate.review_event(项, 'blind-assigned') for 项 in 索引]
    已有 = [json.loads(项[1]) for 项 in 条目 if 项 is not None]
    if not 首读:
        gate.need(len(已有) == len(索引), '本审者尚未登记并取得本卷学生首读材料')
    登记 = 已有[0] if 已有 else {**绑定, '派工号': uuid4().hex}
    gate.need(登记.get('派工号') and all(登记.get(键) == 值 for 键, 值 in 绑定.items())
              and all(项 == 登记 for 项 in 已有), '首读登记与本稿、审查序号、材料或稳定号和会话不一致')
    if 首读:
        数据 = gate.review_record_bytes(登记)
        for 项 in 索引:
            冻结(gate, 项, 'blind-assigned', 数据, 绑定['草稿哈希'])
    return 登记


def 交付路径(gate, 登记, 名, output, 已交):
    仓外 = gate.review_ledger_path().with_name(gate.review_ledger_path().name + '-派工')
    默认 = 仓外 / 登记['派工号'] / (名 + '.zip')
    原路径 = Path(output).absolute() if output is not None else Path(已交['ZIP']) if 已交 else 默认
    目标 = 原路径.resolve()
    gate.need(目标 == 原路径 and 目标.suffix.lower() == '.zip' and not 目标.is_relative_to(gate.ROOT)
              and not 目标.is_relative_to(gate.review_ledger_path()), '独审材料只可输出到仓外普通 ZIP')
    gate.need(已交 is None or str(目标) == 已交['ZIP'], '同一阶段已绑定其他 ZIP，须用原输出路径重试')
    return 目标


def 核对ZIP(gate, 目标, 文件):
    gate.need(目标.resolve() == 目标 and 目标.is_file(), '已派发的原 ZIP 缺失或被替换：' + str(目标))
    try:
        with ZipFile(目标) as 归档:
            成员 = 归档.infolist()
            gate.need([项.filename for 项 in 成员] == list(文件) and all(
                not 项.is_dir() and (项.external_attr >> 16) & 0o170000 != 0o120000 for 项 in 成员)
                      and all(归档.read(名) == 数据 for 名, 数据 in 文件.items()),
                      '已派发的 ZIP 内正文、附件、顺序或其他字节发生变化：' + str(目标))
    except (BadZipFile, RuntimeError) as 错误:
        raise gate.GateError('已派发的原 ZIP 损坏：' + str(目标)) from 错误


def 发布(gate, 目标, 文件):
    if not 目标.exists() and not 目标.is_symlink():
        目标.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with NamedTemporaryFile(prefix='.独审-', dir=目标.parent) as 暂存:
            with ZipFile(暂存, 'w', ZIP_DEFLATED) as 归档:
                for 名, 数据 in 文件.items():
                    归档.writestr(名, 数据)
            暂存.flush()
            try:
                os.link(暂存.name, 目标)
            except FileExistsError:
                pass
    核对ZIP(gate, 目标, 文件)


def 首读原件(gate, source, 登记):
    路径 = Path(source)
    gate.need(路径.is_file() and not 路径.is_symlink(), '本人顺读件须是普通原件文件')
    原件 = 路径.read_bytes()
    回执 = json.loads(原件)
    gate.need(isinstance(回执, dict) and set(回执) == set(登记) | {'实际顺序', '首个障碍'}
              and all(回执.get(键) == 值 for 键, 值 in 登记.items()),
              '本人顺读件与首读登记不符，须核对稿版、本人稳定号、会话和逐件材料')
    顺序 = 回执['实际顺序']
    步骤 = 顺序 if isinstance(顺序, list) else [顺序]
    gate.need(步骤 and all(isinstance(项, str) and 项.strip() for 项 in 步骤), '实际顺序须为非空文字或逐步文字列表')
    gate.need(isinstance(回执['首个障碍'], str) and 回执['首个障碍'].strip(), '首个障碍须写具体文字，无则填“无”')
    return 原件


def 冷读夹带字段(value):
    if isinstance(value, list):
        return {字段 for 项 in value for 字段 in 冷读夹带字段(项)}
    if not isinstance(value, dict):
        return set()
    return ({键 for 键 in value if 键 in {'逐项', '逐处', '发现的问题'} or 禁止冷读夹带.search(键)}
            | {字段 for 键, 内容 in value.items() if 键 not in {'学生材料SHA256', '输入SHA256'}
               for 字段 in 冷读夹带字段(内容)})


def 核冷读身份(gate, roles, 本次, 接收者):
    冷读包 = 本次['当前冷读包']
    if 冷读包 is None:
        return
    路径 = 本次['路径']
    别名 = {gate.cold.name_key(值) for 值 in 接收者.values()}
    已派 = roles.冷读派发登记(gate, 路径, 冷读包)
    gate.need(已派 is None or not 别名.intersection(已派['接收者'].values()), '独审接收者与本轮冷读派发身份相同')
    for 文件 in gate.cold.receipt_files(路径):
        回执 = json.loads(gate.review_file_bytes(文件))
        gate.need(isinstance(回执, dict), '冷读回执须为对象：' + 文件.name)
        if (回执.get('草稿SHA256') == 本次['绑定']['草稿哈希']
                and gate.cold.round_key(回执) == gate.cold.round_key(冷读包)):
            gate.need(not 别名.intersection(gate.cold.name_key(回执.get(键)) for 键 in ('冷读者', '冷读会话')),
                      '独审接收者与本轮冷读者或冷读会话相同')


def 准备后卷(gate, roles, 本次, 卡, packet, 原件):
    稿头 = 本次['稿头']
    作者 = {键: 稿头[键] for 键 in ('写稿人', '写稿会话', '写稿端', '备课端') if 稿头.get(键)}
    作者.update(草稿SHA256=本次['绑定']['草稿哈希'], 图文指纹=本次['绑定']['图文指纹'])
    卡['本人顺读原件SHA256'] = gate.sha_bytes(原件)
    卡['可见输入'].append({'材料': '本稿写稿身份', '包内文件': '写稿身份.json'})
    卡['执行动作'].extend([
        '正式审查完成前保持互盲。逐项或逐处判正文必改时，填本条内可唯一定位的“位置”（原句或带上下文的分句）；逐处可沿用本检查点位置，重复文字须消除歧义。',
        '每处正文必改写“最小改法”“复验标准”。本稿需双审时，主控取齐两份首次原件后运行“双审返修 原稿 --代号 首收代号1 --代号 首收代号2”。',
    ])
    文件 = roles.包内材料(gate, 本次, 卡, packet, '独审')
    if roles.首件文件 in 文件:
        越权 = 冷读夹带字段(json.loads(文件[roles.首件文件]))
        gate.need(not 越权, '本版通过的冷读首件含其他审稿材料字段：' + '、'.join(sorted(越权)))
    文件['写稿身份.json'] = roles.编码JSON(作者)
    return 文件


def 后卷命令(本次, packet, 接收者):
    参数 = ['python3', '-B', '发送闸门.py', '主控指令', '--稿', 本次['稿名'],
          '--派发', '独审', '--代号', 接收者['稳定号'], '--会话', 接收者['会话'],
          '--序号', str(本次['正式输入']['审查序号'])]
    if packet.get('补审依据'):
        参数.extend(('--补审', packet['补审依据']['问题']))
    return shlex.join([*参数, '--顺读件', '本人顺读原件.json'])


def dispatch(gate, 本次, tasks, packet, identities, output, source):
    roles = gate.load_module('发送闸门/分角色派工.py', 'gate831_role_dispatch')
    初领 = source is None
    草稿摘要 = 本次['绑定']['草稿哈希']
    with gate.evidence.checkout_lock(gate.ROOT):
        gate.need(本次['路径'].read_bytes() == 本次['原稿'].encode('utf-8')
                  and gate.rules_version() == 本次['绑定']['版本'], '独审派发前稿件或现行规则版本已变')
        卡 = roles.核验接收者(gate, tasks, 本次, packet, '独审', identities, prepared=True, 首读=True)
        gate.need(set(卡['接收者']) == {'稳定号', '会话'}, '独审须提供本人实际稳定号和独立会话')
        接收者 = {键: 值.strip() for 键, 值 in 卡['接收者'].items()}
        核冷读身份(gate, roles, 本次, 接收者)
        roles.核对当前正式包(gate, 本次, packet)
        学生文件 = 学生图文(gate, roles, 本次)
        索引 = 首读索引(gate, roles, 本次, packet, 接收者)
        绑定 = dict(本次['绑定'], 稿件=本次['稿名'], 审查序号=卡['审查序号'],
                  接收者=接收者, 学生材料SHA256=逐件摘要(gate, 学生文件))
        登记 = 首读登记(gate, 索引, 绑定, 初领)
        主索引 = 本次['路径'].with_name(f'.独审派工-{登记["派工号"]}.json')
        首读事件 = gate.review_event(主索引, 'blind-published')
        首读已交 = json.loads(首读事件[1]) if 首读事件 is not None else None
        if 初领:
            目标 = 交付路径(gate, 登记, '首读', output, 首读已交)
            roles.登记独审派发(gate, 本次, packet, 卡, locked=True)
            发布(gate, 目标, 学生文件)
            冻结(gate, 主索引, 'blind-published', gate.review_record_bytes({'ZIP': str(目标)}), 草稿摘要)
            return {'阶段': '首读', '接收者': 接收者, '交付ZIP': str(目标), '仅交付': list(学生文件),
                    '本人顺读件绑定': 登记, '后卷命令': 后卷命令(本次, packet, 接收者),
                    '指令': '只把学生正文和图片交给同一审者。按学生顺序读正文并逐张开图；照录绑定的各顶层字段，另写实际顺序和首个障碍，无障碍填“无”。'}
        gate.need(首读已交 is not None, '本审者首读材料尚未成功发布')
        核对ZIP(gate, Path(首读已交['ZIP']), 学生文件)
        原件 = 首读原件(gate, source, 登记)
        冻结(gate, 主索引, 'blind-reading', 原件, 草稿摘要)
        卡 = roles.核验接收者(gate, tasks, 本次, packet, '独审', identities, prepared=True)
        roles.登记独审派发(gate, 本次, packet, 卡, locked=True)
        卡['接收者'] = 接收者
        卡['阶段'] = '后卷'
        文件 = 准备后卷(gate, roles, 本次, 卡, packet, 原件)
        后卷事件 = gate.review_event(主索引, 'blind-formal')
        后卷已交 = json.loads(后卷事件[1]) if 后卷事件 is not None else None
        目标 = 交付路径(gate, 登记, '后卷', output, 后卷已交)
        if 后卷已交 is not None:
            gate.need(后卷已交['逐件SHA256'] == 逐件摘要(gate, 文件), '本版后卷材料已变，须保全原始后卷')
        发布(gate, 目标, 文件)
        冻结(gate, 主索引, 'blind-formal',
             gate.review_record_bytes({'ZIP': str(目标), '逐件SHA256': 逐件摘要(gate, 文件)}), 草稿摘要)
        return dict(卡, 交付ZIP=str(目标), 仅交付=list(文件))
