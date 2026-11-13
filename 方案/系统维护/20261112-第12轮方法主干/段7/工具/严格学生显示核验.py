"""Run the reviewed actual-publication extractor and reject all undisposed hits.

Scope is the first week. Outputs are external; no teaching or source writes.
The small allowlist contains exact human-reviewed word/curve-list matches,
never a pattern exemption for mathematical division, unknown data or errors.
"""
import argparse,hashlib,json,subprocess,sys,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
NAMED_BACKEND=('原配方法留','原配方保历史','安全自编，不是保护','清单不代替原题问句','下一条只发原净题','原平方差只作验算','原加权平方','进入原题唯一完整写稿','原负系数下界链','原上界保留','图仍由教师示范','曲线示范不授','下一段六轮仍','熟悉求导不重复','此清单不是解题顺序','实际用时按现行计时','本段不另发短稿','不冒未见题')
def main():
 here=Path(__file__).resolve().parent;auto=next((p for p in here.parents if(p/'协作入口.md').is_file()),Path.cwd());ap=argparse.ArgumentParser();ap.add_argument('--root',default=str(auto));ap.add_argument('--out');a=ap.parse_args();root=Path(a.root).resolve();contract=json.loads((here/'学生扫描组件.json').read_text());scanner=here/contract['scanner']['file'];allowfile=here/contract['allowlist']['file'];assert H(scanner.read_bytes())==contract['scanner']['sha256'],'scanner changed';assert H(allowfile.read_bytes())==contract['allowlist']['sha256'],'dispositions changed'
 def key(x):return json.dumps({k:x[k]for k in ['file','pointer','valueSHA256','kind','token','context']},ensure_ascii=False,sort_keys=True,separators=(',',':'))
 allow=json.loads(allowfile.read_text());rows=allow['entries'];assert allow['nonAuthor']is True and allow['passed']is True;assert all(r['kind']=='slash-in-prose-needs-division-unit-or-list-review'and r['token']=='/'and r.get('division')is False for r in rows);allowed={key(r)for r in rows};assert len(allowed)==len(rows)
 def run(out):
  p=subprocess.run([sys.executable,'-I','-B',str(scanner),'--root',str(root),'--out',str(out),'--days','1:7'],cwd=root,capture_output=True,text=True)
  if p.returncode:raise SystemExit('extractor failed: '+p.stderr[-3000:])
  read=lambda f:json.loads((out/f).read_text());summary=read('summary.json');findings=read('findings.json');unknown=read('unknown-containers.json');errors=read('extraction-errors.json');bad=[x for x in findings if key(x)not in allowed];named=[{'file':r['file'],'pointer':r['pointer'],'token':t}for r in read('published-fields.json')for t in NAMED_BACKEND if t in r['text']];result={'passed':not bad and not unknown and not errors and not named,'namedBackendResiduals':named,'scope':'actual first-week primary and after-feedback publication; no approval of unmodified later days','readOnly':True,'materialsVisited':summary['materialsVisited'],'publishedFields':summary['publishedFields'],'undisposedHits':len(bad),'unknownContainers':len(unknown),'projectionErrors':len(errors),'exactReviewedNonDivisionHits':len(findings)-len(bad),'bad':bad,'unknown':unknown,'errors':errors,'scannerSHA256':H(scanner.read_bytes()),'allowlistSHA256':H(allowfile.read_bytes())};(out/'strict-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items()if k not in ['bad','unknown','errors']},ensure_ascii=False));return result['passed']
 if a.out:
  out=Path(a.out).resolve();assert not out.is_relative_to(root),'external output required';assert not out.exists(),'fresh output required';out.mkdir(parents=True);ok=run(out)
 else:
  with tempfile.TemporaryDirectory(prefix='831-student-strict-')as td:ok=run(Path(td))
 raise SystemExit(0 if ok else 1)
if __name__=='__main__':main()
