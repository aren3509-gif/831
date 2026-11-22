"""在已提交的旧运行Git树回放真实R5入口，仅写临时测试请求，不写学习事实。"""
import argparse, datetime, hashlib, importlib.util, json, subprocess, tempfile
from pathlib import Path
from unittest.mock import patch
SOURCE='eff81fac945a8e5f1681e93cef87c59860583bf2'
RUN='方案/课堂执行/正式课堂运行证据R5.json'
GATE='方案/课堂执行/课堂准入核验R5.py'
def main():
    ap=argparse.ArgumentParser();ap.add_argument('source');ap.add_argument('--输出',required=True,dest='out');a=ap.parse_args()
    src=Path(a.source).resolve()
    items=[]
    with tempfile.TemporaryDirectory(prefix='831-15-history-',dir='/tmp') as td:
        root=Path(td)
        with subprocess.Popen(['git','-C',src,'archive',SOURCE],stdout=subprocess.PIPE) as archive:
            subprocess.run(['tar','-xf','-','-C',root],stdin=archive.stdout,check=True)
            assert archive.wait()==0
        # 只在临时历史树执行，固定钟至当时真实最后一次观察。
        rt=json.loads((root/RUN).read_bytes());baseline=(root/RUN).read_bytes()
        spec=importlib.util.spec_from_file_location('r5_history_15',root/GATE);api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
        reg=json.loads((root/'方案/课堂执行/已审课堂活动登记R5.json').read_bytes())
        sid=rt['currentStageId'];m=next(x for x in reg['materials'] if x['stageId']==sid and x['audience']=='student')
        t=next(x for x in reg['learningTasks'] if x['writeStageId']==sid)
        stamp=datetime.datetime.fromisoformat(rt['occupiedClock']['lastObservedAtUTC'].replace('Z','+00:00'))
        class Clock(datetime.datetime):
            @classmethod
            def now(cls,tz=None):return stamp.astimezone(tz) if tz else stamp.replace(tzinfo=None)
        rows=[('半稿','draft','我还没写完，先写到这。','present-unchecked'),('求助','help','我只问这一处，这一步怎么写？','pending-review'),
              ('教学批评','critique','你还没讲这一步的依据。','pending-review'),('学生明说留空','draft','第二问先空着，我在写第一问。','unanswered')]
        def check(label,request,allowed):
            path=root/'本次测试输入.json';path.write_text(json.dumps(request,ensure_ascii=False))
            reply=api.inspect_current(request_path=str(path))
            ok=reply['allowed']==allowed and reply.get('readOnly') is True and reply['studentFactsWritten']==0
            assert ok,(label,reply)
            items.append(dict(用例=label,允许=reply['allowed'],写入学生事实=reply['studentFactsWritten'],原因=reply['reasons'][:3]))
        import copy
        with patch('datetime.datetime',Clock):
            for lab,intent,text,status in rows:
                mid='isolated-'+intent+'-'+status
                request=dict(action='recordProgress',activityId=m['activityId'],stageId=sid,materialId=m['materialId'],audience='teacher',
                     studentMessage=dict(messageId=mid,text=text,attachmentRefs=[]),
                     intentReview=dict(intent=intent,sourceMessageId=mid,reason='仓外合成事件的原话表明'+lab,quotedEvidence=text),
                     progress=dict(actualSnapshot=text,draftVersionId=mid,outputObservations=[dict(outputKey=t['outputKeys'][0],status=status)]))
                check(lab+'走过程记录',request,True)
                bad=copy.deepcopy(request);bad['action']='recordAssessment';check(lab+'不得冒最终成绩',bad,False)
                bad=copy.deepcopy(request);bad['progress']['wholeResult']='correct';check(lab+'不得附整问通过',bad,False)
            bad=copy.deepcopy(request);bad['studentMessage']={};bad['intentReview']={};check('学生尚无回答时不得造提交事件',bad,False)
            bad=copy.deepcopy(request);bad['intentReview']['quotedEvidence']='替换了原话';check('替换判读引句拒绝',bad,False)
            bad=copy.deepcopy(request);bad['progress']['outputObservations'][0]['status']='incorrect';check('把留空直接判错拒绝',bad,False)
            # 此独立请求核实委托边界：原接口允许教师自填快照；不授目前已逐字持久化。
            bad=copy.deepcopy(request);bad['progress']['actualSnapshot']='与消息不同的测试快照'
            check('受保护原接口单用时仍允许不同快照（已知边界）',bad,True)
        assert baseline==(root/RUN).read_bytes()
        out=dict(来源Git=SOURCE,正式课堂运行账SHA256=hashlib.sha256(baseline).hexdigest(),
                 原准入SHA256=hashlib.sha256((root/GATE).read_bytes()).hexdigest(),观察时刻=stamp.isoformat(),
                 通过=len(items),总数=len(items),边界='仓外合成学生消息穿过真实历史inspect_current，全部为只读准入，零事实写入。',用例=items)
        Path(a.out).write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print('通过',len(items))
if __name__=='__main__':main()
