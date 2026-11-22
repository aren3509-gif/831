"""一个真实登记接手题和原照片走仓外实收、原冻结与独立编号核答。"""
import argparse
from contextlib import ExitStack, closing, redirect_stdout
import copy
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch

from 第15条受控照片同链 import feedback_lines, initialize, module, RUNTIME, encoded, git, sha_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--受控程序', type=Path, required=True)
    args = parser.parse_args()
    source = args.candidate.resolve()
    assert source.is_relative_to('/tmp') and not git(source, 'remote')
    receiver = module(args.受控程序.resolve(), 'inline_student_receiver')
    run = initialize(source, False)
    root = run / 'checkout'
    g = module(root / '发送闸门.py', 'inline_guide_release')
    original_runtime = sha_file(source / RUNTIME)
    runtime, reg = g.runtime(), g.registry()
    day = runtime['day']
    key = next(k for k in runtime['frozenDrafts'] if k.startswith('R5-FIRST:A3#'))
    draft = copy.deepcopy(runtime['frozenDrafts'][key])
    binding = draft['taskBinding']
    write, check, attempt = binding['writeStageId'], binding['checkStageId'], binding['attemptId']
    stage = next(p['stageId'] for s in g.day_stages(reg,day) if s['stageId']==write for p in s['prerequisites'])
    material = next(m for m in reg['materials'] if m['stageId']==write and m['audience']=='student'
                    and m['contentType']=='netQuestion')
    question = g.project_source('材料 '+material['materialId']+'｜全部主字段',reg,day)[0]
    [image] = draft['attachmentRefs']
    prefreeze = copy.deepcopy(runtime)
    del prefreeze['frozenDrafts'][key]
    prefreeze['currentStageId'] = binding['freezeStageId']
    presubmit = copy.deepcopy(prefreeze)
    presubmit['currentStageId'] = write
    presubmit['activeAttempts'][write]['writeClosed'] = False
    presubmit['activeAttempts'][write].pop('writeCloseEvidence',None)
    (root/RUNTIME).write_bytes(encoded(presubmit))
    (root/'.git/831-teaching-session').write_text('isolated-inline-feedback-test')
    g.save_session(dict(day=day,state='open',side='GPT',segments=[],releases=[]))
    service = receiver.Service(run,root,run/'origin.git','GPT',None,None)
    original_intent = draft['intentReview']
    expected_inputs = {}
    lines = feedback_lines()['A3']
    feedback_body = '【核答】\n'+'\n'.join(lines)
    reservations, lookups = [], []

    def provider(op,payload):
        if op == 'read-student-submission':
            message,intent = expected_inputs[payload['studentMessageId']]
            return dict(verified=True,readOnly=True,binding=payload,studentMessage=message,intentReview=intent)
        if op == 'reserve-release':
            reservations.append(payload['key'])
            proof = dict(verified=True,reservationId='WAREHOUSE-ONLY-'+payload['key'],payloadSHA256=g.evidence.digest(payload['wire']),
                         noUnapprovedEvents=True,studentContextVerified=True,previousImagesVerified=True,
                         currentStageVerified=True,clockVerified=True,requirementsVerified=True)
            if 'teachingDeadlineUTC' in payload:
                proof['teachingDeadlineUTC']=payload['teachingDeadlineUTC']
            return proof
        assert op == 'verify-economics'
        scope = payload.get('逐输出核答')
        claims = [dict(quote='这里先说明预算关系。',correct=True,sourceRef='仓外测试文句',
                       method='仓外接口夹具',result='本句没有数学条件断言')]
        if scope:
            assert payload['正文SHA256']==g.sha_text(feedback_body) and scope['照片原件']==[image]
            [output] = scope['注册输出']
            claims = [dict(quote=lines[0],outputKey=output,correct=True,studentVerdict='partial',sourceRef=image['sha256'],
                           method='仓外接口夹具',result='原照片逐问评读见此前非作者阅图说明')]
        return dict(verified=True,goldId='WAREHOUSE-ONLY-GOLD',sourceEvidenceId='WAREHOUSE-ONLY-SOURCE',
                    verifierRunId='WAREHOUSE-ONLY-RUN',verifierPrincipal='WAREHOUSE-ONLY-ROLE',
                    independentOfDraftAndReviews=True,allClaimsAndConditionsVerified=True,claims=claims,
                    boundPayloadSHA256=g.evidence.digest(payload),claimSetSHA256=g.evidence.digest(claims),
                    assessmentSHA256=g.evidence.digest(scope))

    def host(side,op,payload):
        if op=='lookup-release':
            lookups.append(payload['key'])
        return service.handle(op,payload)

    def review(path,raw,body,typ,n,side,sealed,**kw):
        evidence = dict(runId='WAREHOUSE-ONLY-REVIEW',principal='WAREHOUSE-ONLY-REVIEWER')
        if typ=='核答反馈':
            photo = g.make_packet(path)['作答照片核查']
            assert photo['原件']==[image]
            evidence['作答阅图']=dict(runId=evidence['runId'],reviewerPrincipal=evidence['principal'],
                requestSHA256=g.evidence.digest(photo),viewedAttachments=[image],verifiedQuotes=[])
        return [evidence],[]

    def cmd(path, wanted=None):
        with redirect_stdout(io.StringIO()) as captured:
            rc = g.main(['核',str(path)])
        assert (rc==0 if wanted is None else rc==1 and wanted in captured.getvalue()), captured.getvalue()
        return captured.getvalue()

    day_folder = g.SESS/'草稿'/f'第{day:02d}天'
    day_folder.mkdir(parents=True,exist_ok=True)

    def file(name, typ, stage_id, text, header=''):
        path = day_folder/(name+'.md')
        path.write_text(f'---\n类型：{typ}\n阶段：{stage_id}\n写稿人：仓外测试\n{header}---\n{text}')
        return path

    service.provider_call = provider
    deadline = (datetime.now(timezone.utc)+timedelta(minutes=8)).isoformat()
    try:
        with ExitStack() as patches:
            for name, value in dict(hold_authority=lambda *_:None,verify_capability=lambda *_:None,
                    backtrace_problems=lambda:[],head_rules_differ=lambda:False,
                    receipt_now=lambda:{'pendingCandidates':[{'id':'STAGE:'+check}]},
                    teaching_deadline=lambda rt,day,kind,side:None if kind in g.CLOCK_EXEMPT_TYPES else deadline).items():
                patches.enter_context(patch.object(g,name,value))
            patches.enter_context(patch.object(g.evidence,'host_request',host))
            body = '先看这一段用到的预算关系。做完后交回你的过程和结论。\n\n'+question
            lecture = file('仓外讲解含接手题','讲解',stage,body)
            saved = g.load_session(day)
            meta = dict(接手题绑定=[dict(阶段=write,材料=material['materialId'],题面SHA256=g.sha_text(question))])
            number,lecture_record = g.do_release(saved,'讲解',stage,body,g.rel(lecture),sha_file(lecture),'隔离登记夹具',[],g.rules(),meta)
            qkey = f'release:{day}:{number}'
            loc_expected = g.receipt_question(saved,write)
            assert loc_expected['key']==qkey and number==1
            assert g.question_release_stages(dict(lecture_record,接手题绑定=[]))==()
            again = file('旧封存单发同题','接手题',write,question)
            try:
                g.do_release(saved,'接手题',write,question,g.rel(again),sha_file(again),'旧封存路线夹具',[],g.rules(),{})
            except g.GateError as exc:
                assert '不再另发同题' in str(exc)
            else:
                raise AssertionError('同一接手题产生了重复投递')

            half = copy.deepcopy(runtime)
            half['frozenDrafts'][key]['submittedAsFinal'] = False
            assert not g.pending_feedback_problems(reg,half,saved,'答疑')

            reading = '[测试]核给定量。\n核可选量。\n核要交的结果。'
            reading_event = receiver.student(run,reading,key='inline-reading',question=qkey,reading=True)
            rid = reading_event['id']
            expected_inputs[rid] = (dict(messageId=rid,text=reading,attachmentRefs=[]),
                dict(sourceMessageId=rid,intent='draft',purpose='reading-check',quotedEvidence=reading,reason='仓外三行读题'))
            observed, reading_proof = g.read_guided_reading(saved,reg,presubmit,write,rid)
            assert observed==reading and reading_proof['binding']['question']==loc_expected

            student = receiver.student(run,'[测试]',key='inline-final',question=qkey,attachments=[image['sourceRef']])
            eid = student['id']
            message = dict(messageId=eid,text='',attachmentRefs=[image])
            intent = dict(original_intent,sourceMessageId=eid)
            expected_inputs[eid] = message,intent
            draft.update(studentMessage=message,intentReview=intent,
                         submissionBinding=dict(draft['submissionBinding'],sourceMessageId=eid))
            ref = f'照片 {image["sourceRef"]} sha256={image["sha256"]}'
            receipt = file('仓外实收','事务',write,'收到。',f'学生事件：{eid}\n收稿：{ref} 阶段={write} 尝试={attempt}\n')
            cmd(receipt)
            assert g.load_session(day)['releases'][-1]['收稿凭据']['binding']['question']==loc_expected
            (root/RUNTIME).write_bytes(encoded(prefreeze))
            after = g.class_gate().freeze_trusted_learning_draft(reg,prefreeze,binding['learningTaskId'],draft)
            (root/RUNTIME).write_bytes(encoded(after))

            scores = file('先评分','得分率',check,'本次仍需要核对具体结果。')
            talk = file('先讲解','答疑',check,'这里先说明预算关系。')
            feedback = file('合并负样','核答反馈',check,feedback_body+'\n\n### 小结\n\n后续再做同型练习。',f'学生原答：{ref}\n')
            cmd(feedback,'核答须独立一条')
            praise = file('泛评负样','核答反馈',check,'【核答】\n做得不错。',f'学生原答：{ref}\n')
            cmd(praise,'泛泛点评不能代替具体核答')
            feedback = file('本稿独立核答','核答反馈',check,feedback_body,f'学生原答：{ref}\n')
            cmd(feedback,'需要 1 份')
            patches.enter_context(patch.object(g,'reviews_for',review))
            cmd(scores,'先单独核答')
            cmd(talk,'先单独核答')
            output = cmd(feedback)
            assert output.rstrip().endswith(f'第{day}天·第3条')
            repeated = cmd(feedback)
            assert repeated==output and lookups==[f'release:{day}:3']
            cmd(talk)
        session = g.load_session(day)
        assert [r['类型'] for r in session['releases']]==['讲解','事务','核答反馈','答疑']
        _,received,checked,issues = g.submission_events(session,after,reg)
        assert len(received)==len(checked)==1 and not issues
        with closing(receiver.connection(service.db,True)) as con:
            deliveries = con.execute('SELECT key,at,receipt FROM delivery ORDER BY rowid').fetchall()
        assert reservations==[f'release:{day}:{m}' for m in range(1,5)]==[r[0] for r in deliveries]
        assert list(map(json.loads,(r[2] for r in deliveries))) == g.existing_delivery_receipts(session)
        assert sha_file(source/RUNTIME)==original_runtime
        print(json.dumps(dict(范围='仓外受控真实输入及实收，独审/经济学/授课前置为明示夹具，无正式课堂。',
            核心SHA256=sha_file(source/'发送闸门.py'),运行账SHA256=original_runtime,
            实收编号=[r[0] for r in deliveries],原题面绑定=loc_expected,读题同锚=True,照片SHA256=image['sha256'],
            同题拒另发=True,半稿不触发待核=True,混发小结拒绝=True,泛评拒绝=True,先讲与先评分拒绝=True,
            核答缺审拒绝=True,第二次核答查回原号=lookups[0],
            实收核答UTC=deliveries[2][1],全部已注册输出核回=True),ensure_ascii=False,indent=2))
    finally:
        service.http.shutdown()


if __name__=='__main__':
    main()
