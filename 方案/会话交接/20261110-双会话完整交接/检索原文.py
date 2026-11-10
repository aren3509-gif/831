"""按ref、关键字或轮次检索可见原文，不读工具正文或改课堂。"""
from pathlib import Path
import argparse, json
H=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser();p.add_argument('query');p.add_argument('--chat',choices=['原会话','本会话']);p.add_argument('--limit',type=int,default=10)
    a=p.parse_args();found=[]
    for label in ([a.chat] if a.chat else ['原会话','本会话']):
        for filename in ['用户消息.json','助手可见回复.json']:
            for row in json.loads((H/'原始会话'/label/filename).read_text(encoding='utf-8-sig')):
                if a.query in row['ref'] or a.query in (row['originalText'] or ''):
                    found.append(row)
    print(json.dumps(dict(total=len(found),shown=found[:max(1,a.limit)],truncated=len(found)>max(1,a.limit)),ensure_ascii=False,indent=2))

if __name__=='__main__':main()
