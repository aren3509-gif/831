"""数学二 e995076 主控指令的 handoffs / validate_handoffs 在 831 的适配。"""

from copy import deepcopy
import json
import os
import re
from pathlib import Path
import shlex
from tempfile import NamedTemporaryFile
from urllib.parse import quote, unquote, urlsplit
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile


责任人 = {'主控': '主控', '作者': '作者', '冷读': '新冷读者', '独审': '独立审查者'}
必填项 = ('责任人', '目标', '可见输入', '执行动作', '权限边界', '交付物', '通过条件', '退回处理')
冷读包文件 = '学生冷读包.json'
正式包文件 = '正式审查包.json'
首件文件 = '冷读首件.json'

# 数学二现行引用核对，按学生实际能看到的 Markdown 图序取路径。
INLINE_LINK = re.compile(r'!?\[[^\]\n]*\]\(\s*(?:<([^>]+)>|([^()\s]+(?:\([^()]*\)[^()\s]*)*))\s*\)')
INLINE_CODE = re.compile(r'(?P<ticks>`+).*?(?P=ticks)')


def local_links(text):
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', line)
        if marker:
            prefix, rest = marker.groups()
            if fence is None:
                fence = prefix
            elif prefix[0] == fence[0] and len(prefix) >= len(fence) and not rest.strip():
                fence = None
            continue
        if fence:
            continue
        for match in INLINE_LINK.finditer(INLINE_CODE.sub('', line)):
            url = match[1] or match[2]
            if not url or url.startswith(('#', '/', '\\')):
                continue
            link = urlsplit(url)
            if not link.scheme and link.path:
                yield number, unquote(link.path), match[0].startswith('!')


def 编码JSON(对象):
    return (json.dumps(对象, ensure_ascii=False, indent=1) + '\n').encode('utf-8')


def 附件顺序(附件):
    return [{'附件序号': 序号, '文件名': Path(项['path']).name, 'SHA256': 项['sha256'],
             '包内文件': f'附件/{序号:02d}-{Path(项["path"]).name}'}
            for 序号, 项 in enumerate(附件, 1)]


# 来源：math2/main 37f482c，工具/主控指令.py。
def card(role, target, inputs, actions, boundary, artifact, acceptance, retry):
    return {'责任人': role, '目标': target, '可见输入': inputs, '执行动作': actions, '权限边界': boundary,
            '交付物': artifact, '通过条件': acceptance, '退回处理': retry}


def 出包命令(命令, 草稿, *参数):
    return shlex.join(['python3', '-B', '发送闸门.py', 命令, 草稿, *参数])


def 材料来源(gate, 稿头):
    来源 = 稿头.get('来源') or '当场'
    if not 来源.startswith('材料 '):
        return [{'来源': 来源}]
    登记 = gate.registry()
    材料 = []
    for 定位 in 来源.split(gate.HANDOFF_JOIN):
        编号 = 定位.removeprefix('材料 ').split('｜', 1)[0]
        原件 = gate.material_by_id(登记, 编号)
        gate.need(原件, '作者派工找不到当前教学材料：' + 编号)
        材料.append({'来源': 定位, '教学登记': gate.REGISTRY, '材料编号': 编号})
    return 材料


def 审查序号(gate, 包, 指定序号):
    池 = gate.load_json(gate.ADD / '考核池.json')['items']
    长度 = 包.get('考核池长度')
    gate.need(type(长度) is int and 0 < 长度 <= len(池), '派工的正式审查包缺有效考核池长度')
    前缀 = 池[:长度]
    gate.need(包.get('考核池前缀SHA256') == gate.evidence.digest(前缀), '派工的正式审查包考核池已变')
    片段 = {行['id']: 行['片段'] for 行 in 前缀}
    for 序号 in (1, 2):
        if 指定序号 is not None and 序号 != 指定序号:
            continue
        抽取, _ = gate.canary_pick(包['草稿SHA256'], 序号, 长度)
        if 包.get('考核') == [dict(id=编号, 片段=片段[编号]) for 编号 in 抽取]:
            return 序号
    raise gate.GateError('派工的正式审查包考核片段与本稿或本次审查序号不同')


def 派工上下文(gate, draft_path, packet, cold_packet, packet_source, cold_source, packet_number, *, prepared=False):
    路径, 原稿, 稿头, 正文 = gate.read_draft(draft_path)
    路径 = 路径.resolve()
    gate.need(gate.review_folder(路径.parent) and 路径.suffix == '.md', '派工须选择实际备课稿或当场稿')
    稿名 = gate.rel(路径)
    日 = int(路径.parent.name[1:-1])
    类型, 阶段 = 稿头.get('类型'), 稿头.get('阶段') or '当日事务'
    gate.need(类型 and 正文.strip() and (not 稿头.get('天') or 稿头['天'].isdigit() and int(稿头['天']) == 日),
              '派工草稿缺类型、正文或稿头课程日与目录不同')
    规则版本 = gate.rules_version()
    附件 = gate.attachment_manifest(正文)
    绑定 = {'草稿哈希': gate.sha_text(原稿), '版本': 规则版本,
            '图文指纹': gate.evidence.digest({'正文': 正文, '附件': 附件})}
    需要冷读 = 类型 in gate.cold.COLD_TYPES
    总审数 = gate.required_reviews(类型, False, 路径.parent.parent == gate.PREP)
    正式输入 = None
    审查项 = []
    作答附件 = []
    if packet is not None:
        gate.need(isinstance(packet, dict) and all(packet.get(键) == 值 for 键, 值 in {
            '草稿': 稿名, '草稿SHA256': 绑定['草稿哈希'], '类型': 类型, '写稿人': 稿头.get('写稿人', ''),
            '正文': 正文, '规则版本': 规则版本,
        }.items()) and packet.get('正文有序附件', []) == 附件, '派工的正式审查包与当前稿、图文或规则版本不同')
        gate.need(isinstance(packet.get('写稿人'), str) and packet['写稿人'].strip(), '正式审查包缺写稿人')
        for 字段 in ('逐项', '逐处'):
            行 = packet.get(字段)
            gate.need(isinstance(行, list) and all(isinstance(项, dict) and isinstance(项.get('id'), str)
                                                 and 项['id'].strip() for 项 in 行)
                      and len({项['id'] for 项 in 行}) == len(行), '正式审查包的' + 字段 + '字段缺失或无效')
        gate.need(packet.get('作答要求') == gate.rules()['审查作答要求'] and bool(packet.get('公共条文目录')),
                  '正式审查包缺当前作答要求或公共条文目录')
        序号 = 审查序号(gate, packet, packet_number)
        审查项 = [项['id'] for 项 in packet['逐项']]
        补审 = packet.get('补审依据')
        gate.need(补审 is None or isinstance(补审, dict) and isinstance(补审.get('问题'), str)
                  and 补审['问题'] in 审查项 and 补审.get('新版本') == 规则版本
                  and 补审.get('草稿SHA256') == 绑定['草稿哈希'], '派工的补审依据与本稿、规则版本或审查项不同')
        补审参数 = ('--补审', 补审['问题']) if 补审 else ()
        输出参数 = ('--输出', str(packet_source)) if packet_source is not None else ()
        正式输入 = {'材料': '正式审查包', '包SHA256': gate.evidence.digest(packet), '审查序号': 序号, '包内文件': 正式包文件,
                    '获取': 出包命令('审查包', 稿名, '--序号', str(序号), *补审参数, *输出参数)}
        if packet_source is not None:
            正式输入['文件'] = str(packet_source)
        照片 = packet.get('作答照片核查')
        if 照片 is not None:
            gate.need(isinstance(照片, dict) and isinstance(照片.get('原件'), list) and 照片['原件'],
                      '正式审查包缺冻结稿照片原件')
            for 项 in 照片['原件']:
                gate.need(isinstance(项, dict) and isinstance(项.get('sourceRef'), str) and 项['sourceRef']
                          and isinstance(项.get('sha256'), str) and len(项['sha256']) == 64, '冻结稿照片原件缺路径或指纹')
                作答附件.append(dict(path=项['sourceRef'], sha256=项['sha256']))
    冷读输入 = None
    if 需要冷读:
        传入冷读包 = None
        if cold_packet is not None:
            gate.need(isinstance(cold_packet, dict), '派工的冷读包须为正常入口对象')
            传入冷读包 = {键: 值 for 键, 值 in cold_packet.items() if 键 != '冷读包SHA256'}
        当前冷读包 = 传入冷读包 if prepared and 传入冷读包 else gate.cold_packet_for(路径, 原稿, 正文, 稿头)
        冷读摘要 = gate.cold.digest(当前冷读包)
        if 传入冷读包 is not None:
            gate.need(传入冷读包 == 当前冷读包 and cold_packet.get('冷读包SHA256', 冷读摘要) == 冷读摘要,
                      '派工的冷读包与当前学生材料或冷读轮不同')
        gate.need(gate.cold.round_key(当前冷读包) is not None and all(当前冷读包.get(键) == 值 for 键, 值 in {
            '草稿': 路径.name, '草稿SHA256': 绑定['草稿哈希'], '类型': 类型, '天': str(日),
            '阶段': 稿头.get('阶段', ''), '正文': 正文,
        }.items()),
                  '派工的冷读包缺当前稿或有效冷读轮')
        冷读输入 = {'材料': '学生冷读包', '包SHA256': 冷读摘要, '包内文件': 冷读包文件}
        if cold_source is not None:
            冷读输入['文件名'] = Path(cold_source).name
    else:
        gate.need(cold_packet is None and cold_source is None, '本稿类型不接收冷读材料')
    图 = 附件顺序(附件)
    冷读首件 = None
    if 需要冷读:
        冷读首件 = 冷读交付格式(当前冷读包, 冷读输入['包SHA256'], 冷读材料清单(gate, 当前冷读包, 图))
    原答照片 = [{'附件序号': 序号, '文件名': Path(项['path']).name, 'SHA256': 项['sha256'],
               '包内文件': f'作答原件/{序号:02d}-{Path(项["path"]).name}'}
              for 序号, 项 in enumerate(作答附件, 1)]
    作者来源 = 材料来源(gate, 稿头)
    gate.need(路径.read_bytes() == 原稿.encode('utf-8'), '派工期间草稿发生变化，请按当前稿重新出包')
    return dict(路径=路径, 日=日, 原稿=原稿, 稿头=稿头, 正文=正文, 稿名=稿名, 总审数=总审数, 绑定=绑定,
                对象=f'第{日}天 {阶段} {类型}', 正式输入=正式输入, 审查项=审查项, 作者来源=作者来源,
                冷读输入=冷读输入, 冷读首件=冷读首件, 正文附件=附件, 附件顺序=图, 作答附件=作答附件, 原答照片=原答照片,
                当前冷读包=当前冷读包 if 需要冷读 else None)


def 按角色组卡(本次):
    对象, 稿名 = 本次['对象'], 本次['稿名']
    正式输入, 冷读输入 = 本次['正式输入'], 本次['冷读输入']
    总审数, 审查项, 图 = 本次['总审数'], 本次['审查项'], 本次['附件顺序']
    附件 = [{'材料': '本条学生可见图片', '顺序': 图}] if 图 else []
    照片 = [{'材料': '本次冻结作答照片原件', '顺序': 本次['原答照片']}] if 本次['原答照片'] else []
    稿 = {'材料': '当前草稿', '文件': 稿名}
    主控冷读 = [{'获取': 出包命令('冷读包', 稿名), **冷读输入}] if 冷读输入 else []
    主控输入 = [稿, *([正式输入] if 正式输入 else []), *主控冷读, *附件, *照片]
    任务 = {
        '主控': card(责任人['主控'], 对象 + ' 教师侧核对', 主控输入,
                      ['核对现行稿、规则版本、图文顺序及审查包摘要。',
                       '先收本版冷读，再分别送审。' if 冷读输入 else '按当前稿的适用规则送审。',
                       f'按 831 正常闸门核回 {总审数} 份独审和本条适用证据。'],
                      '受保护内容按课堂时点交付。真实开课和续段依赖学生当次原话。',
                      '首件原文、同版有效回执和正常入口的退出结果',
                      '同版稿件和各角色回执可核回；封存、取用和核发以原闸门判定为准。',
                      '按闸门原判回到作者、冷读或独审，保全首件后复验。'),
        '作者': card(责任人['作者'], 对象 + ' 对齐登记来源逐问成稿', [稿, *本次['作者来源'], *附件, *照片],
                      ['按当前目标核齐题意、条件、各问所求及全部输出，独立复算经济含义、单位和边界。',
                       '照顺序核正文与图；准入净题只保完整题干、原图、选项和标准要求。'],
                      '按现行教学登记准备正文。保护题面、方法和答卷按原定时点释放。',
                      '修订稿、逐问复算和本条有序配图',
                      '原题和各项输出可核，经济推导成立，正文及图在适用手机宽度可读。',
                      '修复最早断点，按修后稿重新出包。'),
    }
    if 冷读输入:
        任务['冷读'] = card(责任人['冷读'], '按学生实际顺序首次读本条图文', [冷读输入, *附件],
                            ['逐句说明此时学生理解的任务、首次遇到的术语和最早断点，逐张按顺序读图。',
                             '照抄包内的草稿指纹、冷读包指纹、天、阶段、冷读轮，写稳定号和会话。'],
                            '只访问学生冷读包及列出的当前图片；教师稿、母本、规则、考核、未到时点的答卷和以前的判词均无访问权。',
                            '本次首次逐句回执，含最早断点、必改、可改和结论',
                            '逐句援引不同原句，必须改清零，回执绑定当前冷读轮。',
                            '把最早断点和必改退给作者；修订稿由此前未读本段的新读者重读。')
        任务['冷读']['冷读包SHA256'] = 冷读输入['包SHA256']
        任务['冷读']['交付JSON'] = 本次['冷读首件']
        任务['主控']['冷读交前核对'] = 交前核对指令(稿名)
    if 正式输入 and 总审数:
        审者材料 = {键: 正式输入[键] for 键 in ('材料', '包SHA256', '审查序号', '包内文件')}
        if '文件' in 正式输入:
            审者材料['文件名'] = Path(正式输入['文件']).name
        任务['独审'] = card(责任人['独审'], 对象 + f' 第{正式输入["审查序号"]}份独立核验', [审者材料, *附件, *照片],
                            ['仅用本次正式审查包，逐项、逐处核题意、经济逻辑、推导、边界和图义，独立完成抽取考核。',
                             '按本包作答要求填写真实审查端、型号、强度、读取范围和受信宿主签发标识。'],
                            '与作者、主控委托人、冷读者和其他审查运行分离；只读本包及获准的本条材料，保持互盲。',
                            '保留本人首次原件，按“首次收件”交回正常闸门',
                            f'本包按实际序号通过受信宿主及正常入口校验。本稿通常需 {总审数} 份有效独审。',
                            '正文问题退作者；回执失效保留原件，由新的独立审查者重审。')
        任务['独审'].update(适用审查项=审查项, 审查序号=正式输入['审查序号'], 正式审查包SHA256=正式输入['包SHA256'])
    for 卡 in 任务.values():
        卡['本次绑定'] = 本次['绑定']
    return {角色: deepcopy(卡) for 角色, 卡 in 任务.items()}


def handoffs(gate, draft_path, packet=None, *, cold_packet=None, packet_source=None, cold_source=None,
             packet_number=None, output=None, role=None, identities=(), dispatch=False, prepared=False):
    """正常出包先组装角色卡，回执由进入下一环节的入口校验。"""
    本次 = 派工上下文(gate, draft_path, packet, cold_packet, packet_source, cold_source, packet_number, prepared=prepared)
    任务 = 按角色组卡(deepcopy(本次))
    校验角色卡(gate, 任务, 本次)
    if output is not None:
        任务[role] = 写角色包(gate, 本次, 任务, output, packet, role, identities, dispatch, prepared)
    elif dispatch:
        任务[role] = 核验接收者(gate, 任务, 本次, packet, role, identities, prepared)
        登记角色派发(gate, 本次, packet, role, 任务[role])
    return 任务


def 授权输入(本次):
    """从送审真源为每个角色独立定白名单，逐项顺序与组卡结果核对。"""
    稿 = {'材料': '当前草稿', '文件': 本次['稿名']}
    正式包 = 本次['正式输入']
    冷读包 = 本次['冷读输入']
    附件 = [{'材料': '本条学生可见图片', '顺序': 本次['附件顺序']}] if 本次['附件顺序'] else []
    照片 = [{'材料': '本次冻结作答照片原件', '顺序': 本次['原答照片']}] if 本次['原答照片'] else []
    允许 = {'主控': [稿], '作者': [稿, *本次['作者来源'], *附件, *照片]}
    if 正式包:
        允许['主控'].append(正式包)
        if 本次['总审数']:
            独审包 = {'材料': '正式审查包', '包SHA256': 正式包['包SHA256'], '审查序号': 正式包['审查序号'],
                    '包内文件': 正式包文件}
            if '文件' in 正式包:
                独审包['文件名'] = Path(正式包['文件']).name
            允许['独审'] = [独审包, *附件, *照片]
    if 冷读包:
        允许['主控'].append(dict(冷读包, 获取=出包命令('冷读包', 本次['稿名'])))
        允许['冷读'] = [冷读包, *附件]
    允许['主控'].extend([*附件, *照片])
    return 允许


def 校验角色卡(gate, tasks, 本次):
    允许 = 授权输入(本次)
    gate.need(isinstance(tasks, dict) and set(tasks) == set(允许), '派工角色与本稿的正式输入不一致')
    for 角色, 卡 in tasks.items():
        字段 = set(必填项) | {'本次绑定'}
        标记 = {}
        if 角色 == '冷读':
            标记 = {'冷读包SHA256': 本次['冷读输入']['包SHA256'], '交付JSON': 本次['冷读首件']}
        elif 角色 == '独审':
            标记 = {'适用审查项': 本次['审查项'], '审查序号': 本次['正式输入']['审查序号'],
                  '正式审查包SHA256': 本次['正式输入']['包SHA256']}
        elif 角色 == '主控' and 本次['冷读输入']:
            标记 = {'冷读交前核对': 交前核对指令(本次['稿名'])}
        gate.need(isinstance(卡, dict) and set(卡) == 字段 | set(标记), 角色 + '派工有缺失或越权字段')
        gate.need(卡['责任人'] == 责任人[角色], 角色 + '派工责任人与角色不同')
        gate.need(卡['本次绑定'] == 本次['绑定'] and all(卡[键] == 值 for 键, 值 in 标记.items()),
                  角色 + '派工绑定的草稿、规则版本、图文指纹或审查包不同')
        gate.need(卡['可见输入'] == 允许[角色], 角色 + '派工的可见材料与本次授权范围或顺序不同')
        for 键 in ('目标', '执行动作', '权限边界', '交付物', '通过条件', '退回处理'):
            值 = 卡[键] if 键 == '执行动作' else [卡[键]]
            gate.need(isinstance(值, list) and 值 and all(isinstance(项, str) and 项.strip() for 项 in 值),
                      角色 + '派工的' + 键 + '缺失或无效')


def validate_handoffs(tasks, *, gate, draft_path, packet=None, cold_packet=None,
                      packet_source=None, cold_source=None, packet_number=None):
    """按当前实际材料核对每张派工卡的必填项、同版绑定和可见权限。"""
    本次 = 派工上下文(gate, draft_path, packet, cold_packet, packet_source, cold_source, packet_number)
    校验角色卡(gate, tasks, 本次)


def 正式审者别名(gate, 路径, 稿哈希, 角色, 补审, 序号):
    组 = (False, True) if 角色 == '冷读' else (bool(补审),)
    for 是否补审 in 组:
        for 文件 in gate.sibling_reviews(路径, 是否补审):
            gate.need(not 文件.is_symlink(), '正式审单须为同稿旁的普通文件')
            审单 = gate.review_candidate(文件, 稿哈希)
            if not 审单 or 审单.get('草稿SHA256') != 稿哈希:
                continue
            if 角色 == '独审':
                if 是否补审 and 审单.get('补审依据') != 补审:
                    continue
                if 审单.get('审查序号', 1) == 序号:
                    continue
            yield from (gate.cold.name_key(审单.get(字段)) for 字段 in ('审查者', '审查会话', '宿主审查号'))


def 核对当前正式包(gate, 本次, packet):
    当前包 = gate.make_packet(本次['路径'], 本次['正式输入']['审查序号'], packet['考核池长度'])
    补审 = packet.get('补审依据')
    if 补审:
        当前包 = gate.packet_with_supplement(当前包, 补审['问题'])
    gate.need(packet == 当前包, '派工的正式包内容或权限与当前正常入口不同')


def 登记独审派发(gate, 本次, packet, 卡):
    """共用首次审单的仓外留痕和检出锁，另一卷在发出之前已能读到本组保留。"""
    组 = dict(稿件=本次['稿名'], 草稿SHA256=本次['绑定']['草稿哈希'],
             规则版本=本次['绑定']['版本'], 补审依据=packet.get('补审依据'))
    组号 = gate.evidence.digest(组)
    序号 = 卡['审查序号']
    别名 = {gate.cold.name_key(值) for 值 in 卡['接收者'].values()}
    保留 = []
    with gate.evidence.checkout_lock(gate.ROOT):
        gate.need(本次['路径'].read_bytes() == 本次['原稿'].encode('utf-8')
                  and gate.rules_version() == 本次['绑定']['版本'], '登记派发前稿件或规则版本已变')
        已审者 = 正式审者别名(gate, 本次['路径'], 组['草稿SHA256'], '独审', 组['补审依据'], 序号)
        gate.need(not 别名.intersection(已审者), '独审接收者已参与本稿同组的另一卷')
        for 名 in sorted(别名):
            记录 = dict(组, 接收者=名, 审查序号=序号)
            数据 = gate.review_record_bytes(记录)
            索引 = 本次['路径'].with_name(f'.教师派发-{组号}-{gate.sha_text(名)}.json')
            已登记 = gate.review_event(索引, 'assigned')
            gate.need(已登记 is None or 已登记[1] == 数据, '同一独立审查者或会话已领取本审组另一卷')
            if 已登记 is None:
                保留.append((索引, 数据))
        for 索引, 数据 in 保留:
            gate.append_review_event(索引, 'assigned', 数据, {'草稿SHA256': 组['草稿SHA256']})


def 冷读派发索引(draft, 摘要):
    return draft.with_name(f'.教师冷读派发-{摘要}.json')


def 冷读派发登记(gate, draft, cold_packet):
    摘要 = gate.cold.digest(cold_packet)
    事件 = gate.review_event(冷读派发索引(draft, 摘要), 'cold-assigned')
    if 事件 is None:
        return None
    登记 = json.loads(事件[1])
    gate.need(isinstance(登记, dict) and 登记.get('冷读包SHA256') == 摘要
              and isinstance(登记.get('学生材料SHA256'), dict) and isinstance(登记.get('接收者'), dict)
              and '稳定号' in 登记['接收者'] and set(登记['接收者']) <= {'稳定号', '会话'}
              and all(isinstance(值, str) and 值 for 值 in 登记['接收者'].values()), '本轮仓外冷读派发登记不完整')
    return 登记


def 登记冷读派发(gate, 本次, 卡):
    稿 = 本次['路径']
    包 = 本次['当前冷读包']
    摘要 = 本次['冷读首件']['冷读包SHA256']
    登记 = {'冷读包SHA256': 摘要, '学生材料SHA256': 本次['冷读首件']['学生材料SHA256'],
          '接收者': {键: gate.cold.name_key(值) for 键, 值 in 卡['接收者'].items()}}
    with gate.evidence.checkout_lock(gate.ROOT):
        gate.need(稿.read_bytes() == 本次['原稿'].encode('utf-8') and gate.rules_version() == 本次['绑定']['版本'],
                  '登记冷读派发前稿件或规则版本已变')
        已登记 = 冷读派发登记(gate, 稿, 包)
        gate.need(已登记 is None or 已登记 == 登记, '本稿本轮已派给其他冷读身份或绑定其他学生材料')
        if 已登记 is None:
            gate.append_review_event(冷读派发索引(稿, 摘要), 'cold-assigned', gate.review_record_bytes(登记),
                                     {'草稿SHA256': 包['草稿SHA256']})


def 登记角色派发(gate, 本次, packet, role, 卡):
    if role == '独审':
        登记独审派发(gate, 本次, packet, 卡)
    elif role == '冷读':
        登记冷读派发(gate, 本次, 卡)


def 核验派发(gate, draft_path, tasks, *, packet=None, cold_packet=None, packet_source=None,
           cold_source=None, packet_number=None, role, identities=()):
    """仅返回当前接收者的卡；需冷读的稿先核本版冷读首件，再开放独审派发。"""
    本次 = 派工上下文(gate, draft_path, packet, cold_packet, packet_source, cold_source, packet_number)
    校验角色卡(gate, tasks, 本次)
    卡 = 核验接收者(gate, tasks, 本次, packet, role, identities)
    登记角色派发(gate, 本次, packet, role, 卡)
    return 卡


def 核验接收者(gate, tasks, 本次, packet, role, identities, prepared=False):
    gate.need(role in tasks, '此稿无该角色的派工材料')
    卡 = deepcopy(tasks[role])
    if role not in ('冷读', '独审'):
        return 卡

    gate.need(len(identities) == 1, role + '派发每次须登记一名接收者稳定号')
    人 = {'稳定号': identities[0]} if isinstance(identities[0], str) else identities[0]
    gate.need(isinstance(人, dict) and '稳定号' in 人 and set(人) <= {'稳定号', '会话'}
              and all(isinstance(值, str) and gate.cold.name_key(值) for 值 in 人.values()), role + '接收者稳定号或会话无效')
    别名 = {gate.cold.name_key(值) for 值 in 人.values()}
    稿头 = 本次['稿头']
    作者 = {gate.cold.name_key(稿头.get(字段)) for 字段 in ('写稿人', '写稿会话')}
    gate.need(gate.cold.name_key(稿头.get('写稿人')), '稿头缺写稿人，无法核对角色独立性')
    gate.need(not 别名 & 作者, role + '接收者与写稿人或写稿会话相同')
    路径 = 本次['路径']
    稿哈希 = 本次['绑定']['草稿哈希']
    if role == '冷读':
        gate.need(not 别名.intersection(正式审者别名(gate, 路径, 稿哈希, role, None, None)),
                  '冷读接收者已参与本稿正式审查')
        当前冷读包 = 本次['当前冷读包']
        gate.need(not 别名.intersection(当前冷读包['前轮冷读者']), '本段前轮已经由此人或此会话冷读')
        for 文件 in gate.cold.receipt_files(路径):
            gate.need(not 文件.is_symlink(), '冷读回执须为仓库内的原件')
            回执 = gate.load_json(文件)
            gate.need(isinstance(回执, dict), '冷读回执须为对象：' + 文件.name)
            gate.need(回执.get('草稿SHA256') != 稿哈希 or gate.cold.round_key(回执) != gate.cold.round_key(当前冷读包),
                      '本稿当前轮已有首次冷读回执，请按原件判定或改稿后换人重读')
    if role == '独审' and 本次['冷读输入']:
        冷读证据 = {}
        问题 = gate.cold_read_check(路径, 本次['原稿'], 本次['正文'], 稿头, [], capture=冷读证据)
        gate.need(not 问题 and '冷读证据' in 冷读证据, '独审派发前须通过本轮冷读：' + '、'.join(问题))
        首件 = 冷读证据['冷读证据']
        数据 = (gate.ROOT / 首件['file']).read_bytes()
        gate.need(gate.sha_bytes(数据) == 首件['sha256'] and 首件['冷读包SHA256'] == 本次['冷读输入']['包SHA256'],
                  '独审派发期间冷读回执或冷读包发生变化')
        回执 = json.loads(数据)
        gate.need(not 别名.intersection(gate.cold.name_key(回执.get(字段)) for 字段 in ('冷读者', '冷读会话')),
                  '独审接收者与本轮冷读者或冷读会话相同')
        卡['可见输入'].append({'材料': '本版通过的冷读首件', '文件名': Path(首件['file']).name,
                            '包内文件': 首件文件, 'SHA256': 首件['sha256']})
    if role == '独审' and not prepared:
        核对当前正式包(gate, 本次, packet)
    卡['接收者'] = 人.copy()
    return 卡


def 冷读学生视图(gate, 原包, 图序):
    字段 = ('学生此前读过的本段各条', '发送时点', '草稿', '草稿SHA256', '类型', '天', '阶段', '正文',
          '学生已学', '忘过的词', '学生原话', '作答要求', '冷读轮')
    视图 = {键: 原包[键] for 键 in 字段}
    图路 = iter(项['包内文件'] for 项 in 图序)
    视图['正文'] = gate.IMAGE.sub(lambda 图: f'![{图[1]}]({quote(next(图路))})', 视图['正文'])
    视图['学生此前读过的本段各条'] = gate.IMAGE.sub(
        lambda 图: f'【此前配图：{图[1]}】' if 图[1] else '【此前配图】', 视图['学生此前读过的本段各条'])
    实际图序 = [目标 for _, 目标, 是图 in local_links(视图['正文']) if 是图]
    gate.need(实际图序 == [项['包内文件'] for 项 in 图序], '学生正文实际图序与出包附件不同，请核对图位后重新出包')
    视图['冷读包SHA256'] = gate.cold.digest(原包)
    return 视图


def 冷读材料清单(gate, 冷读包, 图序):
    视图 = 编码JSON(冷读学生视图(gate, 冷读包, 图序))
    return {冷读包文件: gate.sha_bytes(视图), **{项['包内文件']: 项['SHA256'] for 项 in 图序}}


def 冷读交付格式(冷读包, 包摘要, 清单):
    return {
        '冷读包SHA256': 包摘要,
        **{键: 冷读包[键] for 键 in ('草稿SHA256', '天', '阶段', '冷读轮')},
        '冷读者': '本人稳定号',
        '冷读会话': '本次真实独立会话标识',
        '逐句': [{'原句': '按学生所见摘录至少三条不同的正文原句', '学生此时': '写读到该句时学生在做什么、能否看懂'}],
        '最早断点': '正文原句，无则填空字符串',
        '必须改': '非空文字列表，无则填 []',
        '可改': '非空文字列表，无则填 []',
        '结论': '过或不过。过时必须改为 []，不过时至少写一项必改',
        '学生材料SHA256': 清单,
    }


def 交前核对指令(稿名):
    return {'命令': 出包命令('冷读交前核对', 稿名, '首件.json', '--派工包', '冷读派工.zip'),
            '使用': '替换成实际首件与本轮原冷读 ZIP。通过只确认格式及逐件输入，原判照原字节保留。'}


def 核对冷读首件(gate, draft_path, source, archive):
    本次 = 派工上下文(gate, draft_path, None, None, None, None, None)
    gate.need(本次['冷读首件'] is not None, '该类型不做冷读')
    清单 = 本次['冷读首件']['学生材料SHA256']
    gate.need(Path(archive).is_file() and not Path(archive).is_symlink(), '冷读派工包须为普通 ZIP 文件')
    try:
        with ZipFile(archive) as 压缩:
            成员 = 压缩.infolist()
            名单 = {项.filename for 项 in 成员}
            gate.need(名单 == {'派工.json', *清单} and len(成员) == len(名单)
                      and all(not 项.is_dir() and (项.external_attr >> 16) & 0o170000 != 0o120000 for 项 in 成员),
                      '学生冷读 ZIP 有缺失、重复或越权文件')
            实物 = {名: gate.sha_bytes(压缩.read(名)) for 名 in 清单}
            卡 = json.loads(压缩.read('派工.json'))
    except (BadZipFile, RuntimeError) as 错误:
        raise gate.GateError('学生冷读 ZIP 不是可核验的普通包') from 错误
    gate.need(实物 == 清单, '学生冷读 ZIP 文件名或逐件 SHA256 与本稿实际学生材料不同')
    gate.need(isinstance(卡, dict), '冷读 ZIP 缺有效角色卡')
    接收者 = 卡.pop('接收者', None)
    正式卡 = 按角色组卡(本次)['冷读']
    正式卡['可见输入'][0]['文件SHA256'] = 清单[冷读包文件]
    gate.need(卡 == 正式卡,
              '学生冷读 ZIP 派工卡的稿件、版本或首件格式不同')
    回执 = json.loads(Path(source).read_text(encoding='utf-8'))
    gate.need(isinstance(回执, dict), '冷读首件须为 JSON 对象')
    if 接收者 is not None:
        gate.need(isinstance(接收者, dict) and '稳定号' in 接收者 and set(接收者) <= {'稳定号', '会话'} and all(
            isinstance(值, str) and gate.cold.name_key(值) for 值 in 接收者.values()), '冷读 ZIP 接收者登记无效')
        gate.need(all(gate.cold.name_key(接收者[键]) == gate.cold.name_key(回执.get(字段))
                      for 键, 字段 in (('稳定号', '冷读者'), ('会话', '冷读会话')) if 键 in 接收者),
                  '冷读首件的稳定号或会话与本次派发登记不符')
    gate.need(回执.get('学生材料SHA256') == 实物, '冷读首件的学生材料SHA256与实际学生文件不一致')
    登记 = 冷读派发登记(gate, 本次['路径'], 本次['当前冷读包'])
    gate.need(登记 is None or 登记['学生材料SHA256'] == 实物, '冷读 ZIP 与本稿本轮已派发的学生材料不同')
    if 登记 is not None:
        gate.need(gate.cold.assigned_reader_matches(回执, 登记['接收者']), '冷读首件与本轮已登记的接收者不同')
    问题 = gate.cold.receipt_problems(回执, 本次['稿头'], 本次['正文'], 本次['当前冷读包'], [],
                                     gate.clause_aligned, allow_rejection=True)
    gate.need(not 问题, '；'.join(问题))
    return 回执['结论']


def 包内材料(gate, 本次, 卡, packet, role):
    路径 = 本次['路径']
    内容 = {}
    if role in ('主控', '作者'):
        原稿 = 路径.read_bytes()
        gate.need(gate.sha_bytes(原稿) == 本次['绑定']['草稿哈希'], '导出期间草稿发生变化')
        内容['当前草稿.md'] = 原稿
        卡['可见输入'][0]['包内文件'] = '当前草稿.md'
    if role == '作者':
        for 输入 in 卡['可见输入']:
            来源 = 输入.get('来源', '')
            if not 来源.startswith(('材料 ', '文件 ')):
                continue
            原文, 原指纹, _, _ = gate.project_source(来源, gate.registry(), 本次['日'])
            名 = f'作者来源/{len(内容):02d}.md'
            内容[名] = 原文.encode('utf-8')
            输入.update(包内文件=名, 登记来源SHA256=原指纹, SHA256=gate.sha_bytes(内容[名]))
    if role in ('主控', '独审') and packet is not None:
        内容[正式包文件] = 编码JSON(packet)
    if role == '主控' and 本次['当前冷读包'] is not None:
        内容[冷读包文件] = 编码JSON(dict(本次['当前冷读包'], 冷读包SHA256=本次['冷读输入']['包SHA256']))
    if role == '冷读':
        内容[冷读包文件] = 编码JSON(冷读学生视图(gate, 本次['当前冷读包'], 本次['附件顺序']))
        卡['可见输入'][0]['文件SHA256'] = gate.sha_bytes(内容[冷读包文件])
    for 卡输入 in 卡['可见输入']:
        if 卡输入.get('包内文件') != 首件文件:
            continue
        首件 = 路径.with_name(卡输入['文件名'])
        gate.need(not 首件.is_symlink(), '冷读首件须为普通文件')
        原件 = 首件.read_bytes()
        gate.need(gate.sha_bytes(原件) == 卡输入['SHA256'], '导出期间冷读首件发生变化')
        内容[首件文件] = 原件
    来源 = 本次['正文附件']
    顺序 = 本次['附件顺序']
    if role in ('主控', '作者', '独审'):
        来源 = [*来源, *本次['作答附件']]
        顺序 = [*顺序, *本次['原答照片']]
    for 绑定, 可见 in zip(来源, 顺序, strict=True):
        实物 = gate.ROOT / 绑定['path']
        gate.need(not 实物.is_symlink() and 实物.resolve().is_relative_to(gate.ROOT), '图附件须为实际仓内材料')
        图 = 实物.read_bytes()
        gate.need(gate.sha_bytes(图) == 可见['SHA256'], '导出期间图附件发生变化：' + 实物.name)
        内容[可见['包内文件']] = 图
    if role == '冷读':
        gate.need({名: gate.sha_bytes(数据) for 名, 数据 in 内容.items()} == 卡['交付JSON']['学生材料SHA256'],
                  '学生冷读包逐件实物与首件格式中的清单不同')
    return {'派工.json': 编码JSON(卡), **内容}


def 导出角色包(gate, draft_path, tasks, output, *, packet=None, cold_packet=None,
              packet_source=None, cold_source=None, packet_number=None, role, identities=(), dispatch=False):
    """在仓外独占落盘一个角色的卡、正本和附件。已有输出原样保留。"""
    本次 = 派工上下文(gate, draft_path, packet, cold_packet, packet_source, cold_source, packet_number)
    校验角色卡(gate, tasks, 本次)
    return 写角色包(gate, 本次, tasks, output, packet, role, identities, dispatch, prepared=False)


def 写角色包(gate, 本次, tasks, output, packet, role, identities, dispatch, prepared):
    目标 = Path(output).resolve()
    gate.need(目标.suffix.lower() == '.zip' and not 目标.is_relative_to(gate.ROOT)
              and not 目标.is_relative_to(gate.review_ledger_path()), '角色包须输出为仓外的新 ZIP')
    gate.need(not 目标.exists() and not Path(output).is_symlink(), '角色包输出已存在：' + str(目标))
    gate.need(role in tasks, '此稿无该角色的派工材料')
    卡 = 核验接收者(gate, tasks, 本次, packet, role, identities, prepared) if dispatch else deepcopy(tasks[role])
    if not prepared and packet is not None and (role == '主控' or role == '独审' and not dispatch):
        核对当前正式包(gate, 本次, packet)
    内容 = 包内材料(gate, 本次, 卡, packet, role)
    gate.need(本次['路径'].read_bytes() == 本次['原稿'].encode('utf-8') and gate.rules_version() == 本次['绑定']['版本'],
              '导出期间草稿或适用规则发生变化')
    目标.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(prefix='.派工-', dir=目标.parent, delete=False) as 输出:
        临时 = Path(输出.name)
    try:
        with ZipFile(临时, 'w', ZIP_DEFLATED) as 压缩:
            for 名, 数据 in 内容.items():
                压缩.writestr(名, 数据)
        if dispatch:
            登记角色派发(gate, 本次, packet, role, 卡)
        try:
            os.link(临时, 目标)
        except FileExistsError as 错误:
            raise gate.GateError('角色包输出已存在：' + str(目标)) from 错误
    finally:
        临时.unlink(missing_ok=True)
    return 卡
