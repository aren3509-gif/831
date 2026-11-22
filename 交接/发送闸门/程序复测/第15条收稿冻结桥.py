"""在/tmp无远端副本运行；真实收稿命令、原冻结函数及保存对账；题面/学生宿主/投递为输入输出测试边界。"""
import argparse,contextlib,copy,importlib.util,io,json,subprocess,tempfile,types
from pathlib import Path
from unittest.mock import patch

def main():
    a=argparse.ArgumentParser();a.add_argument('copy');a.add_argument('--输出',dest='out',required=True);args=a.parse_args()
    root=Path(args.copy).resolve();assert root.is_relative_to('/tmp') and not subprocess.check_output(['git','-C',root,'remote']).strip()
    spec=importlib.util.spec_from_file_location('g15_receipt',root/'发送闸门.py');g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
    reg=g.registry();real=g.runtime();base_sha=g.sha_file(root/g.RUNTIME);out=[]
    key=next(k for k in real['frozenDrafts'] if k.startswith('R5-FIRST:A1'));fd=copy.deepcopy(real['frozenDrafts'][key])
    b=fd['taskBinding'];stage=b['writeStageId'];pre=copy.deepcopy(real)
    pre['frozenDrafts'].pop(key);pre['currentStageId']=b['freezeStageId']
    msg=fd['studentMessage'];mid=msg['messageId'];sha=g.sha_text(msg['text']);assert msg['text']==fd['actualDraft']
    # 测试事件的宿主回复取自原消息/原意图；id与图片不会从请求反射生成。
    q=dict(day=1,M=1,类型='接手题',阶段=stage,投递SHA256='f'*64)
    session=dict(day=1,state='open',side='GPT',releases=[q],segments=[{}],投递回执=[dict(messageId='仅试验已送达题面',payloadSHA256=q['投递SHA256'])])
    expected=dict(day=1,stage=stage,activityId=b['activityId'],attemptId=b['attemptId'],studentMessageId=mid,
                  question=dict(key='release:1:1',messageId='仅试验已送达题面',payloadSHA256=q['投递SHA256']))
    header='文字 sha256='+sha+' 阶段='+stage+' 尝试='+b['attemptId']
    def test(label,ok,detail=''):
        assert ok,(label,detail);out.append(dict(用例=label,符合=True,实际=detail))
    def get(*,sess=None,rt=None,locator=mid,mode=None,value=header):
        proof={};calls=[];s=session if sess is None else sess;r=pre if rt is None else rt
        def adapter(side,op,payload):
            calls.append(op);assert op=='read-student-submission'
            if payload!=expected:raise g.GateError('测试收件端找不到绑定事件')
            result=dict(verified=True,readOnly=True,binding=copy.deepcopy(expected),studentMessage=copy.deepcopy(msg),intentReview=copy.deepcopy(fd['intentReview']))
            if mode=='wrongQuestion': result['binding']['question']['messageId']='other'
            if mode=='changedMessage':result['studentMessage']['text']+='改'
            if mode=='help':result['intentReview']['intent']='help'
            return result
        with patch.object(g,'native_ok',adapter):
            err=g.check_receipt_header(value,s,r,locator,proof)
        return proof,err,calls
    proof,errors,calls=get()
    test('还未冻结时按当次学生事件及已送达题面收稿',not errors and proof['messageSHA256']==g.evidence.digest(g.student_message_bytes(msg)),errors)
    def neg(label,**kw):
        p,e,c=get(**kw);test(label,not p and bool(e),e)
    neg('无学生消息号拒绝',locator=None);neg('其他学生事件不能代收',locator='other')
    neg('换题面回执拒绝',mode='wrongQuestion');neg('宿主原文与收稿字节不同拒绝',mode='changedMessage')
    neg('求助不得登记最终收稿',mode='help');neg('冻结后不得倒填本次收稿',rt=real)
    bad=dict(session,投递回执=[]);neg('题面未实际投递拒绝',sess=bad)
    bad=copy.deepcopy(pre);bad['activeAttempts'][stage]['attemptId']='另一尝试';neg('同阶段另一尝试拒绝',rt=bad)
    tmpdir=g.SESS/'草稿'/'第01天';tmpdir.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix='15-收稿-',suffix='.md',dir=tmpdir,delete=False) as stream:
        path=Path(stream.name)
    path.write_text('---\n类型：事务\n阶段：'+stage+'\n学生事件：'+mid+'\n收稿：'+header+'\n---\n收到')
    class AtBoundary(Exception):pass
    captured=[]
    def capture(sess,typ,st,body,name,sourcehash,src,rv,rules,extra):
        captured.append(dict(day=1,M=2,类型=typ,阶段=st,投递SHA256='e'*64,**extra));raise AtBoundary
    def adapter(side,op,payload):
        assert op=='read-student-submission' and payload==expected
        return dict(verified=True,readOnly=True,binding=expected,studentMessage=msg,intentReview=fd['intentReview'])
    with contextlib.ExitStack() as env,contextlib.redirect_stdout(io.StringIO()) as log:
        for k,v in {'current_session':lambda:session,'verify_capability':lambda _:None,'remote_session':lambda *a,**k:None,
                    'head_rules_differ':lambda:False,'receipt_now':lambda:{},'runtime':lambda:pre,'do_release':capture,'native_ok':adapter}.items():
            env.enter_context(patch.object(g,k,v))
        try:g.cmd_check(types.SimpleNamespace(draft=str(path),student_prev=''))
        except AtBoundary:pass
    path.unlink()
    test('正常核命令在冻结前产生精确的收稿放行意向',len(captured)==1 and captured[0]['收稿凭据']==proof,log.getvalue())
    sess=dict(session,releases=[q,captured[0]],投递回执=session['投递回执']+[dict(messageId='仅试验收稿',payloadSHA256='e'*64)])
    neg('同一事件同一原件不能重复收稿',sess=sess)
    un={};index,received,checked,issues=g.submission_events(sess,pre,reg,un)
    test('待冻结事件不算已冻结或已核',mid in un and not issues and not checked,issues)
    test('冻结前待办带实际学生事件',any(str(mid) in w and '待冻结' in w for w in g.waiting_submissions(sess,pre)))
    # 真正调用原R5纯函数；历史终稿数据作输入，只在仓外的内存副本重演该次freeze。
    frozen=g.class_gate().freeze_trusted_learning_draft(reg,pre,b['learningTaskId'],fd)
    un={};index,received,checked,issues=g.submission_events(sess,frozen,reg,un)
    test('真实R5冻结后以学生事件、稿版和字节桥接到原收稿',not issues and not un and len(received)==1 and not checked,issues)
    orig=next(iter(received));test('冻结绑定活动尝试及真实版本',orig[0]==key and orig[2]==b['attemptId'] and orig[5]==fd['draftVersionId'])
    problem=g.answers_vs_checks(pre,frozen,sess,[])
    test('真正收稿在先但尚未核答仍禁普通保存',any('收稿之后' in x and '核答' in x for x in problem),problem)
    wrong=copy.deepcopy(frozen);wrong['frozenDrafts'][key]['actualDraft']+='改'
    _,r,_,issues=g.submission_events(sess,wrong,reg)
    test('同事件改写冻稿拒绝',not r and bool(issues),issues)
    wrong=copy.deepcopy(frozen);wrong['frozenDrafts'][key]['taskBinding']['attemptId']='另一轮'
    _,r,_,issues=g.submission_events(sess,wrong,reg)
    test('同内容借另一尝试拒绝',not r and bool(issues),issues)
    test('受保护账和照片未被测试改写',base_sha==g.sha_file(root/g.RUNTIME))
    Path(args.out).write_text(json.dumps(dict(核心SHA256=g.sha_file(root/'发送闸门.py'),通过=len(out),总数=len(out),
         测试边界='仓外内存重演真实原冻结函数，宿主取件与投递为受控替身，未发送及写回正式数据。',用例=out),ensure_ascii=False,indent=2)+'\n')
    print('通过',len(out))
if __name__=='__main__':main()
