"""831 受控课堂浏览器的完整正文排版与尺寸读回。"""
import base64
import json
import re


def layout_page(articles,equations,assets):
    def inline_font(match):
        font=assets/match[1]
        return 'url(data:font/woff2;base64,'+base64.b64encode(font.read_bytes()).decode()+')' if font.is_file() else 'url(data:,)'
    css=re.sub(r'url\((fonts/[^)]+)\)',inline_font,(assets/'katex.min.css').read_text())
    # 给上下标的辅助表格保留实际的 2px，行尾公式按自然宽度换行。
    css+='body{margin:0;padding:0 16px;font:16px sans-serif}article{display:flow-root}img{max-width:100%;height:auto}article .katex .msupsub>.vlist-t2{margin-right:0}'
    data=json.dumps(equations,ensure_ascii=True).replace('<','\\u003c')
    return ('<!DOCTYPE html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
            +'<style>'+css+'</style>'+''.join(articles)+'<script>'+(assets/'katex.min.js').read_text()+'</script>'
            +'<script>window.layoutReady=('+LAYOUT_JS+')('+data+');</script>')

LAYOUT_JS='''async list=>{
    const errors = new Set();
    for(const el of document.querySelectorAll('[data-eq]')){
        const n=Number(el.dataset.eq), [expression,displayMode]=list[n];
        try{katex.render(expression,el,{displayMode,strict:'ignore',throwOnError:true});}
        catch(_){errors.add(n);}
    }
    await Promise.all([...document.images].map(i=>i.decode().catch(()=>{})));
    document.body.getBoundingClientRect(); await document.fonts.ready;
    return [...document.querySelectorAll('article')].map(article=>{
        const bounds=article.getBoundingClientRect();
        const outside=[...article.querySelectorAll('p,li,h1,h2,h3,h4,table,img,.katex-html')].filter(el=>{
            const r=el.getBoundingClientRect();
            return r.left<bounds.left-1 || r.right>bounds.right+1;
        });
        return [article.clientWidth,article.scrollWidth,outside.length,
            [...article.querySelectorAll('[data-eq]')].filter(el=>errors.has(+el.dataset.eq)).length,
            [...article.images || article.querySelectorAll('img')].filter(i=>!i.naturalWidth || !i.clientWidth).length];
    });
}'''


