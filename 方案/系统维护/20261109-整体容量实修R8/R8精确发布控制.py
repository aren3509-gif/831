"""恢复实际通过后才发布同字节两控制；准备准入与正式开课授权分开。"""
from pathlib import Path
import hashlib,importlib.util,json,os
U=Path(__file__).resolve().parent;B=U.parents[2];P=U/'待发布控制'
GATE='方案/课堂执行/R5当前升级准入.json';STATE='系统状态.json'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
enc=lambda d:(json.dumps(d,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
def publish():
    assert not (U/'R8发布后当前一致性核验.json').exists(),'已有发布结果，禁止盲重跑'
    frozen=read(U/'R8最终冻结源清单.json');restored=read(U/'R8恢复实际读回.json')
    assert restored['allPassed'] is True and restored['sourceHashes']==frozen['sourceHashes']
    assert restored['finalControlSHA256']==frozen['controls'] and restored['formalStarted'] is False
    assert restored['frozenSourceManifestSHA256']==sha(U/'R8最终冻结源清单.json')
    assert restored['archiveSHA256']==sha(B/restored['archive']) and restored['manifestSHA256']==sha(B/restored['manifest'])
    review=read(B/frozen['nonAuthorReview']['file'])
    assert sha(B/frozen['nonAuthorReview']['file'])==frozen['nonAuthorReview']['sha256']
    assert review['passed'] is True and not review.get('errors') and review['sourceHashes']==frozen['sourceHashes']
    assert review['controls']==frozen['controls'] and review['publisherSHA256']==sha(Path(__file__))
    for rel,h in frozen['sourceHashes'].items():assert sha(B/rel)==h,rel
    for rel,h in frozen['protectedFacts'].items():assert sha(B/rel)==h,rel
    assert read(B/GATE)['fullAdmission'] is False
    before={rel:(B/rel).read_bytes() for rel in (STATE,GATE)}
    for rel,h in frozen['controls'].items():assert sha(P/rel)==h,rel
    assert read(P/GATE)['fullAdmission'] is True and read(P/GATE)['classroomReleaseAllowed'] is False
    assert read(P/STATE)['formalTeachingStarted'] is False
    written=[]
    try:
        for rel in (STATE,GATE):
            assert (B/rel).read_bytes()==before[rel]
            temp=U/('发布-'+Path(rel).name+'.tmp');assert not temp.exists()
            temp.write_bytes((P/rel).read_bytes());assert sha(temp)==frozen['controls'][rel]
            os.replace(temp,B/rel);written.append(rel)
        for rel,h in frozen['controls'].items():assert sha(B/rel)==h,rel
        spec=importlib.util.spec_from_file_location('r8_actual_gate',B/'方案/课堂执行/课堂准入核验R5.py')
        gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate);result=gate.inspect_current()
        assert result['allowed'] is False and result['reasons']==['正式学习尚未开始；不自动建立日期和学习结果'],result
        for rel,h in frozen['sourceHashes'].items():assert sha(B/rel)==h,rel
        for rel,h in frozen['protectedFacts'].items():assert sha(B/rel)==h,rel
    except BaseException:
        # 只回滚本次已写且仍为本次精确字节的控制，不碰学习文件。
        for rel in reversed(written):
            assert sha(B/rel)==frozen['controls'][rel]
            (B/rel).write_bytes(before[rel])
        raise
    out=dict(allPassed=True,sourceHashes=frozen['sourceHashes'],controls=frozen['controls'],realStudentFactsPreserved=frozen['protectedFacts'],
        actualGate=result,recoveryReportSHA256=sha(U/'R8恢复实际读回.json'),formalStarted=False,studentFactsWritten=False,
        fullAdmission=True,classroomReleaseAllowed=False,formalStartDate=None,currentFormalDay=None)
    (U/'R8发布后当前一致性核验.json').write_bytes(enc(out))
    print(json.dumps(dict(allPassed=True,fullAdmission=True,formalStarted=False,classroomReleaseAllowed=False),ensure_ascii=False))
if __name__=='__main__':publish()
