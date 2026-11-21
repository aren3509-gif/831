"""真实渲染量宽：Chrome + 固定 KaTeX；四种手机宽度。"""
import json, os, tempfile
from pathlib import Path
WIDTHS = (320, 375, 390, 430)
PAD = 16
JS = '''(xs)=>{const c=document.getElementById('c');c.innerHTML='';return xs.map(([x,disp])=>{const d=document.createElement('div');d.style.width='100%';c.appendChild(d);try{katex.render(x,d,{displayMode:disp,throwOnError:true,strict:'ignore'});}catch(e){return [-1,0,String(e).slice(0,120)]}return [Math.ceil(d.scrollWidth), Math.floor(d.clientWidth), '']})}'''
def measure(items, katex_dir, chrome='/usr/bin/google-chrome'):
    from playwright.sync_api import sync_playwright
    kd = Path(katex_dir).resolve()
    html = ('<!DOCTYPE html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
            f'<link rel=stylesheet href="file://{kd}/katex.min.css"><script src="file://{kd}/katex.min.js"></script>'
            f'<style>body{{margin:0;padding:0 {PAD}px;font-size:16px;font-family:sans-serif}}</style></head><body><div id=c></div></body></html>')
    tmp = Path(tempfile.mkdtemp()) / 'p.html'; tmp.write_text(html, encoding='utf-8')
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome, args=['--no-sandbox'])
        for w in WIDTHS:
            pg = b.new_page(viewport={'width': w, 'height': 800}); pg.goto('file://' + str(tmp))
            res = []
            for i in range(0, len(items), 300):
                res += pg.evaluate(JS, [list(x) for x in items[i:i+300]])
            out[w] = res; pg.close()
        b.close()
    return out
if __name__ == '__main__':
    d = json.load(open('/tmp/wcal/cal.json'))
    r = measure([tuple(x) for x in d['items']], '/tmp/proto/katex')
    for w in WIDTHS:
        print(w, sum(1 for x in r[w] if x[0] > x[1]), sum(1 for x in r[w] if x[0] == -1))
