"""仅从仓外检出调用原课堂事务，期望前像由驱动读取。"""
import json
import sys

from 隔离 import ADMISSION,RUNTIME,need,read,sandbox,sha_file
from 闸门启动 import module

OPERATIONS={
    'clock-start','clock-observe','clock-pause','clock-resume','clock-close-day','clock-next-day',
    'clock-continue-day','start-learning-write','finish-learning-write','freeze-learning-draft',
    'start-original-write','finish-original-write','freeze-original-draft','restart-learning-attempt',
    'register','begin','finish','close','archive-historical-a1-feedback',
    'begin-supplemental-feedback','finish-supplemental-feedback','settle-supplemental-feedback',
}


def main():
    _,root,_=sandbox(sys.argv[1])
    instruction=json.load(sys.stdin)
    operation=instruction['operation']
    need(operation in OPERATIONS,'不属于演练支持的原可信事务：'+operation)
    before=instruction['expectedRuntimeSHA256']
    need(sha_file(root/RUNTIME)==before,'原可信事务执行前像已改变')
    gate=module(root/ADMISSION,'sandbox_original_r5')
    result=gate.commit_trusted_recovery(operation,before,**instruction['parameters'])
    runtime=read(root/RUNTIME)
    print(json.dumps(dict(operation=operation,beforeRuntimeSHA256=before,afterRuntimeSHA256=sha_file(root/RUNTIME),
                         returnedOperation=result.get('operation'),runtimeDay=runtime.get('day'),
                         actualClockDay=(runtime.get('occupiedClock') or {}).get('day'),
                         stage=runtime.get('currentStageId')),ensure_ascii=False))


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(f'原可信事务拒绝：{exc}',file=sys.stderr)
        sys.exit(1)
