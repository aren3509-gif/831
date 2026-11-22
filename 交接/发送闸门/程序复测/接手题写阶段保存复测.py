"""仅在指定仓外程序副本，核同一条讲解记录对两个阶段完整性检查的贡献。"""
from pathlib import Path
import importlib.util
import json
import sys
import tempfile


def main(root):
    assert root.is_relative_to('/tmp')
    spec=importlib.util.spec_from_file_location('save_handoff',root/'发送闸门.py')
    gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
    reg=gate.registry(); runtime=gate.runtime()
    plan=gate.prepared_plan(1)
    stage='R5-FIRST:B2#ROUND#EXPLAIN'
    row=next(x for x in plan.values() if x['stage']==stage and x.get('接手题绑定'))
    question=row['接手题绑定'][0]
    template='---\n类型：{}\n阶段：{}\n来源：{}\n---\n{}'
    with tempfile.TemporaryDirectory(dir=root,prefix='保存复测-') as workspace:
        def record(kind, sid, source, body, name):
            raw=template.format(kind,sid,source,body)
            p=Path(workspace)/name;p.write_text(raw)
            return dict(day=1,M=1,类型=kind,阶段=sid,来源=source,草稿=gate.rel(p),
                        草稿SHA256=gate.sha_text(raw),正文SHA256=gate.sha_text(body))
        lecture=record('讲解',stage,row['source'],row['body'],'合并.md')
        lecture['接手题绑定']=row['接手题绑定']
        session=dict(day=1,releases=[lecture])
        assert gate.released_stages([session],reg)=={stage,question['阶段']}
        assert gate.stage_completion_problems(reg,runtime,session,question['阶段'])==[]
        missing=gate.stage_completion_problems(reg,runtime,session,stage)
        assert missing and '应发原文' in missing[0]
        old_src=row['source'].split(gate.HANDOFF_JOIN)[1]
        prompt=gate.project_source(old_src,reg,1)[0]
        old=record('接手题',question['阶段'],old_src,prompt,'原单发.md')
        assert gate.stage_completion_problems(reg,runtime,dict(day=1,releases=[old]),question['阶段'])==[]
        damaged=dict(lecture,接手题绑定=[dict(question,题面SHA256='0'*64)])
        try:
            gate.stage_completion_problems(reg,runtime,dict(day=1,releases=[damaged]),question['阶段'])
        except gate.GateError as err:
            rejected=str(err)
        else:
            raise AssertionError('错题面被算作本阶段原件')
        return dict(程序SHA256=gate.sha_file(root/'发送闸门.py'),绑定=question,合并一条实物草稿核两个阶段=True,
                    写阶段完整=True,只交一段不误记整讲解=missing,旧独发原件按旧位置核回=True,错原件拒绝=rejected,
                    范围='仓外原登记和原件；记录为保存接口测试输入，未登记真实课堂投递。')


if __name__=='__main__':
    print(json.dumps(main(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
