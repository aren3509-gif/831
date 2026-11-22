"""逐一从日计划与草稿原字节重建每份接手来源，实际调用收件与保存共用的阶段核回。"""
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile


def run(root):
    assert root.is_relative_to('/tmp')
    spec=importlib.util.spec_from_file_location('all_handoff',root/'发送闸门.py')
    g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
    reg=g.registry()
    stages={s['stageId']:s for a in reg['activities'] for s in a['stages']}
    by_kind=Counter(); rows=[]; conditional=0;standalone=[]
    mats={m['materialId']:m for m in reg['materials']}
    with tempfile.TemporaryDirectory(dir=root,prefix='全部接手备课回读-') as temp:
        p=Path(temp)/'原讲解.md'
        for day in sorted({a['day'] for a in reg['activities']}):
            for item in g.prepared_plan(day).values():
                if item['kind']=='接手题':standalone.append((day,item['material_id']))
                if not item.get('接手题绑定'):continue
                raw='---\n类型：讲解\n阶段：'+item['stage']+'\n来源：'+item['source']+'\n---\n'+item['body']
                p.write_text(raw)
                row=dict(day=day,M=1,类型='讲解',阶段=item['stage'],来源=item['source'],
                         草稿=g.rel(p),草稿SHA256=g.sha_text(raw),正文SHA256=item['body_sha256'],接手题绑定=item['接手题绑定'])
                q,=item['接手题绑定']
                assert g.question_release_stages(row,reg)==(q['阶段'],)
                assert g.released_stages([dict(releases=[row])],reg)=={q['阶段'],item['stage']}
                bad=dict(row,接手题绑定=[dict(q,题面SHA256='0'*64)])
                try:g.question_release_stages(bad,reg)
                except g.GateError:pass
                else:raise AssertionError('错摘要进入接手队列')
                by_kind[stages[q['阶段']]['kind']]+=1
                conditional+=bool(mats[q['材料']].get('conditionalRecoveryOnly'))
                rows.append(dict(day=day,file=item['filename'],lecture=item['stage'],question=q,bodySHA256=item['body_sha256']))
    assert not standalone,standalone
    assert len(rows)==285 and conditional==19
    assert len({row['question']['材料'] for row in rows})==len(rows)
    assert any(row['question']['材料']=='R5-W-A02-L02-TEACH-02#GUIDED-WRITE::guided-task' for row in rows)
    return dict(程序SHA256=g.sha_file(root/'发送闸门.py'),逐份原稿正例数=len(rows),错摘要拒例数=len(rows),
                写阶段种类=dict(by_kind),普通接手数=len(rows)-conditional,有条件登记数=conditional,仍单发=standalone,每份收件与保存身份均相同=True,
                原件清单SHA256=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
                原件清单=rows)


if __name__=='__main__':
    print(json.dumps(run(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
