"""在 831 仓外核答原件上验证同稿两栏、独立两审和原答卷授权边界。"""
import argparse
from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from 第15条受控照片同链 import feedback_lines, module, RUNTIME, git, sha_file


def run(root):
    g = module(root/'发送闸门.py', 'combined_assessment_test')
    reg, rt = g.registry(),g.runtime()
    before = sha_file(root/RUNTIME)
    drafts = {}
    g.submission_index(rt, include_history=False, drafts=drafts)
    ident = next(key for key in drafts if key[0].startswith('R5-FIRST:A3#'))
    original = drafts[ident]
    day, stage = rt['day'],ident[4]
    sess = dict(day=day,side='GPT',state='open',segments=[],releases=[])
    base_approval = g.approved_answer_for_feedback
    prepared = base_approval(reg,rt,sess,ident,live=False)
    answer = prepared['body']
    material = prepared['items'][0]['材料']
    [image] = original['attachmentRefs']
    lines = feedback_lines()['A3']
    feedback = '【核答】\n'+'\n'.join(lines)
    combined = feedback+'\n\n【规范答卷】\n'+answer
    assert g.split_feedback_answer(combined) == (feedback,answer)
    assert g.split_feedback_answer(combined+'\n')[1] == answer+'\n'

    fmt_negatives = dict(缺规范答卷=feedback,逆序='【规范答卷】\n'+answer+'\n'+feedback,
        栏位空白='【核答】\n\n【规范答卷】\n'+answer,重复标题=combined+'\n【规范答卷】\n重发')
    for text in fmt_negatives.values():
        assert g.split_feedback_answer(text) is None and g.feedback_structure_problems(text,'核答反馈')
    assert g.feedback_structure_problems('【核答】\n很好。\n【规范答卷】\n'+answer,'核答反馈')
    assert g.feedback_structure_problems(feedback+'\n### 小结\n择型训练。\n【规范答卷】\n'+answer,'核答反馈')
    try:
        base_approval(reg,rt,sess,ident,live=True)
    except g.GateError as exc:
        real_denial=str(exc)
    else:
        raise AssertionError('测试源实际封存状态已变，请按真实取文重新收证')

    cases, emitted, packets = {},[],[]
    live_fixture = False
    stage_receipt = {'pendingCandidates':[{'id':'STAGE:'+stage}]}

    def approval(registry,runtime,session,identity,*,live=True):
        if not live or not live_fixture:
            return base_approval(registry,runtime,session,identity,live=live)
        assert identity==ident
        return dict(prepared,projection=dict(作答绑定=g.binding_fields(ident),bodySHA256=g.sha_text(answer),
                                             attachments=g.attachment_manifest(answer)))

    def review(path, row, packet, side, numbered):
        assert numbered and packet['正文']==combined
        n=row['审查序号']
        assert packet['同条核答与规范答卷']==dict(核答=feedback,规范答卷=answer)
        assert packet['规范答卷原材料']==prepared['items']
        by_id={item['id']:item for item in packet['逐项']}
        assert not by_id['Q-K01']['可不适用'] and not by_id['Q-A06']['可不适用']
        assert g.review_anchor(packet,by_id['Q-K01'])==[feedback]
        assert g.review_anchor(packet,by_id['Q-A06'])==[answer]
        packets.append(g.evidence.digest(packet))
        photo=packet['作答照片核查']
        assert photo['原件']==[image]
        run,principal=f'isolated-run-{n}',f'isolated-reviewer-{n}'
        return dict(审查序号=n,runId=run,principal=principal,challengeId=f'isolated-challenge-{n}',
            作答阅图=dict(runId=run,reviewerPrincipal=principal,requestSHA256=g.evidence.digest(photo),
                       viewedAttachments=[image],verifiedQuotes=[])),[]

    wrong_anchor = False

    def native(_side, op, payload):
        assert op=='verify-economics'
        scope=payload['逐输出核答']
        assert payload['正文SHA256']==g.sha_text(combined) and scope['正文SHA256']==g.sha_text(feedback)
        assert len(payload['审查运行'])==2
        claims=[]
        for i,(row,line,verdict) in enumerate(zip(scope['小问绑定'],lines,('correct','partial','correct','partial'),strict=True)):
            claims.append(dict(quote=answer if wrong_anchor and i==0 else line,outputKey=row['输出'],questionId=row['小问'],
                correct=True,studentVerdict=verdict,sourceRef=image['sha256'],method='隔离逐输出接口夹具',result='复用已有原图评读'))
        return dict(goldId='scope-test',sourceEvidenceId='scope-test',verifierRunId='isolated-gold-run',
            verifierPrincipal='isolated-gold',independentOfDraftAndReviews=True,allClaimsAndConditionsVerified=True,
            claims=claims,claimSetSHA256=g.evidence.digest(claims),boundPayloadSHA256=g.evidence.digest(payload),
            assessmentSHA256=g.evidence.digest(scope))

    def send(sess, typ, actual_stage, body, path, sha, source, reviews, rules, extra):
        assert typ=='核答反馈' and actual_stage==stage and body==combined and len(reviews)==2
        assert extra['作答绑定']==g.binding_fields(ident)
        assert extra['规范答卷绑定']['projection']['bodySHA256']==g.sha_text(answer)
        emitted.append((body,extra['规范答卷绑定']))
        return 1,{}

    folder=g.SESS/'草稿'/f'第{day:02d}天'
    folder.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='合并核答复测-',dir=folder) as location, ExitStack() as patches:
        path=Path(location)/'同条.md'
        def write(body, typ='核答反馈'):
            ref=f'照片 {image["sourceRef"]} sha256={image["sha256"]}'
            path.write_text(f'---\n类型：{typ}\n阶段：{stage}\n学生原答：{ref}\n写稿人：仓外复测\n---\n'+body)

        def call(label, expected=None):
            with redirect_stdout(io.StringIO()) as log:
                rc=g.main(['核',str(path)])
            text=log.getvalue()
            assert (rc==0 if expected is None else rc==1 and expected in text), (label,text)
            cases[label]=dict(退出=rc,检查=expected or '一次投递边界')

        for key_,value in dict(current_session=lambda:sess,verify_capability=lambda *_:None,remote_session=lambda *_,**__:None,
                              head_rules_differ=lambda:False,receipt_now=lambda:stage_receipt,
                              approved_answer_for_feedback=approval,verify_review_file=review,native_ok=native,do_release=send).items():
            patches.enter_context(patch.object(g,key_,value))
        write(feedback,'纯判定')
        call('旧纯判定不能单发','不能单发纯判定')
        write(feedback)
        call('缺答卷拒','一条消息须先写【核答】')
        write(combined)
        call('双审缺失拒','需要 2 份')
        for n in (1,2):
            path.with_suffix(f'.审查-{n}.json').write_text(json.dumps(dict(审查序号=n)))
            if n==1:
                call('一份正审仍拒','需要 2 份')
        call('原许可缺失仍拒',real_denial)
        assert not emitted
        wrong = combined[:-1] if not combined.endswith('\n') else combined+'\n'
        write(wrong)
        try:
            g.make_packet(path)
        except g.GateError as exc:
            assert '逐字不同' in str(exc)
        else:
            raise AssertionError('修改了标准答案的稿进入审查包')
        write(combined)
        live_fixture = True
        wrong_anchor = True
        call('借用答卷文字充当学生逐输出核答拒','逐输出核验缺少正文锚')
        wrong_anchor = False
        call('合并正例一次进入投递边界')
        assert len(emitted)==1 and len(set(packets))==2

    assert before==sha_file(root/RUNTIME)
    return dict(范围='受控课堂前置、独审验真、独立金标准及正例答卷原许可为夹具。实际原案静态可取；正常核无真实原许可时拒绝；唯一调用投递边界，未实际投递。',
                核心SHA256=sha_file(root/'发送闸门.py'),运行账SHA256=before,规范答卷SHA256=g.sha_text(answer),
                规范答卷材料=material,双审实际包指纹=sorted(set(packets)),原许可实际拒因=real_denial,用例=cases)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('candidate',type=Path)
    root=p.parse_args().candidate.resolve()
    assert root.is_relative_to('/tmp') and not git(root,'remote')
    print(json.dumps(run(root),ensure_ascii=False,indent=2))
