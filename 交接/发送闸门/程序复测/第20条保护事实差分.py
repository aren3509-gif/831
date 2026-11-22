"""在两个固定提交间核验受保护实物、原附件及 R12 认定的历史字段。只读 Git。"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

INSTALL='方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
FROZEN=('方案/课堂执行/正式课堂运行证据R5.json','方案/30天任务配置.json','方案/课堂执行/课堂准入核验R5.py')
PHONE_RULES={'手机课堂记录/831讲课框架.md','手机课堂记录/系统改进约定.md'}
MEDIA={'.png','.jpg','.jpeg','.webp','.gif','.svg','.bmp','.tif','.tiff','.pdf','.mp3','.m4a','.wav','.mp4','.mov'}

def sha(raw):return hashlib.sha256(raw).hexdigest()
def packed(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def git(root,*args):return subprocess.check_output(['git','--no-optional-locks',*args],cwd=root)
def tree(root,ref):
    rows={}
    for row in git(root,'ls-tree','-rz',ref).split(b'\0'):
        if row:
            meta,name=row.split(b'\t',1);mode,kind,oid=meta.decode().split()
            rows[name.decode()]=(mode,oid)
    return rows


def compare(root,before,after):
    before=git(root,'rev-parse',before+'^{commit}').decode().strip()
    worktree=after=='WORKTREE'
    after=git(root,'rev-parse',('HEAD' if worktree else after)+'^{commit}').decode().strip()
    left,right=tree(root,before),tree(root,after)
    affected={}
    if worktree:
        touched=git(root,'diff','--no-renames','--name-only','-z','HEAD')+git(root,'ls-files','--others','--exclude-standard','-z')
        for name in {item.decode() for item in touched.split(b'\0') if item}:
            path=root/name
            if not path.is_file() and not path.is_symlink():
                right.pop(name,None);continue
            # 新增范围只需读回受保护事实；候选其他新文件未含旧历史。
            if name not in left and not name.startswith(('学习记录/','手机课堂记录/')):continue
            raw=os.readlink(path).encode() if path.is_symlink() else path.read_bytes()
            mode='120000' if path.is_symlink() else '100755' if path.stat().st_mode & 0o111 else '100644'
            right[name]=(mode,hashlib.sha1(('blob '+str(len(raw))).encode()+b'\0'+raw).hexdigest())
            affected[name]=raw
    def bytes_at(objects,path):
        if objects is right and path in affected:return affected[path]
        return git(root,'cat-file','blob',objects[path][1])
    installer=root/INSTALL
    assert installer.read_bytes()==git(root,'show',after+':'+INSTALL)
    spec=importlib.util.spec_from_file_location('r12_source_readback',installer)
    r12=importlib.util.module_from_spec(spec);spec.loader.exec_module(r12)
    evidence={}
    def witness(title,paths):
        src={};dst={}
        for path in sorted(paths):
            for rev,objects,out in [(before,left,src),(after,right,dst)]:
                if path not in objects:continue
                if out is dst and path in src and left[path]==right[path]:
                    dst[path]=src[path]
                else:
                    out[path]=[objects[path][0],sha(bytes_at(objects,path))]
        changed=[p for p in sorted(set(src)|set(dst)) if src.get(p)!=dst.get(p)]
        evidence[title]=dict(改前数=len(src),改后数=len(dst),改前汇总SHA256=sha(packed(src)),
                            改后汇总SHA256=sha(packed(dst)),差异=changed)
    all_paths=set(left)|set(right)
    witness('学习记录全目录',[p for p in all_paths if p.startswith('学习记录/')])
    witness('手机课堂记录除两份规则文本',[p for p in all_paths if p.startswith('手机课堂记录/') and p not in PHONE_RULES])
    witness('正式运行账冻结课表及完整准入程序',FROZEN)
    witness('已有图像影音PDF附件',[p for p in left if Path(p).suffix.lower() in MEDIA])
    witness('已有历史及审单签字回执命名的原件',[p for p in left if r12.is_hist(tuple(Path(p).parts))
            or any(word in Path(p).name for word in ('审单','签字','签证','回执','独审','复审'))])
    brief='开课简报基准.json'
    old_brief,old_fmt=r12.fmt_of(bytes_at(left,brief))
    new_brief,new_fmt=r12.fmt_of(bytes_at(right,brief))
    old_review=sha(r12.dump({'reviewed':old_brief.get('reviewed')},old_fmt))
    new_review=sha(r12.dump({'reviewed':new_brief.get('reviewed')},new_fmt))
    diffs=[];old_count=0; checked=0; unchanged=0
    for p in sorted(left):
        if not p.endswith('.json'):continue
        if left[p]==right.get(p):
            unchanged+=1;continue
        checked+=1
        old=r12.protected_frontiers(json.loads(bytes_at(left,p)))
        new=r12.protected_frontiers(json.loads(bytes_at(right,p))) if p in right else {}
        old_count+=len(old)
        for key,value in old.items():
            if key in new and r12.value_hash(new[key])==r12.value_hash(value):continue
            different=dict(文件=p,字段=list(key),改前SHA256=r12.value_hash(value),
                            改后SHA256=r12.value_hash(new[key]) if key in new else None)
            if isinstance(value,list) and isinstance(new.get(key),list):
                common=0
                for a,b in zip(value,new[key]):
                    if r12.value_hash(a)!=r12.value_hash(b):break
                    common+=1
                different.update(改前项数=len(value),改后项数=len(new[key]),相同前缀项数=common)
            diffs.append(different)
    return dict(基准=before,候选所依提交=after,读回工作目录=worktree,保护事实=evidence,原R12程序SHA256=sha(installer.read_bytes()),
                旧史字段=dict(相同Git对象直接保真的原JSON数=unchanged,逐值比较的变动原JSON数=checked,
                            其中既存历史容器数=old_count,差异=diffs),
                简报已复核原件=dict(改前SHA256=old_review,改后SHA256=new_review,相同=old_review==new_review),
                保护差分通过=not diffs and old_review==new_review and not any(v['差异'] for v in evidence.values()),
                完整受保护装入见证=False)


if __name__=='__main__':
    result=compare(Path(sys.argv[1]).resolve(),sys.argv[2],sys.argv[3])
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(0 if result['保护差分通过'] else 1)
