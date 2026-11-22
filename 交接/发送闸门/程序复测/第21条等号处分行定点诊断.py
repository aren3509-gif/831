"""复测三条已知宽式。试排只在各浏览器页内发生，原闸门与原件均只读。"""
import argparse
import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright


SOURCES = (
    (3, '非保护完整基线', '/plans/32/formalCompleteBaseline/teacherChecks/0/answerMarkdown', 16),
    (11, '原问学生规范核答精练R5', '/entries/4/answerMarkdown', 6),
    (12, '既有24范围完整复验', '/keepPacks/1/teacherChecks/2/completeAnswer', 6),
)

READ = """e => {
    const a=e.closest('article'), k=e.querySelector('.katex'), h=e.querySelector('.katex-html');
    const boxes=[...h.querySelectorAll('.base')].map(b=>b.getBoundingClientRect());
    const rows=[];
    for(const box of boxes){
        // 同行基本盒基线一致，高分式可抬高盒顶，按垂直相交聚合。
        const line=rows.find(r=>Math.min(r.bottom,box.bottom)-Math.max(r.top,box.top)>1);
        if(line){line.left=Math.min(line.left,box.left);line.right=Math.max(line.right,box.right);}
        else rows.push({top:box.top,bottom:box.bottom,left:box.left,right:box.right});
    }
    return {article:[a.clientWidth,a.scrollWidth], formula:[h.clientWidth,h.scrollWidth],
        lineWidths:rows.map(r=>+(r.right-r.left).toFixed(2)),
        font:getComputedStyle(k).fontSize,visible:h.innerText,
        mathML:k.querySelector('.katex-mathml math').outerHTML,
        baseInfo:[...h.querySelectorAll('.base')].map(b=>{
            const r=b.getBoundingClientRect();return [b.textContent,r.width,r.height];
        })};
}"""

# KaTeX 自身将顶层关系操作符放在一个基本盒的末端。只在真正的顶层等号后允许断行。
# 页面原有的盒子仍决定所有分式、上下标和字形的尺寸；不生成新的 TeX。
TRIAL = """e => {
    const h=e.querySelector('.katex-html');
    const bases=[...h.children];
    if(bases.some(b=>!b.classList.contains('base')))throw Error('unexpected structure');
    e.querySelector('.katex').style.whiteSpace='normal';
    let group;
    for(const b of bases){
        if(!group){group=document.createElement('span');group.style.whiteSpace='nowrap';
            group.style.display='inline-block';h.append(group);}
        group.append(b);
        const last=[...b.children].filter(x=>x.textContent).at(-1);
        if(last?.classList.contains('mrel') && last.textContent==='='){
            h.append(document.createElement('wbr'));group=null;
        }
    }
}"""


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def cases(root, gate):
    samples = []
    for day, name, pointer, index in SOURCES:
        path = '资料/教学备课/R5完整复验/' + name + '.json'
        raw = (root / path).read_bytes()
        value = json.loads(raw)
        for key in pointer[1:].split('/'):
            value = value[int(key) if isinstance(value, list) else key]
        kind, tex = gate.maths(value)[index]
        assert kind == 'display'
        samples.append(dict(day=day, file=path, fileSHA256=sha(raw), pointer=pointer,
                            fieldSHA256=sha(value.encode()), equationIndex=index, tex=tex, body=value))
    control = r'\text{' + 'M' * 100 + '}'
    samples.append(dict(name='不可分文字盒', equationIndex=0, tex=control, body=r'\[' + control + r'\]'))
    return samples


def brief(row):
    return {k: row[k] for k in ('article', 'formula', 'lineWidths', 'font')}


def main(root):
    root = root.resolve()
    spec = importlib.util.spec_from_file_location('exact_gate', root / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    samples = cases(root, gate)
    articles, equations = gate.layout_articles([s['body'] for s in samples])
    page_html = gate.layout.layout_page(articles, equations, gate.katex_dir())
    original = gate.measure_widths([(s['tex'].strip(), True) for s in samples])
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=gate.chrome_path(), args=['--no-sandbox'])
        version = browser.version
        for width in gate.WIDTHS:
            page = browser.new_page(viewport=dict(width=width, height=880), offline=True)
            page.set_content(page_html)
            layout = page.evaluate('window.layoutReady')
            assert page.evaluate('katex.version') == '0.16.47'
            for i, sample in enumerate(samples):
                eq = page.locator('article').nth(i).locator('[data-eq]').nth(sample['equationIndex'])
                before = eq.evaluate(READ)
                assert before['article'] == layout[i][:2] and not any(layout[i][3:])
                eq.evaluate(TRIAL)
                after = eq.evaluate(READ)
                assert before['baseInfo'] == after['baseInfo']
                assert before['mathML'] == after['mathML'] and before['font'] == after['font']
                source = eq.locator('annotation[encoding="application/x-tex"]').text_content()
                assert source.strip() == sample['tex'].strip()
                assert not original[width][i][2]
                sample.setdefault('widths', {})[width] = dict(originalPerEquation=original[width][i][:2],
                    original=brief(before), atEquals=brief(after), mathMLSHA256=sha(after['mathML'].encode()),
                    sameBaseTextOrderAndBoxSizes=True)
                if width == 320 and after['article'][1] > after['article'][0]:
                    sample['remainingFormulaIndexesAt320'] = page.locator('article').nth(i).evaluate("""a=>{
                        const b=a.getBoundingClientRect();
                        return [...a.querySelectorAll('[data-eq]')].flatMap((node,index)=>{
                            const rects=[...node.querySelectorAll('.katex-html .base')].map(e=>e.getBoundingClientRect());
                            if(!rects.length)return [];
                            const left=Math.min(...rects.map(r=>r.left)),right=Math.max(...rects.map(r=>r.right));
                            return left<b.left-1 || right>b.right+1 ? [{index,left,right}] : [];
                        });
                    }""")
            page.close()
        browser.close()
    for sample in samples:
        del sample['body']
        sample['texSHA256'] = sha(sample['tex'].encode())
    assert all(s['widths'][320]['originalPerEquation'][0] > 288 for s in samples)
    assert samples[-1]['widths'][430]['atEquals']['article'][1] > 398
    return dict(commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root,text=True).strip(),
                chromium=version, katex='0.16.47', bodyFontPx=16, horizontalPaddingPx=16,
                gateSHA256=sha((root / '发送闸门.py').read_bytes()),
                layoutSHA256=sha((root / '发送闸门/完整正文排版.py').read_bytes()),
                scope='同一 Chromium 页单一公式的可见试排；每页只动所选公式，原逐式闸门独立实跑。',
                samples=samples)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    print(json.dumps(main(args.candidate), ensure_ascii=False, indent=2))
