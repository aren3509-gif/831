"""走原协作入口；其子闸门调用也保留演练 Unix 域。"""
from pathlib import Path
import runpy
import subprocess
import sys
from unittest.mock import patch

from 隔离 import BASE,sandbox


def main():
    run,root,_=sandbox(sys.argv[1])
    args=sys.argv[2:]
    previous=subprocess.run
    gate=root/'发送闸门.py'

    def local_run(cmd, *extra, **kwargs):
        if isinstance(cmd,(list,tuple)):
            for i,arg in enumerate(cmd[:4]):
                if Path(str(arg)).name==gate.name and (root/arg).resolve()==gate:
                    cmd=[*cmd[:i],str(BASE/'闸门启动.py'),str(run),*cmd[i+1:]]
                    break
        return previous(cmd,*extra,**kwargs)

    sys.argv=[str(root/'协作同步.py'),*args]
    with patch.object(subprocess,'run',local_run):
        runpy.run_path(str(root/'协作同步.py'),run_name='__main__')


if __name__=='__main__':
    main()
