"""仅安装非作者已核的精确候选；保持准入关闭，不写课堂事实。"""
from pathlib import Path
import hashlib,json,os,zipfile
U=Path(__file__).resolve().parent;B=U.parents[2];O=U/'候选执行树'
GATE='方案/课堂执行/R5当前升级准入.json';STATE='系统状态.json'
enc=lambda x:(json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
sha=lambda b:hashlib.sha256(b).hexdigest()
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
def install():
    assert not (U/'R8安装实际读回.json').exists(),'已安装；禁止盲重跑'
    assert not (U/'R8安装事务清单.json').exists() and not (U/'R8安装必要前态.zip').exists(),'已有安装事务或唯一前态备份；先核中断，不盲覆盖/重跑'
    base=read(U/'R8当前源基线.json');facts=base['protectedFacts']
    review=read(U/'独立复查/R8最终候选非作者审查.json')
    mechanical=read(U/'R8当前实物验证.json')
    assert review.get('passed') is True and not review.get('errors') and mechanical.get('passed') is True and not mechanical.get('errors')
    assert review.get('mechanicalReportSHA256')==sha((U/'R8当前实物验证.json').read_bytes())
    assert review.get('installerSHA256')==sha(Path(__file__).read_bytes())
    approved=review['candidateHashes']
    names={p.relative_to(O).as_posix() for p in O.rglob('*') if p.is_file() and '__pycache__' not in p.parts}-{GATE,STATE}
    assert names==set(approved),'审查候选文件集不匹配'
    assert not names & set(facts),'候选不能覆盖真实学习事实'
    assert read(B/GATE)['fullAdmission'] is False and read(B/GATE)['formalStarted'] is False
    for rel,h in facts.items():assert sha((B/rel).read_bytes())==h,rel
    baseline=dict(base['allSourceHashes']);baseline.update({x['file']:x['sha256'] for x in base['files']})
    rows=[]
    for rel in sorted(names):
        source=(O/rel).resolve();target=(B/rel).resolve()
        assert source.is_relative_to(O.resolve()) and target.is_relative_to(B.resolve()) and not target.is_symlink()
        raw=source.read_bytes();after=sha(raw);assert after==approved[rel],rel
        before=sha(target.read_bytes()) if target.is_file() else None
        if before==after:continue
        assert before==baseline.get(rel),'正式源相对R8实际基线有未核漂移：'+rel
        rows.append(dict(file=rel,beforeSHA256=before,sha256=after))
    backup=U/'R8安装必要前态.zip'
    with zipfile.ZipFile(backup,'w',zipfile.ZIP_DEFLATED) as z:
        for row in rows:
            if row['beforeSHA256'] is not None:z.write(B/row['file'],row['file'])
    tx=dict(status='installing-not-admitted',files=rows,backupSHA256=sha(backup.read_bytes()),
        nonAuthorReviewSHA256=sha((U/'独立复查/R8最终候选非作者审查.json').read_bytes()),
        mechanicalReportSHA256=sha((U/'R8当前实物验证.json').read_bytes()))
    (U/'R8安装事务清单.json').write_bytes(enc(tx));written=[]
    try:
        for row in rows:
            rel=row['file'];target=B/rel;temp=U/'安装暂存'/rel
            assert (sha(target.read_bytes()) if target.is_file() else None)==row['beforeSHA256'],rel
            raw=(O/rel).read_bytes();assert sha(raw)==row['sha256'];temp.parent.mkdir(parents=True,exist_ok=True)
            temp.write_bytes(raw);assert sha(temp.read_bytes())==row['sha256'];target.parent.mkdir(parents=True,exist_ok=True)
            os.replace(temp,target);written.append(row)
        for row in rows:assert sha((B/row['file']).read_bytes())==row['sha256'],row['file']
        for rel,h in facts.items():assert sha((B/rel).read_bytes())==h,rel
        assert read(B/GATE)['fullAdmission'] is False and read(B/STATE)['formalTeachingStarted'] is False
    except BaseException:
        with zipfile.ZipFile(backup) as z:
            for row in reversed(written):
                target=B/row['file'];assert sha(target.read_bytes())==row['sha256']
                if row['beforeSHA256'] is None:target.unlink()
                else:target.write_bytes(z.read(row['file']))
        raise
    tx.update(status='installed-readback-verified-not-admitted',allPassed=True,protectedFacts=facts,
        formalStarted=False,studentFactsWritten=False,fullAdmission=False)
    (U/'R8安装实际读回.json').write_bytes(enc(tx))
    print(json.dumps(dict(installedFiles=len(rows),allPassed=True,fullAdmission=False,formalStarted=False),ensure_ascii=False))
if __name__=='__main__':install()
