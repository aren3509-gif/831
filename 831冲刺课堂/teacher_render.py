"""把封存正文、公式和有来源的图放入只读页面，在真实 Chromium 逐项读回。"""
import base64
import hashlib
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from xml.etree import ElementTree


def digest(data):
    return hashlib.sha256(data).hexdigest()


MATH = re.compile(r"\\\((.+?)\\\)|\\\[(.+?)\\\]|\$\$(.+?)\$\$|(?<![\\$])\$(?![\s$])([^$\n]+?)(?<!\s)\$(?!\$)", re.S)


def pieces(body):
    end = 0
    for match in MATH.finditer(body):
        yield "text", body[end:match.start()], ""
        yield "math", match[0], next(g for g in match.groups() if g is not None)
        end = match.end()
    yield "text", body[end:], ""


def render_page(body, figures):
    from latex2mathml.converter import convert
    parts, math = [], []
    for role, original, expression in pieces(body):
        if role == "text":
            if re.search(r"\\[\[\]() ]|\$\$", original.replace("\\ ", "")):
                raise ValueError("公式定界符不成对。")
            parts.append('<span data-part="text">' + html.escape(original) + "</span>")
            continue
        display = original.startswith(("\\[", "$$"))
        xml = convert(expression, display="block" if display else "inline")
        subtree = ElementTree.fromstring(xml)
        if (any(node.tag.split("}")[-1] in {"merror", "script", "annotation-xml", "maction", "mglyph"}
                or any(k.lower().endswith(("href","src")) or k.lower().startswith("on") for k in node.attrib)
                for node in subtree.iter())
                or re.search(r"\\[a-zA-Z]+", "".join(subtree.itertext()))):
            raise ValueError("当前数学显示器不能正确呈现该写法。")
        # Keep the canonical source on this rendered math element for a reversible DOM projection.
        parts.append('<span class="eq" data-part="math" data-token="' + html.escape(original, quote=True)
                     + '">' + xml + "</span>")
        math.append({"token":original,"tex":expression,"mode":"display" if display else "inline",
                     "mathml_sha256":digest(xml.encode())})
    images = []
    for item, raw in figures:
        mime = mimetypes.guess_type(item["path"])[0]
        if mime not in {"image/png","image/jpeg","image/gif","image/webp"}:
            raise ValueError("课堂图须提供可核像素的 PNG/JPEG/GIF/WebP。")
        data = base64.b64encode(raw).decode("ascii")
        images.append('<figure><img alt="' + html.escape(item["alt"], quote=True) + '" src="data:' +
                      mime+';base64,'+data+'"><figcaption>'+html.escape(item["alt"])+"</figcaption></figure>")
    document = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>831 课堂讲解</title>
<style>*{box-sizing:border-box}body{margin:0;background:#fff;color:#172623;font:18px/1.72 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:45rem;margin:auto;padding:18px 16px}#body{white-space:pre-wrap;overflow-wrap:anywhere}
.eq{white-space:normal}math{font-family:"Cambria Math",math}figure{margin:16px 0}img{display:block;max-width:100%;height:auto}
figcaption{font-size:.9em}</style></head><body><main><div id="body">""" + "".join(parts) + \
        "</div>"+"".join(images)+"</main></body></html>"
    return document.encode(), math


PROBE = r"""(async()=>{
await document.fonts.ready;
const imgs=[...document.querySelectorAll('main img')];
await Promise.all(imgs.map(x=>x.decode()));
const nodes=[...document.querySelector('#body').children];
const equations=nodes.filter(n=>n.dataset.part==='math');
function visible(n){const r=n.getBoundingClientRect(),s=getComputedStyle(n);return r.width>0&&r.height>0&&s.visibility==='visible'&&s.display!=='none'&&r.left>=-1&&r.right<=innerWidth+1}
const images=await Promise.all(imgs.map(async n=>{const a=await (await fetch(n.src)).arrayBuffer();const h=await crypto.subtle.digest('SHA-256',a);return {sha256:[...new Uint8Array(h)].map(b=>b.toString(16).padStart(2,'0')).join(''),alt:n.alt,visible:visible(n),width:n.naturalWidth,height:n.naturalHeight}}));
return {width:innerWidth,scroll_width:document.documentElement.scrollWidth,body:nodes.map(n=>n.dataset.part==='math'?n.dataset.token:n.textContent).join(''),
text_visible:nodes.every(n=>n.dataset.part!=='text'||!n.textContent.trim()||visible(n)),equations:equations.map(n=>{const m=n.querySelector('math');return {token:n.dataset.token,visible:!!m&&visible(m)&&!m.querySelector('merror'),symbols:m?.textContent||''}}),images};
})()"""


def browser_proof(page, body, formulas, figures):
    import websocket
    candidates = [shutil.which(n) for n in ("chromium","google-chrome","msedge","chrome")]
    candidates.extend([Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) /
                       "Microsoft/Edge/Application/msedge.exe",
                       Path(os.environ.get("ProgramFiles", "C:/Program Files"))/"Google/Chrome/Application/chrome.exe"])
    binary = next((str(p) for p in candidates if p and Path(p).is_file()), None)
    if not binary:
        raise ValueError("缺少真实 Chromium，保留待核课堂稿。")
    with tempfile.TemporaryDirectory(prefix="831-display-", ignore_cleanup_errors=True) as tmp:
        proc = subprocess.Popen([binary, "--headless", "--no-sandbox", "--disable-gpu","--no-first-run",
                                 "--disable-background-networking","--remote-debugging-address=127.0.0.1",
                                 "--remote-debugging-port=0","--remote-allow-origins=*","--no-proxy-server",
                                 "--user-data-dir="+tmp, page.resolve().as_uri()],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        local_http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        sock = None
        try:
            portfile = Path(tmp)/"DevToolsActivePort"
            for _ in range(250):
                if portfile.exists() and portfile.stat().st_size:
                    break
                if proc.poll() is not None:
                    raise ValueError("真实浏览器启动失败。")
                time.sleep(.1)
            port = int(portfile.read_text().splitlines()[0])
            targets = json.loads(local_http.open(f"http://127.0.0.1:{port}/json/list",timeout=5).read())
            target = next(t for t in targets if t.get("type") == "page")
            sock = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=15,
                                               suppress_origin=True, http_no_proxy=["127.0.0.1","localhost"])
            number = 0
            def call(method, params=None):
                nonlocal number
                number += 1
                sock.send(json.dumps({"id":number,"method":method,"params":params or {}}))
                while True:
                    reply = json.loads(sock.recv())
                    if reply.get("id") == number:
                        if "error" in reply:
                            raise ValueError(f"浏览器显示回读失败 {method}")
                        return reply["result"]
            build = call("Browser.getVersion")["product"]
            for _ in range(100):
                status = call("Runtime.evaluate",{"expression":"document.readyState==='complete' && !!document.querySelector('#body')","returnByValue":True})
                if status["result"].get("value") is True:
                    break
                time.sleep(.1)
            views = []
            screenshot = None
            for width in (320,375,390,430,1024):
                call("Emulation.setDeviceMetricsOverride",{"width":width,"height":850,"deviceScaleFactor":1,"mobile":False})
                result = call("Runtime.evaluate",{"expression":PROBE,"awaitPromise":True,"returnByValue":True})
                value = result.get("result",{}).get("value")
                if not value or not (value["width"]==width and value["scroll_width"]<=width and value["body"]==body
                    and value["text_visible"] and [x["token"] for x in value["equations"]]==[x["token"] for x in formulas]
                    and all(x["visible"] and x["symbols"] for x in value["equations"])
                    and [x["sha256"] for x in value["images"]]==[x["sha256"] for x in figures]
                    and [x["alt"] for x in value["images"]]==[x["alt"] for x in figures]
                    and all(x["visible"] and x["width"] and x["height"] for x in value["images"])):
                    raise ValueError(f"{width}px 的正文字节、公式、图或边界读回失败。")
                value["body_sha256"] = digest(value.pop("body").encode())
                views.append(value)
                if width==390:
                    screenshot = base64.b64decode(call("Page.captureScreenshot",{"format":"png","captureBeyondViewport":True})["data"])
            return {"browser":build,"channel":"local-rendered-dom","views":views,
                    "screenshot_sha256":digest(screenshot)}, screenshot
        finally:
            if sock:
                try:
                    sock.send(json.dumps({"id":999999,"method":"Browser.close"}))
                    sock.close(timeout=1)
                except OSError:
                    pass
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.terminate()
