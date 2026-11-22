"""把既有真实原件作为仓外当日回归用例，走自检、公开审查包及日报漏网原件读回。"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
GATE='发送闸门.py'
RUNTIME='方案/课堂执行/正式课堂运行证据R5.json'
PATCH=HERE/'第24条当日样例来源.patch'
SAMPLES='发送闸门/追加/回归样例.json'
QUESTIONS='发送闸门/追加/审查项细化.json'


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p): return json.loads(p.read_bytes())
def write(p,v): p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
def cli(root,*args): return subprocess.run([sys.executable,'-B',GATE,*args],cwd=root,capture_output=True,text=True,timeout=240)
def gate_module(root):
    spec=importlib.util.spec_from_file_location('day24_source_gate',root/GATE)
    gate=importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)
    return gate


def run(source,integrated=False):
    source=source.resolve()
    with tempfile.TemporaryDirectory(prefix='831-day24-sources-') as t:
        root=Path(t)/'checkout'
        subprocess.run(['git','clone','--no-local','--quiet',str(source),str(root)],check=True)
        before=digest(root/RUNTIME)
        rules=read(root/QUESTIONS)
        rules['items'].append(dict(id='Q-TEST-COUNT',types=['小结'],q='财富存量变化中，原文是否把同一笔收支重复计量？',
                                   na=False,anchor='全文',依据='仓外当日问题复核'))
        write(root/QUESTIONS,rules)
        samples=read(root/SAMPLES)
        original=next(x for x in samples['items'] if x['id']=='实审-财富收支重复计量')
        today=dict(original,id='仓外当天-财富收支',日=1,审查落点='Q-TEST-COUNT')
        samples['items'].append(today); write(root/SAMPLES,samples)
        comparison={}
        if not integrated:
            old=cli(root,'自检')
            assert old.returncode and "'dict' object has no attribute 'strip'" in old.stderr,old.stderr
            comparison.update(原入口退出=old.returncode,原异常=old.stderr.strip().splitlines()[-1])
            subprocess.run(['git','apply',str(PATCH)],cwd=root,check=True)
        fixed=cli(root,'自检')
        assert fixed.returncode==0 and '146 条全部达到预期' in fixed.stdout,(fixed.stdout,fixed.stderr)
        draft=root/'仓外复测草稿.md'
        # 原件是已登记的漏网片段，审查包另需完整小结和同条段尾。
        draft.write_text(today['草稿'].rstrip()+'\n\n下一段用两期收支表逐笔核对财富变化。\n')
        packet_path=Path(t)/'packet.json'
        packet=cli(root,'审查包',str(draft),'--输出',str(packet_path))
        assert packet.returncode==0,(packet.stdout,packet.stderr)
        assert sum(q['id']=='Q-TEST-COUNT' for q in read(packet_path)['逐项'])==1
        gate=gate_module(root)
        counts={'提交片段':0,'登记图片':0,'文字':0}
        for item in samples['items'][:-1]:
            src=item['来源'];head,body=gate.parse_draft(item['草稿'])
            assert gate.sample_source_matches(src,body,head.get('学生原答文字','')),item['id']
            counts['文字' if isinstance(src,str) else '登记图片' if '图片SHA256' in src else '提交片段']+=1
        src=today['来源'];body=gate.parse_draft(today['草稿'])[1]
        failures=[('错字段摘要',dict(src,字段SHA256='0'*64),body),('错片段摘要',dict(src,片段SHA256='0'*64),body),
            ('原片段不在草稿',src,'仓外另一段'),('不存在提交',dict(src,提交='0'*40),body),
            ('非法起止',dict(src,止=-1),body)]
        orphan=subprocess.check_output(['git','-c','user.name=fixture','-c','user.email=fixture@example.invalid',
                  'commit-tree',src['提交']+'^{tree}','-m','仓外独立同文树'],cwd=root,text=True).strip()
        failures.append(('同文孤立提交',dict(src,提交=orphan),body))
        img=next(i for i in samples['items'] if isinstance(i['来源'],dict) and '图片SHA256' in i['来源'])
        failures.append(('错图片摘要',dict(img['来源'],图片SHA256='0'*64),gate.parse_draft(img['草稿'])[1]))
        assert all(not gate.sample_source_matches(s,b) for _,s,b in failures)
        assert any(today['id'] in s and src['片段SHA256'] in s for s in gate.daily_miss_lines(1))
        samples['items'][-1]=dict(today,来源=failures[1][1]);write(root/SAMPLES,samples)
        bad=cli(root,'自检')
        assert bad.returncode==1 and today['id'] in bad.stdout and not bad.stderr,(bad.stdout,bad.stderr)
        assert digest(root/RUNTIME)==before==digest(source/RUNTIME)
        return dict(基准=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
                   程序前像=digest(source/GATE),程序后像=digest(root/GATE),补丁SHA256=digest(PATCH),
                   来源样例计数=counts,当日真实来源=src,已集成候选原字节执行=integrated,**comparison,
                   修后自检=fixed.stdout.strip(),公开审查包具体问题=read(packet_path)['逐项'][
                       next(i for i,x in enumerate(read(packet_path)['逐项']) if x['id']=='Q-TEST-COUNT')]['id'],
                   日报漏网原件保留片段摘要=True,错摘要原入口退出=bad.returncode,拒例=[r[0] for r in failures],
                   运行账SHA256=before,正式课堂开启=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('--已集成',action='store_true')
    args=parser.parse_args()
    print(json.dumps(run(args.source,args.已集成),ensure_ascii=False,indent=2))
