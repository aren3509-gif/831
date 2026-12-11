"""从已绑定的指定书目读取精确页和短引文。原书与页图仅在本机使用。"""
import argparse
import hashlib
import json
from pathlib import Path

from storage import machine_home


def excerpt(ref, *, image_path=None):
    import pymupdf
    if set(ref)!={"book","page","quote"}:
        raise ValueError("教材引用须有书号、PDF实页和所核短句")
    book,number,quote=ref["book"],ref["page"],ref["quote"]
    manifest=json.loads(Path(__file__).with_name("指定书目.json").read_text(encoding="utf8"))
    if book not in manifest or type(number)!=int or not isinstance(quote,str) or not 4<=len(quote)<=220:
        raise ValueError("书号、页码或定位引文无效")
    spec=manifest[book]
    binding=json.loads((machine_home()/"本机教材连接.json").read_text(encoding="utf8"))
    path=Path(binding[book])
    with path.open("rb") as src:
        if hashlib.file_digest(src,"sha256").hexdigest()!=spec["sha256"]:
            raise ValueError("指定教材文件已改变")
    with pymupdf.open(path) as doc:
        if len(doc)!=spec["pages"] or not 1<=number<=len(doc):
            raise ValueError("指定版本或原页不符")
        page=doc[number-1]
        if quote not in page.get_text():
            raise ValueError("原页文字层未找到该短句；教师需核验扫描图")
        pixels=page.get_pixmap(matrix=pymupdf.Matrix(1.5,1.5),alpha=False).tobytes("png")
    if image_path is not None:
        with Path(image_path).open("xb") as out:
            out.write(pixels)
    return {**ref,"path":"指定书目/"+book,"sha256":spec["sha256"],"excerpt":quote,
            "excerpt_sha256":hashlib.sha256(quote.encode()).hexdigest(),
            "page_image_sha256":hashlib.sha256(pixels).hexdigest(),"edition":spec["title"],
            "readingBoundary":"定位短句来自文字层；核公式、图形与边界时以扫描原页为准"}


def page_image(ref):
    import tempfile
    with tempfile.TemporaryDirectory(prefix="831-private-page-") as tmp:
        page=Path(tmp)/"原页.png"
        checked=excerpt(ref,image_path=page)
        raw=page.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=checked["page_image_sha256"]:
            raise ValueError("派审教材原图和复核页不同")
        return (f'{ref["book"]}-p{ref["page"]}.png',raw)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("book")
    p.add_argument("page",type=int)
    p.add_argument("quote")
    p.add_argument("--private-page",type=Path)
    args=p.parse_args()
    print(json.dumps(excerpt({"book":args.book,"page":args.page,"quote":args.quote},image_path=args.private_page),ensure_ascii=False))
