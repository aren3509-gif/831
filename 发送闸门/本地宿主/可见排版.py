"""核对受控端默认可见的 Pandoc 正文、KaTeX 公式和有序媒体。"""
from html.parser import HTMLParser

from 隔离 import encoded,need,sha


class Projection(HTMLParser):
    def __init__(self,equations):
        super().__init__(convert_charrefs=True)
        self.equations=equations
        self.tokens=[]

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if 'data-eq' in attrs:
            tex,display=self.equations[int(attrs['data-eq'])]
            self.tokens.append(['formula',tex,display])
        elif tag=='img':
            self.tokens.append(['image',attrs['src'],attrs['alt']])
        elif tag!='article':
            self.tokens.append(['tag',tag])

    def handle_data(self,data):
        if text:=(" ".join(data.split())):
            self.tokens.append(['text',text])


def article(gate,key,wire):
    by_position={(row['start'],row['end'],gate.attachment_original(row)[0]):i for i,row in enumerate(wire['attachments'])}
    seen=[]
    def media(start,end,path):
        index=by_position.get((start,end,path))
        need(index==len(seen),'排版图位、原件路径或附件顺序与信封不同')
        seen.append(index)
        return f'/media/{key}/{index}'
    articles,equations=gate.layout_articles([wire['text']],media)
    need(len(seen)==len(wire['attachments']),'排版遗漏信封附件')
    return articles,equations


VISIBLE='''article=>{
  const tokens=[]; const hidden=e=>{for(let x=e;x;x=x.parentElement){const s=getComputedStyle(x);
    if(s.visibility==='hidden'||s.display==='none'||Number(s.opacity)===0)return true;}return false;};
  function walk(n){
    if(n.nodeType===Node.TEXT_NODE){const text=n.textContent.replace(/\\s+/gu,' ').trim();if(!text)return;
      const range=document.createRange();range.selectNodeContents(n);
      if(hidden(n.parentElement)||![...range.getClientRects()].some(r=>r.width>0&&r.height>0))throw Error('unpainted text');
      tokens.push(['text',text]);return;}
    if(n.nodeType!==Node.ELEMENT_NODE)return;
    if(n.hasAttribute('data-eq')){const math=n.querySelector('.katex-html');
      const source=n.querySelector('math annotation[encoding="application/x-tex"]');
      if(!math||!source||hidden(math)||![...math.getClientRects()].some(r=>r.width>0&&r.height>0))throw Error('unpainted math');
      tokens.push(['formula',source.textContent,!!n.querySelector('.katex-display')]);return;}
    const name=n.tagName.toLowerCase();
    if(name==='img'){if(hidden(n)||!n.complete||!n.naturalWidth||!n.clientWidth||!n.clientHeight)throw Error('unpainted media');
      tokens.push(['image',n.getAttribute('src'),n.alt]);return;}
    if(n!==article)tokens.push(['tag',name]);
    for(const c of n.childNodes)walk(c);
  }
  walk(article);return tokens;
}'''


def verify(gate,page,origin,key,wire,screenshot):
    articles,equations=article(gate,key,wire)
    expected=Projection(equations)
    expected.feed(articles[0]);expected.close()
    readbacks={}
    for width in gate.WIDTHS:
        page.set_viewport_size(dict(width=width,height=740))
        page.goto(origin+'/lesson/'+key,wait_until='networkidle')
        need(page.evaluate('katex.version')=='0.16.47','收件页未加载已核排版资源')
        boxes=page.evaluate('window.layoutReady')
        need(len(boxes)==1 and boxes[0][0]==width-32 and boxes[0][1]<=boxes[0][0] and not any(boxes[0][2:]),
             '受控收件页在实际视口的排版、公式或图像不合格')
        actual=page.locator('article').evaluate(VISIBLE)
        need(actual==expected.tokens,'实际可见正文、数学原式、Markdown结构或图位与原件投影不同')
        readbacks[str(width)]=dict(box=boxes[0],visibleProjectionSHA256=sha(encoded(actual)))
        if width==390:
            page.screenshot(path=screenshot,full_page=True)
    return dict(wireSHA256=sha(encoded(wire)),layoutSourceSHA256=sha(encoded(expected.tokens)),
                confirmedFormulas=len(equations),confirmedImages=len(wire['attachments']),widths=readbacks)
