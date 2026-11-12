"""仓库根运行：python3 -I -B 本文件 method_a/check.py（只对受信任本轮核对脚本执行）。"""
import os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/"协作入口.md").is_file())
p=(HERE/sys.argv[1]).resolve()
if not p.is_relative_to(HERE) or p.suffix!=".py": raise SystemExit("只允许运行候选目录内的Python核对脚本")
text=p.read_text(encoding="utf-8").replace("/workspace/831",str(ROOT)).replace("/workspace/scratch/r12",str(HERE))
os.chdir(ROOT)
sys.argv=[str(p)]+sys.argv[2:]
exec(compile(text,str(p),"exec"),{"__name__":"__main__","__file__":str(p)})
