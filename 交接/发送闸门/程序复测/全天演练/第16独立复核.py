"""只在7.2副本独立复核净题PNG、未冻结保护和甲型读题入口。"""
from contextlib import redirect_stdout
import base64
import copy
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
from unittest.mock import patch
from playwright.sync_api import sync_playwright

from 隔离 import RUNTIME,sandbox,sha_file
from 闸门启动 import module

run,root,_=sandbox(sys.argv[1])
g=module(root/'发送闸门.py','independent_sixteen')
before=sha_file(root/RUNTIME)
r=g.rules()
reg=g.registry()
d18=g.material_by_id(reg,'R5-GE-R2#WRITE::clean-necessary-task')
src='材料 '+d18['materialId']+'｜全部主字段'
body=g.project_source(src,reg,18)[0]
manifest=g.attachment_manifest(body)
assert len(manifest)==1
im=manifest[0]
png=root/im['path']
assert png.is_file() and sha_file(png)==im['sha256']
approved=g.question_figures(d18)
assert approved=={im['path']:im['sha256']} and not g.check_images(body,approved,'净题')
png_bytes=base64.b64encode(png.read_bytes()).decode()
screenshot=run/'第18天真实登记题图.png'
with sync_playwright() as p:
    chrome=p.chromium.launch(executable_path=shutil.which('chromium'),headless=True,args=['--no-sandbox'])
    page=chrome.new_page(viewport=dict(width=390,height=740))
    page.set_content('<img style="max-width:100%" src="data:image/png;base64,'+png_bytes+'">')
    info=page.locator('img').evaluate('i=>[i.complete,i.naturalWidth,i.naturalHeight]')
    assert info[0] and min(info[1:])>0
    page.screenshot(path=screenshot)
    chrome.close()
picture_checks={}
for name,change in (
    ('标答图',dict(answerFigure=True)),('教师专用图',dict(teacherOnly=True)),
    ('不同活动阶段',dict(releaseStageId='not-actual'))):
    material=copy.deepcopy(d18)
    material['figureReleaseInstructions']=[dict(g.figure_instructions(d18)[0],**change)]
    found=g.check_images(body,g.question_figures(material),'净题')
    assert found and found[0]['code']=='F12'
    picture_checks[name]=found
actual_format,_,_=g.body_checks(body,'净题',18,r,reg,d18,originals=g.original_sentences(reg,d18),stage=d18['stageId'],source=src)
prepared=g.prepared_plan(1)
guided=next(p for p in prepared.values() if p['kind']=='接手题' and p['stage']=='R5-FIRST:A1#WRITE')
indep=next(p for p in prepared.values() if p['kind']=='净题' and p['material_id'].endswith('::clean-original'))
st=guided['stage']
si=indep['stage']
open_guided=dict(day=1,state='open',side='GPT',releases=[dict(类型='接手题',阶段=st,day=1,M=1)])
open_independent=dict(day=1,state='open',side='GPT',releases=[dict(类型='净题',阶段=si,day=1,M=1)])
base=g.runtime()
rt=copy.deepcopy(base)
rt['activeAttempts']={st:dict(attemptId='TEST-ACTIVE-A1',writeClosed=False)}
rt['frozenDrafts']={}
rt_ind=copy.deepcopy(rt);rt_ind['activeAttempts']={si:dict(attemptId='TEST-ACTIVE-INDEPENDENT',writeClosed=False)}
assert not g.independent_question_problems(reg,rt,open_guided,'读题核对',st)
reject={
     typ:g.independent_question_problems(reg,rt_ind,open_independent,typ,si)
     for typ in ('读题核对','答疑','重讲','规范答卷','小结','纯判定')}
assert all(x and x[0]['code']=='F27' for x in reject.values()) and not g.independent_question_problems(reg,rt_ind,open_independent,'事务',si)
raw='---\n类型：读题核对\n阶段：'+st+'\n学生事件：test-three-lines\n---\n收到。我核一下你写的三行。'
p=root/'发送闸门/会话/草稿/第01天/读题入口隔离复验.md'
p.parent.mkdir(parents=True,exist_ok=True)
assert not p.exists()
p.write_text(raw)
try:
    out=StringIO()
    # Only unrelated entry preconditions are replaced. Message lookup and all author guards are original.
    with patch.multiple(g,current_session=lambda:open_guided,verify_capability=lambda *_:None,remote_session=lambda *_,**kw:None,
                        head_rules_differ=lambda:False,runtime=lambda:rt,receipt_now=lambda:{}),redirect_stdout(out):
        rc=g.cmd_check(SimpleNamespace(draft=str(p),student_prev='[测试]我已写完读题三行。'))
    assert rc==1 and 'F25' in out.getvalue(),out.getvalue()
finally:
    p.unlink()
assert sha_file(root/RUNTIME)==before
print(json.dumps(dict(scope='真实登记和稿源；主动尝试与题面放行为隔离夹具，无正式课堂、无审查替代或发送',
    codeSHA256=sha_file(root/'发送闸门.py'),runtimeSHA256=before,realImage=dict(registered=approved,actualDimensions=info[1:],
    screenshot=str(screenshot),manifest=manifest),imageRejections=picture_checks,
    actualFullBodyProblems=actual_format,independentBeforeFreeze=reject,
    guidedGuard=[],actualGuidedEntryWithoutFreeze=dict(exit=rc,output=out.getvalue().strip())),ensure_ascii=False,indent=2))
