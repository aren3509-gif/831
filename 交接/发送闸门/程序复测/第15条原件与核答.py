"""读取无远端/tmp候选副本；真实正文、照片、分类、审查包和核答守卫，外部独审、题源及课堂边界用明示测试替身。"""
import argparse, contextlib, copy, hashlib, importlib.util, io, json, os, subprocess, tempfile, types
from pathlib import Path
from unittest.mock import patch
from PIL import Image

def load(root):
    spec=importlib.util.spec_from_file_location('test_gate_15',root/'发送闸门.py')
    gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate);return gate

def main():
    parser=argparse.ArgumentParser();parser.add_argument('copy');parser.add_argument('--输出',dest='output',required=True)
    args=parser.parse_args();root=Path(args.copy).resolve()
    assert root.is_relative_to('/tmp') and subprocess.check_output(['git','-C',root,'remote']).strip()==b''
    g=load(root);reg=g.registry();rt=g.runtime()
    history_sha=g.sha_file(root/g.RUNTIME);assert history_sha=='045a23d59195208404f9e12fd1ed2932444f1ba111df67e3dfa9b34c15156529'
    all_drafts={};g.submission_index(rt,drafts=all_drafts);output=[];images={}
    def test(label,ok,details=None):
        row={'用例':label,'符合':bool(ok)}
        if details is not None:row['实测']=details
        output.append(row)
        if not ok:raise AssertionError(row)
    class AtBoundary(Exception):pass
    texts={'A3':['两笔支出都写对了。','两个购买数量的数值都对，第二种商品的单位应为杯。','原效用的平方根算对了。','最后一项写出了达到上界的买法，还缺两处说明。上界限制的是两种购买量的乘积，还要说明为什么所有买法都不能超过它。'],
           'B1':['三笔支出都按各自的单价乘购买数量计算，关系写对了。','你写出的预算关系正确。课堂时序也记下了你对三笔支出单位的正确口答。','三种购买数量都按对应的支出除以单价还原，关系写对了。']}
    tmpdir=g.SESS/'草稿'/'第01天';tmpdir.mkdir(parents=True,exist_ok=True)
    verdicts={'A3':['correct','partial','correct','partial'], 'B1':['correct']*3}
    for task in ('A3','B1'):
        ident,fd=next((ident,fd) for ident,fd in all_drafts.items() if ident[0].startswith('R5-FIRST:'+task+'#'))
        photo=fd['attachmentRefs'][0];path=root/photo['sourceRef']
        with Image.open(path) as img:
            img.load();images[task]=dict(照片SHA256=g.sha_file(path),格式=img.format,像素宽高=list(img.size))
        test(task+'登记原照片字节和真实图像解码',images[task]['照片SHA256']==photo['sha256'] and min(images[task]['像素宽高'])>0)
        with tempfile.NamedTemporaryFile(prefix='15-'+task+'-',suffix='.md',dir=tmpdir,delete=False) as f:
            draft_path=Path(f.name)
        ref='照片 '+photo['sourceRef']+' sha256='+photo['sha256']
        session=dict(day=1,state='open',side='GPT',segments=[],releases=[])
        def prepare(typ='核答反馈',reference=ref,parts=None):
            lines=texts[task] if parts is None else parts
            body='【核答】\n'+'\n'.join(lines)
            raw='---\n类型：'+typ+'\n阶段：'+ident[4]+'\n学生原答：'+reference+'\n写稿人：第15条测试作者\n---\n'+body
            draft_path.write_bytes(raw.encode());return body
        def run(label,*,wanted=None,noreview=False,hostfault=None,parts=None,typ='核答反馈',reference=ref,scope_copy=None):
            body=prepare(typ,reference,parts)
            cases_rt=scope_copy or rt;viewed=[]
            def test_host(side,op,payload):
                assert op=='verify-review'
                p=payload['studentPhotoReview']; attachments=p['原件']
                for a in attachments:
                    with Image.open(root/a['sourceRef']) as im:im.load()
                    assert hashlib.sha256((root/a['sourceRef']).read_bytes()).hexdigest()==a['sha256']
                viewed.extend(a['sha256'] for a in attachments)
                hid='隔离试验运行-'+task; principal='隔离试验者'
                inspection=dict(runId=hid,reviewerPrincipal=principal,requestSHA256=g.evidence.digest(p),viewedAttachments=attachments,
                                verifiedQuotes=[dict(text=w,imageSHA256=attachments[0]['sha256'],location='隔离样例图中第1项') for w in p['须对图核实的引文']])
                if hostfault=='missing': inspection=None
                if hostfault=='other_run': inspection['runId']='另一次运行'
                if hostfault=='missing_photo':inspection['viewedAttachments']=[]
                if hostfault=='other_photo':inspection['viewedAttachments']=[dict(attachments[0],sha256='0'*64)]
                if hostfault=='bad_quote':inspection['verifiedQuotes']=[]
                return dict(independent=True,blind=True,runId=hid,reviewerPrincipal=principal,
                            authorPrincipals=['隔离试验作者'],model='测试模型',effort='测试强度',freshRun=True,
                            challengeId='挑战-'+task,challengeVerified=True,delegatorPrincipal='隔离试验作者',studentPhotoInspection=inspection)
            def local_review(p,raw,body,typ,n,side,sealed):
                assert n==1 and side=='GPT' and not sealed
                packet=g.make_packet(p)
                # 测试运行没有独审授权。本层只喂接口字段，既不造课堂审单文件，也不测试独审内容得分。
                rv={'审查端':'GPT','宿主审查号':'LOCAL-TEST','结论':'通过','模型':'测试模型','强度':'测试强度','审查者':'隔离试验者'}
                with patch.object(g,'validate_review',return_value=[]), patch.object(g,'review_semantic_problems',return_value=[],create=True), patch.object(g.evidence,'host_request',test_host):
                    evidence,errors=g.verify_review_file(p,rv,packet,side,numbered=False)
                return ([evidence] if evidence else []),errors
            def test_gold(side,op,payload):
                assert op=='verify-economics'
                assert payload.get('既有课堂观察')==expected_history
                scope=payload['逐输出核答'];bind=scope['小问绑定']; lines=body.splitlines()[1:]
                claims=[dict(quote=line,outputKey=row['输出'],questionId=row['小问'],correct=True,
                             studentVerdict=verdict,result='测试待验输出',
                             sourceRef=photo['sha256'],method='独立题源接口替身') for row,line,verdict in zip(bind,lines,verdicts[task])]
                return dict(goldId='仅测试',sourceEvidenceId='隔离试验',verifierRunId='独立题源试验运行',verifierPrincipal='独立题源试验',
                            boundPayloadSHA256=g.evidence.digest(payload),allClaimsAndConditionsVerified=True,independentOfDraftAndReviews=True,
                            claims=claims,claimSetSHA256=g.evidence.digest(claims),assessmentSHA256=g.evidence.digest(scope))
            def capture(*args,**kw):raise AtBoundary()
            log=io.StringIO();through=False
            with contextlib.ExitStack() as env,contextlib.redirect_stdout(log):
                for name,value in {'current_session':lambda:session,'verify_capability':lambda _:None,'remote_session':lambda *a,**k:None,
                                   'head_rules_differ':lambda:False,'receipt_now':lambda: {'pendingCandidates':[{'id':'STAGE:'+ident[4]}]},
                                   'runtime':lambda:cases_rt,'native_ok':test_gold,'do_release':capture}.items():
                    env.enter_context(patch.object(g,name,value))
                if not noreview: env.enter_context(patch.object(g,'reviews_for',local_review))
                try:g.cmd_check(types.SimpleNamespace(draft=str(draft_path),student_prev=''))
                except AtBoundary:through=True
                except g.GateError as exc:print(str(exc))
            detail=log.getvalue().strip()
            if wanted is None:
                test(task+' '+label,through and viewed==[photo['sha256']],{'到达待投递边界':through,'实际解码照片数':len(viewed),'发送数':0})
            else:
                test(task+' '+label,not through and wanted in detail,detail[:420])
        prepare()
        packet=g.make_packet(draft_path)
        p=packet['作答照片核查']
        test(task+' 完整审查包绑定冻结尝试、有序照片和原文指纹',
             p['作答绑定']==g.binding_fields(ident) and p['原件']==[photo] and any(q['id']=='Q-K01' for q in packet['逐项']),
             dict(审查包SHA256=g.evidence.digest(packet),问题数=len(packet['逐项'])))
        observation = fd['historicalSubmissionEvidence']
        expected_history = {key:observation[key] for key in ('sourceLog','submittedAt','actualAssessment','helpStatus')}
        expected_history['冻结记录SHA256'] = g.evidence.digest(fd)
        test(task+' 照片审查包同看已冻结的课堂观察及受助记录',packet.get('既有课堂观察')==expected_history)
        run('照片反馈正常入口逐问核完')
        run('无独审文件拦截',noreview=True,wanted='需要 1 份')
        run('独审未提供阅图事件拦截',hostfault='missing',wanted='查看原照片')
        run('阅图来自另一次运行拦截',hostfault='other_run',wanted='查看原照片')
        run('少读原件拦截',hostfault='missing_photo',wanted='查看原照片')
        run('另一照片阅读回执拦截',hostfault='other_photo',wanted='查看原照片')
        run('插入未经核实的原话拒绝',parts=[texts[task][0]+'〈测试中不存在的引文〉',*texts[task][1:]],hostfault='bad_quote',wanted='核实每处原答引文')
        run('漏一小问拒绝',parts=texts[task][:-1],wanted='小问漏核')
        run('照片不得纯判定',typ='纯判定',parts=['①〈原图〉：对'],wanted='照片原答不许纯判定')
        run('照片冒充文本文件可控拒绝',reference=ref.replace('照片 ','文件 ',1),wanted='不能当作文字文件')
        run('错误照片指纹拒绝',reference=ref[:-64]+'0'*64,wanted='原稿与本次阶段')
        invalid=copy.deepcopy(rt);invalid['frozenDrafts'][ident[0]]['intent']='help'
        run('求助稿已有冻结标记仍不能核成最终',scope_copy=invalid,wanted='可信最终稿')
        mixed=copy.deepcopy(rt);mixed['frozenDrafts'][ident[0]]['actualDraft']='附图'
        run('改写原稿不能取得原独审',scope_copy=mixed,wanted='可信最终稿')
        draft_path.unlink()
    for task,typ in [('T08','纯判定'),('A2','核答反馈')]:
        ident,fd=next((k,v) for k,v in all_drafts.items() if ('T08.base:powers' if task=='T08' else 'A2#ROUND') in k[0])
        source=fd['actualDraft']; assert source
        lines=([g.CIRCLED[i]+'〈'+x+'〉：对' for i,x in enumerate(source.splitlines())] if task=='T08' else
               ['你写了花完预算的结论，还漏了存在两种商品都购买且效用为正的方案这一前提。','你从两笔支出还原出了两种购买数量。','你写下的乘积〈ts=10w×4(1-w)=40w(1-w)〉与要比较的式子一致。'])
        body='【核答】\n'+'\n'.join(lines); session=dict(day=1,state='open',side='GPT',segments=[],releases=[])
        with tempfile.NamedTemporaryFile(prefix='15-'+task+'-',suffix='.md',dir=tmpdir,delete=False) as f:
            p=Path(f.name)
        p.write_text('---\n类型：'+typ+'\n阶段：'+ident[4]+'\n学生原答：冻结稿 '+ident[0]+'\n写稿人：第15条测试作者\n---\n'+body)
        def source_result(side,op,payload):
            assert op=='verify-economics';scope=payload['逐输出核答'];rows=scope['小问绑定']
            claims=[dict(quote=line,outputKey=row['输出'],questionId=row['小问'],correct=True,
                         studentVerdict='partial' if task=='A2' and i==0 else 'correct',
                         sourceRef=scope['冻结记录SHA256'],method='本地既有文本证据的接口替身',result='本测试逐项') for i,(row,line) in enumerate(zip(rows,lines))]
            return dict(goldId='测试',sourceEvidenceId='测试',verifierRunId='测试题源',verifierPrincipal='测试题源',
                        independentOfDraftAndReviews=True,allClaimsAndConditionsVerified=True,claims=claims,claimSetSHA256=g.evidence.digest(claims),
                        boundPayloadSHA256=g.evidence.digest(payload),assessmentSHA256=g.evidence.digest(scope))
        def capture(*args,**kwargs):raise AtBoundary
        with contextlib.ExitStack() as env,contextlib.redirect_stdout(io.StringIO()) as log:
            for k,v in {'current_session':lambda:session,'verify_capability':lambda _:None,'remote_session':lambda *a,**k:None,
                        'head_rules_differ':lambda:False,'receipt_now':lambda:{'pendingCandidates':[{'id':'STAGE:'+ident[4]}]},
                        'native_ok':source_result,'do_release':capture}.items():
                env.enter_context(patch.object(g,k,v))
            if typ=='核答反馈':
                env.enter_context(patch.object(g,'reviews_for',return_value=([dict(principal='测试非作者',runId='仅测试')],[])))
            reached=False
            try:g.cmd_check(types.SimpleNamespace(draft=str(p),student_prev=''))
            except AtBoundary:reached=True
        p.unlink()
        test(task+' 真实文字与原引文经核命令逐输出核回',reached,log.getvalue().strip())
    test('原运行账逐字节不变',g.sha_file(root/g.RUNTIME)==history_sha)
    result=dict(测试范围='核、审查包、照片原件与逐输出核验。无真实平台签发、投递或课程事实写入。',替身='环境授课权/能力/只读简报；测试阅图宿主与题源；独审内容评分未在正例中运行。实际读取原照片、真实计算机规则与独审缺件负例。',核心SHA256=g.sha_file(root/'发送闸门.py'),运行账SHA256=history_sha,照片=images,通过=len(output),总数=len(output),用例=output)
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('通过 %d 个局部断言'%len(output))
if __name__=='__main__': main()
