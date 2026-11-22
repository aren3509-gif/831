"""从第14轮实装原件选首日字段，读当前实装副本原文，使用交接候选整稿 Chromium 入口。"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import zipfile

DAY=Path('方案/系统维护/20261118-第14轮/阶段0-第1天重启')
OPEN='资料/教学备课/R5每日开场/第01天.md'
BASE='944a50075cacb8e8ffe7579d79c5c4744791c049'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_hash(data):
    return sha(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())


def diagnose(gate, bodies, heads):
    from playwright.sync_api import Page
    from unittest.mock import patch
    original=Page.evaluate
    sample={}
    css='article .katex .msupsub > .vlist-t2 { margin-right: 0; }'
    inspect='''ids => [...document.querySelectorAll('article')].map((a,i)=>{
      const bounds=a.getBoundingClientRect(); const equations=[...a.querySelectorAll('[data-eq]')];
      const equation=ids ? equations.find(e=>+e.dataset.eq===ids[i]) : equations.find(e=>
        [...e.querySelectorAll('.vlist-s')].some(el=>el.getBoundingClientRect().right>bounds.right+1));
      if(!equation) return null;
      const box=equation.querySelector('.msupsub > .vlist-t2'); const cell=box.querySelector('.vlist-s');
      const r=cell.getBoundingClientRect(); const walker=document.createTreeWalker(a,NodeFilter.SHOW_TEXT);
      let outside=0;while(walker.nextNode()) {const n=walker.currentNode;if(n.parentElement.closest('.katex-mathml'))continue;
        const range=document.createRange();range.selectNodeContents(n);if([...range.getClientRects()].some(x=>x.right>bounds.right+1))outside++;}
      a.scrollLeft=40;window.scrollTo(40,0);const view={viewport:document.documentElement.clientWidth,
       documentScrollWidth:document.scrollingElement.scrollWidth,actualWindowScrollX:window.scrollX,actualArticleScrollX:a.scrollLeft,
       overflowX:getComputedStyle(a).overflowX};window.scrollTo(0,0);a.scrollLeft=0;
      return {view,eqId:+equation.dataset.eq,equationBoxWidth:equation.getBoundingClientRect().width,
       originalTrack:[equation.getBoundingClientRect().left-bounds.left,r.left-bounds.left,r.right-bounds.left],
       cellWidth:r.width,visibleTextOutside:outside,articleFontPx:getComputedStyle(a).fontSize,
       mathFontPx:getComputedStyle(equation.querySelector('.katex')).fontSize,margin:getComputedStyle(box).marginRight,
       dom:'.katex-html .base .mord .msupsub > .vlist-t2 > .vlist-r > .vlist-s'};
    })'''
    def observe(page,expr,*args,**kwargs):
        result=original(page,expr,*args,**kwargs)
        if isinstance(expr,str) and 'article.clientWidth' in expr:
            width=page.viewport_size['width']; before=original(page,inspect,None) if width==320 else None
            page.add_style_tag(content=css)
            after=original(page,expr,*args,**kwargs)
            details=original(page,inspect,[r['eqId'] for r in before]) if before else None
            sample[str(width)]=dict(original=result,layoutTrial=after)
            if before:sample[str(width)].update(originalDOM=before,trialDOM=details)
        return result
    gate._FULL_WIDTH.clear()
    with patch.object(Page,'evaluate',observe):
        gate.measure_bodies(bodies)
    control='$$\\text{'+'M'*100+'}$$'
    control_rows={}
    def keep_control(page,expr,*args,**kwargs):
        before=original(page,expr,*args,**kwargs)
        if isinstance(expr,str) and 'article.clientWidth' in expr:
            page.add_style_tag(content=css)
            after=original(page,expr,*args,**kwargs)
            assert before[0][1]>before[0][0] and after[0][1]>after[0][0]
            control_rows[str(page.viewport_size['width'])]=dict(original=before[0],layoutTrial=after[0])
        return before
    with patch.object(Page,'evaluate',keep_control):
        gate.measure_bodies([control])
    return dict(wideControl=control_rows,scope='仅两处失败原始字段，原方法先测，再在同页试验 CSS。没有修改正式程序或收件端。',
                fieldOrder=[h for _,h in sorted(zip(bodies,heads))],styleTrial=css,measurements=sample)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('handoff',type=Path); parser.add_argument('installed',type=Path); parser.add_argument('renderer',type=Path)
    parser.add_argument('--只定位两项',action='store_true')
    args=parser.parse_args(); installed=args.installed.resolve(); renderer=args.renderer.resolve()
    def old(name):
        return subprocess.check_output(['git','-C',str(args.handoff),'show',BASE+':'+str(name)])
    gate_path=renderer/'发送闸门.py';spec=importlib.util.spec_from_file_location('day1_width_gate',gate_path)
    gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(old(DAY/'正式装入核验.zip'))) as z:
        raw=z.read('students/published-fields.json'); rows=json.loads(raw)
    proof=json.loads((Path(__file__).parent/'规则前批差分依赖实测.json').read_bytes())['原抽取器实际发布']
    assert proof['exactBytesEqual'] and proof['sha256']==sha(raw) and len(rows)==proof['fields']
    fields=[r for r in rows if any(m['day']==1 for m in r['materials'])]
    heads=[]; source_files={}; bodies=[]; images={}
    for row in fields:
        name=row['file'];pointer=row['pointer']
        if name not in source_files:
            data=(installed/name).read_bytes();assert old(name)==data and sha(data)==row['sourceSHA256']
            source_files[name]=json.loads(data)
        value=source_files[name]
        for key in pointer[1:].split('/'):
            key=key.replace('~1','/').replace('~0','~'); value=value[int(key)] if isinstance(value,list) else value[key]
        assert isinstance(value,str) and value==row['text']
        heads.append([name,pointer,sha(value.encode())]);bodies.append(value)
    opening=(installed/OPEN).read_bytes();assert opening==old(OPEN)
    heads.append([OPEN,'',sha(opening)]);bodies.append(opening.decode())
    for head,body in zip(heads,bodies,strict=True):
        for _,ref,_ in gate.images(body):
            raw_img=(installed/ref).read_bytes(); assert old(ref)==raw_img==(renderer/ref).read_bytes()
            images[ref]=dict(sha256=sha(raw_img),source=head[:2])
    if args.只定位两项:
        if hasattr(gate,'layout'):
            parser.error('原值与试排的 DOM 对照使用未经共同排版补丁修改的 3207c5a5 实物。')
        indexes=[i for i,h in enumerate(heads) if h[0].endswith('既有主课与补桥逐段投影.json') and h[1] in ('/goals/6/teacherText','/goals/6/guidedPrompt/context/0')]
        assert len(indexes)==2
        print(json.dumps(diagnose(gate,[bodies[i] for i in indexes],[heads[i] for i in indexes]),ensure_ascii=False,indent=2));return
    gate.measure_bodies(bodies)
    widths={}
    for w in gate.WIDTHS:
        detail=[];over=[];outside=errors=broken=0
        for head,body in zip(heads,bodies,strict=True):
            row=gate._FULL_WIDTH[body][str(w)]
            cw,sw,out,err,img=row; assert cw==w-32
            detail.append([*head,row]);outside+=out; errors+=err; broken+=img
            if sw>cw or any(row[2:]):over.append(dict(file=head[0],pointer=head[1],contentSHA256=head[2],viewportBox=row))
        widths[str(w)]=dict(fields=len(detail),boxesSHA256=json_hash(detail),fieldsWithFindings=len(over),
            outOfBoundsElements=outside, formulaErrors=errors, imagesFailed=broken,imagesReferenced=len(images),findings=over)
    scoped=[(head[:2],name) for head,body in zip(heads,bodies,strict=True) for name,symbol in [('乱码替代符','\ufffd'),('代码围栏','```')] if symbol in body]
    print(json.dumps(dict(scope='第1天实装字段与开场，独立整稿显示程序。按字段分别渲染，重复正文复用同一布局结果。',
        base=BASE, historicalPublicationSHA256=sha(raw), currentScopeSHA256=json_hash(heads), fields=len(fields),
        sourceJSONFiles=len(source_files),openingSHA256=sha(opening),distinctBodies=len(set(bodies)),
        renderInputSourceSHA256=sha(gate_path.read_bytes()), rendererCommit=subprocess.check_output(['git','-C',str(renderer),'rev-parse','HEAD'],text=True).strip(),
        sharedLayoutSHA256=sha((renderer/'发送闸门/完整正文排版.py').read_bytes()) if hasattr(gate,'layout') else None,
        katexPackFileSHA256=sha((renderer/'发送闸门/katex.json').read_bytes()),chromium=subprocess.check_output([gate.chrome_path(),'--version'],text=True).strip(),
        pandoc=subprocess.check_output(['pandoc','--version'],text=True).splitlines()[0],images=images,widths=widths,rawMarkers=scoped,
        studentTextChangedFromInstalledBase=False,visualFindingsAlsoOnOriginalBytes=any(x['findings'] for x in widths.values()),
        limits='本轮 Chromium/Pandoc/KaTeX 的四宽。旧报告未登记同版浏览器及渲染器，本次发现只能归于原有文字在本次环境中的表现。英文原词与图义、句序须按内容审查。'),ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
