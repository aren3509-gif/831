"""真实命令、只追加裸 Git 放行、正常对账与宿主反馈协议夹具。"""
import base64
import contextlib
import copy
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

source = Path(sys.argv[1]).resolve()
rows = {}

def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root, stderr=subprocess.PIPE).decode().strip()

def run(work):
    root, remote = (work / name for name in ('检出','远端.git'))
    root.mkdir()
    git(work,'init','--bare','-q',str(remote))
    settings = json.loads((source/'发送闸门/规则.json').read_text())
    monitor = settings['监控']
    files = set(monitor['markdown']) | set(monitor['节选']) | set(monitor['json']) | set(monitor['三表'])
    files.update(('发送闸门.py','协作同步.py','方案/课堂执行/正式课堂运行证据R5.json',
                  '方案/课堂执行/已审课堂活动登记R5.json','方案/课堂执行/第1天原稿补核答可信接线.py'))
    files.update(path.relative_to(source) for path in (source/'发送闸门').rglob('*')
                 if path.is_file() and path.suffix != '.pyc' and not {'备课','会话','日报'} & set(path.parts))
    for name in files:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source/name, p)
    gate_spec = importlib.util.spec_from_file_location('practice_c09',root/'发送闸门.py')
    g = importlib.util.module_from_spec(gate_spec)
    gate_spec.loader.exec_module(g)
    git(root, 'init', '-q')
    git(root, 'config', 'user.name', '仓外有效做法复测')
    git(root, 'config', 'user.email', 'test@invalid')
    git(root,'remote','add','origin',str(remote))

    draft = g.SESS/'草稿'/'第01天'/'仓外实际放行.md'
    draft.parent.mkdir(parents=True,exist_ok=True)
    draft.write_text('---\n类型：讲解\n---\nC09 test release。')
    rec = dict(day=1,M=1,端='GPT',类型='讲解',草稿=g.rel(draft),草稿SHA256=g.sha_file(draft),
               正文SHA256=g.sha_text('C09 test release。'),投递SHA256=g.evidence.digest({'text':'C09 test release。','attachments':[]}))
    ack = dict(messageId='teacher-10',payloadSHA256=rec['投递SHA256'],delivered=True)
    g.save_session(dict(day=1,side='GPT',state='日结中',segments=[{'端':'GPT'}],releases=[rec],投递回执=[ack]))
    git(root,'add','-A')
    git(root,'commit','-qm','只在仓外登记正常放行前像')
    led = g.evidence.Ledger(root)
    led.append(dict(schema=1,kind='release',key='release:1:1',record=rec,body='C09 test release。'),None)
    host = {'calls':0,'after':True,'same':True,'supported':True,'text':'分开写以后，我看懂了相邻两步。'}
    def native(side,operation,payload):
        assert side=='GPT' and operation=='read-practice-feedback'
        assert payload['release']==dict(key='release:1:1',messageId='teacher-10',payloadSHA256=rec['投递SHA256'],releaseSHA256=g.evidence.digest(rec))
        assert payload['practice']['id'] in ('PR-001','PR-002')
        host['calls'] += 1
        original_feedback = payload['practice']['id']=='PR-001'
        picture = host.get('picture',[]) if not original_feedback else []
        text = host['text'] if original_feedback or not picture else ''
        message = dict(role='student',messageId='student-11' if original_feedback else 'student-12',text=text,attachmentRefs=picture)
        response = dict(readOnly=True,boundPayloadSHA256=g.evidence.digest(payload),teacherDelivered=True,
                        afterRelease=host['after'],sameConversation=host['same'],
                        supportsPractice=host['supported'] or original_feedback,studentMessage=message,
                        feedbackEvidenceId='readback-10-'+message['messageId'])
        if picture and host.get('pictureVerified'):
            photo = work / 'student-original.png'
            assert g.sha_file(photo)==picture[0]['sha256']
            response['inspectedAttachmentsSHA256'] = g.evidence.digest(picture)
        return response
    g.native_ok = native
    # 仅替代与有效做法无关的课堂事务；对账仍读真实对照、实际规则和裸 Git 证据。
    g.runtime = lambda:{'day':1}
    g.backtrace_problems = lambda:[]
    g.answers_vs_checks = lambda *a:[]
    g.runtime_vs_releases = lambda *a:[]
    g.timeline_refs = lambda *a:[]
    g.replay_new_releases = lambda *a:[]
    prac = g.ADD/'已验证有效做法.json'

    def cli(label,args,code,match):
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc=g.main(args)
        content=buf.getvalue()
        rows[label] = {'返回':rc,'输出':content[:850]}
        assert rc==code and match in content, (label,rc,content)
        return content

    cli('无放行编号', ['有效做法','C09-ac39','--证据','任意无编号无回复字符串'], 1, '真实放行编号')
    cli('编造编号', ['有效做法','C09-ac39','--证据','第1天·第2条'], 1, '放行编号不存在')
    original_bytes = prac.read_bytes() if prac.exists() else None
    args = ['有效做法','C09-ac39','--证据','第1天·第1条｜学生回应：分开写以后，我看懂了相邻两步。','--类型','讲解']
    host['after'] = False
    cli('原话早于放行',args,1,'原放行之后')
    host['after'] = True
    host['same'] = False
    cli('原话不在同一课堂',args,1,'同一课堂')
    host['same'] = True
    assert (prac.read_bytes() if prac.exists() else None) == original_bytes
    cli('真实学生回应正常登记', args, 0, '已追加 PR-001')
    valid = g.load_json(prac)
    assert valid['items'][0]['反馈凭据'][0]['学生原话号']=='student-11'

    # 新的做法条目及节正常对照确认。引用真记录一侧有完整实际凭据。
    item = next(row for row in g.current_items(refresh=True) if row['file']==g.rel(prac))
    confirm_args = ['确认对照',item['id'],'--检查','流程','--理由','非消息层：日结做法证据已独立核实','--确认人','仓外复测']
    if g.conflict_candidates(item,['流程']):
        for candidate in g.conflict_candidates(item,['流程']):
            confirm_args.extend(['--冲突处置',candidate['id']+'=不冲突，分别描述不同适用事项'])
    cli('确认做法落点',confirm_args,0,'已确认')
    cli('确认做法节', ['确认对照','SEC:'+item['file']+'｜'+item['section'],'--确认人','仓外复测'], 0, '已确认节')
    paths = ['--文件',g.rel(prac),'--文件',g.rel(g.ADD/'对照确认.json')]
    calls_before = host['calls']
    cli('普通保存对账及逐字回读', ['对账','--写回执',*paths], 0, '保存对账通过')
    assert host['calls'] - calls_before == 1, host
    git(root,'add','-A'); git(root,'commit','-qm','真实有效做法已对账')
    host['text'] = '这不是原来的学生回应'
    cli('原生回应被替换不能重新保存', ['对账',*paths], 1, '原反馈与引用不符')
    host['text'] = '分开写以后，我看懂了相邻两步。'

    corrupt = copy.deepcopy(valid)
    newer = dict(corrupt['items'][0], id='PR-002', 做法='C09-工作区冒充其他教法')
    corrupt['items'].append(newer)
    host['supported'] = False
    g.save_json(prac,corrupt)
    cli('工作区追加假做法不能普通保存', ['对账',*paths], 1, '支持该做法')
    host['supported'] = True
    g.save_json(prac,valid)
    assert g.practices() == valid['items']

    source_gate = g.ROOT
    try:
        g.ROOT = source
        g.class_gate()
    finally:
        g.ROOT = source_gate
    photo = work/'student-original.png'
    photo.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg=='))
    photo_args = ['有效做法','C09-photo','--证据','第1天·第1条｜学生拍图反馈']
    host['picture'] = [dict(sourceRef='native:student-12:image-1',sha256=g.sha_file(photo))]
    cli('无原附件检查的纯照片不适用',photo_args,1,'实际附件原件核对')
    host['pictureVerified'] = True
    cli('宿主实际检查的纯照片可以登记',photo_args,0,'已追加 PR-002')
    recorded_photo = g.practices()[-1]['反馈凭据'][0]
    assert recorded_photo['学生原话号']=='student-12'
    assert recorded_photo['原话SHA256']==g.evidence.digest(dict(messageId='student-12',text='',attachmentRefs=host['picture']))
    g.save_json(prac,valid)
    del host['picture'],host['pictureVerified']

    # 另立旧格式基线；只保存旧格式原行，保留已确认历史做法原字节。
    prior = g.git('rev-parse','HEAD^').strip()
    git(root,'checkout','-q','--detach',prior)
    legacy = copy.deepcopy(valid)
    del legacy['items'][0]['反馈凭据']
    g.save_json(prac,legacy)
    cli('新写无回执旧格式不能普通保存', ['对账',*paths], 1, '缺少宿主反馈凭据')
    git(root,'add',g.rel(prac)); git(root,'commit','-qm','测试旧格式已存原记录')
    assert g.practices() == legacy['items']
    rows['旧记录先经宿主读回继续适用'] = {'通过':True}
    host['after'] = False
    cli('旧格式无真实后续反馈不适用',['对账',*paths],1,'原放行之后')
    rows['可信教师放行读自仓外 Git'] = {'head':led.read()[0],'宿主读回次数':host['calls']}

with tempfile.TemporaryDirectory(prefix='做法-') as tmp:
    try:
        run(Path(tmp))
    finally:
        print(json.dumps(rows,ensure_ascii=False,indent=2))
