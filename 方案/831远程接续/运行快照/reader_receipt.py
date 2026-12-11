"""单次本机阅读窗口。冻结正文在本机浏览器呈现，客户端主动回传 DOM 读数。"""
import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from xml.etree import ElementTree

from teacher_render import PROBE


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write_once(path, data):
    temp=path.with_name(path.name+"."+secrets.token_hex(8))
    try:
        with temp.open("xb") as out:
            out.write(json.dumps(data,ensure_ascii=False).encode())
            out.flush()
            os.fsync(out.fileno())
        os.link(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def math_tree(node):
    def tag(name):
        return name.rsplit("}",1)[-1]
    return [tag(node.tag),sorted([[tag(k),v] for k,v in node.attrib.items()]),node.text or "",
            [[math_tree(child),child.tail or ""] for child in node]]


def launch(folder, page, sha, body, figures, *, mode, delivery=None, audit=False):
    import re
    if mode not in {"LIVE","TEST"}:
        raise ValueError("缺少课堂身份")
    if mode=="LIVE":
        if audit:
            from admission import gates
            from classroom import stores
            store=stores()
            s=store.ledger().state()
            if (Path(folder).parent.resolve()!=(store.home/"交付复验").resolve() or s["phase"]!="locked"
                    or s["revision"]!=0 or not all(g["passed"] for g in gates()[:2])):
                raise ValueError("交付复验仅用于已通过前两关且仍锁定的账本")
        else:
            from admission import require_live
            require_live()
        if not delivery:
            raise ValueError("正式阅读页须绑定本次 Work 通知")
    elif audit:
        raise ValueError("真实交付复验必须使用真实阅读模式")
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    raw=Path(page).read_bytes()
    if digest(raw)!=sha or raw.count(b"</body>")!=1:
        raise ValueError("阅读页与封签字节不符")
    (folder/"frozen.html").write_bytes(raw)
    shapes=[math_tree(ElementTree.fromstring(xml)) for xml in re.findall(r"<math\b.*?</math>",raw.decode(),re.S)]
    write_once(folder/"expected.json",{"mode":mode,"delivery":delivery,"audit":audit,"body_sha256":digest(body.encode()),"page_sha256":sha,
               "figures":[{"sha256":f["sha256"],"alt":f["alt"]} for f in figures],"math_tree":shapes})
    proc=subprocess.Popen([sys.executable,"-B",str(Path(__file__).resolve()),str(folder)],
          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    for _ in range(100):
        if (folder/"route.json").is_file():
            return read(folder/"route.json")["url"]
        if proc.poll() is not None:
            break
        time.sleep(.05)
    proc.terminate()
    raise RuntimeError("本机阅读页未启动")


def verify(expected, sample):
    images=sample["images"]
    return (sample["page_sha256"]==expected["page_sha256"] and sample["visible_tab"] is True
        and sample["text_visible"] is True and 0<sample["width"] and sample["scroll_width"]<=sample["width"]+1
        and digest(sample["body"].encode())==expected["body_sha256"] and sample["trees"]==expected["math_tree"]
        and len(sample["equations"])==len(sample["trees"])
        and all(x["visible"] and x["symbols"] for x in sample["equations"])
        and all(i["visible"] and i["width"]>0 and i["height"]>0 for i in images)
        and [{"sha256":i["sha256"],"alt":i["alt"]} for i in images]==expected["figures"])


def serve(folder):
    expected=read(folder/"expected.json")
    raw=(folder/"frozen.html").read_bytes()
    if digest(raw)!=expected["page_sha256"]:
        raise ValueError("冻结页面已改变")
    token=secrets.token_urlsafe(32)
    route="/"+token
    def delivered():
        context=expected.get("delivery")
        if not context:
            return expected["mode"]=="TEST"
        from work_readback import notice,readback
        url="http://"+authority+route
        message=notice(url,audit=expected.get("audit",False))
        try:
            proof=readback(message,digest(message.encode()),context["after"],context["thread"],context["cwd"],exclusive_url=url)
        except (OSError,ValueError,KeyError):
            return False
        witness=folder/"通知回读.json"
        if witness.exists():
            return read(witness)==proof
        write_once(witness,proof)
        return True
    script="""(async()=>{
      if(document.visibilityState!=='visible') await new Promise(ok=>document.addEventListener('visibilitychange',ok,{once:true}));
      function tree(n){let text='',children=[],last=null;
        for(const c of n.childNodes){if(c.nodeType===1){last=[tree(c),''];children.push(last)}
          else if(c.nodeType===3){if(last)last[1]+=c.data;else text+=c.data}}
        const a=[...n.attributes].filter(x=>x.name!=='xmlns').map(x=>[x.localName,x.value]).sort();
        return [n.localName,a,text,children]}
      const s=await """+PROBE+""";
      s.trees=[...document.querySelectorAll('main math')].map(tree);
      s.visible_tab=document.visibilityState==='visible';
      const b=await(await fetch(location.pathname+'/original')).arrayBuffer();
      s.page_sha256=[...new Uint8Array(await crypto.subtle.digest('SHA-256',b))].map(x=>x.toString(16).padStart(2,'0')).join('');
      await fetch(location.pathname+'/read',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(s)});
    })()"""
    if expected.get("audit"):
        raw_for_display=raw.replace(b"<body>","<body><aside>教师交付验收 · 正式课堂仍锁定</aside>".encode(),1)
    else:
        raw_for_display=raw
    served=raw_for_display.replace(b"</body>",b'<script src="'+route.encode()+b'/probe.js"></script></body>')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def reply(self,code,data=b"",mime="text/plain"):
            self.send_response(code)
            self.send_header("Content-Type",mime)
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src data:; connect-src 'self' data:; frame-ancestors 'none'")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            if self.headers.get("Host")!=authority:
                return self.reply(403)
            assets={route:(served,"text/html; charset=utf-8"),route+"/original":(raw,"application/octet-stream"),
                    route+"/probe.js":(script.encode(),"application/javascript")}
            if self.path not in assets:
                return self.reply(404)
            if not delivered():
                return self.reply(409,"此段尚未取得一致的课堂通知。教师核对后再打开。".encode(),"text/plain; charset=utf-8")
            self.reply(200,*assets[self.path])
        def do_POST(self):
            if self.path!=route+"/read" or self.headers.get("Origin")!="http://"+authority or self.headers.get("Host")!=authority:
                return self.reply(403)
            if not delivered():
                return self.reply(409)
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=2_000_000:
                    return self.reply(413)
                sample=json.loads(self.rfile.read(size))
                if not verify(expected,sample):
                    return self.reply(422)
                receipt={"mode":expected["mode"],"page_sha256":expected["page_sha256"],"body_sha256":expected["body_sha256"],
                         "mathCount":len(sample["trees"]),"imageCount":len(sample["images"]),"width":sample["width"],
                    "observed":datetime.now(timezone.utc).isoformat(),"humanAttentionProven":False,
                         "ticket":folder.name,"route_sha256":digest(("http://"+authority+route).encode()),
                         "audit":expected.get("audit",False)}
                if not (folder/"receipt.json").exists():
                    write_once(folder/"receipt.json",receipt)
                self.reply(200)
            except (KeyError,ValueError,TypeError):
                self.reply(400)
    with HTTPServer(("127.0.0.1",0),Handler) as srv:
        srv.timeout=1
        authority=f"127.0.0.1:{srv.server_port}"
        write_once(folder/"route.json",{"url":"http://"+authority+route})
        end=time.monotonic()+3600
        while time.monotonic()<end and not (folder/"closed").exists():
            srv.handle_request()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    serve(p.parse_args().folder)
