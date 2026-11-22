"""实核封存原排程，再以独立内存合同检查可变日数；不改配置、准入和 R5。"""
from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent/'全天演练'))
from 观测输入 import CONFIG,REGISTRY,APPROVAL,by_original_hash,observed_schedule
from 隔离 import RUNTIME,ADMISSION,read,encoded,sha,sha_file,git
from 闸门启动 import module


def main(root):
    raw=(root/CONFIG).read_bytes()
    actual_reg=(root/REGISTRY).read_bytes()
    actual=json.loads(actual_reg)
    authority=read(root/APPROVAL)['approvedSourceHashes']
    old=by_original_hash(root,CONFIG,read(root/RUNTIME)['occupiedClock']['sourceConfigSHA256'],raw)
    approved_reg=by_original_hash(root,REGISTRY,authority[REGISTRY],actual_reg)
    native=observed_schedule(raw,actual,authority,approved_reg,old)
    assert len(native)==30 and sum(d['capacityMinutes'] for d in native)==9000
    # 只建排程字段的结构夹具。实际准入文件与课程登记均不写入。
    model=json.loads(raw)
    extra=deepcopy(native[-1]);extra['day']=31
    extra['activities']=[dict(id='仓外测试-顺延事项',minutes=extra['fixedMinutes'])]
    model['days'].append(extra)
    next_bytes=encoded(model)
    registered={k:deepcopy(actual[k]) for k in ('sourceConfigSHA256','budget','activities','dayBudgetSlots')}
    registered['sourceConfigSHA256']=sha(next_bytes)
    registered['budget']['totalOccupied']+=300
    registered['activities'].append(dict(day=31,activityId=extra['activities'][0]['id'],minutes=extra['fixedMinutes']))
    registered['dayBudgetSlots'].append(dict(day=31))
    test_reg=encoded(registered);anchors={CONFIG:sha(next_bytes),REGISTRY:sha(test_reg)}
    days=observed_schedule(next_bytes,registered,anchors,test_reg,old)
    assert len(days)==31 and days[:len(native)]==native
    refused=[]
    def reject(label,c,r,a,prior):
        try: observed_schedule(c,r,a,prior,old)
        except ValueError as e: refused.append(dict(场景=label,结果=str(e)))
        else: raise AssertionError(label)
    reject('新排程及登记均未入原准入',next_bytes,registered,authority,test_reg)
    reject('只核新排程，仍引用旧登记',next_bytes,registered,{CONFIG:sha(next_bytes),REGISTRY:authority[REGISTRY]},approved_reg)
    reject('只改工作登记日数',raw,registered,authority,approved_reg)
    changed=deepcopy(model);changed['days'][0]['activities'][0]['minutes']+=1
    bad=encoded(changed); broken=dict(registered,sourceConfigSHA256=sha(bad))
    reject('两侧同文仍改写旧封存前缀',bad,broken,{CONFIG:sha(bad),REGISTRY:sha(encoded(broken))},encoded(broken))
    changed=deepcopy(registered);changed['activities'][-1]['minutes']+=1
    reject('新增日同号但实际登记分钟不同',next_bytes,changed,anchors,test_reg)
    changed=deepcopy(registered);changed['budget']['totalOccupied']-=300
    reject('新登记仍沿用旧总预算',next_bytes,changed,anchors,test_reg)
    gate=module(root/ADMISSION,'r5_day24_authority')
    assert not gate.recovery.day_number(31)
    assert raw==(root/CONFIG).read_bytes() and actual_reg==(root/REGISTRY).read_bytes()
    print(json.dumps(dict(来源提交=git(root,'rev-parse','HEAD'),原封存排程SHA256=sha(old),原准入配置SHA256=authority[CONFIG],
        当前登记SHA256=sha(actual_reg),原准入登记SHA256=sha(approved_reg),原排程日数=len(native),原容量分钟=9000,
        独立内存合同=dict(起始原日数=len(native),延长后=len(days),旧日原值完整=True,总容量分钟=sum(d['capacityMinutes'] for d in days),
            范围='只验证观察器消费排程事实，未签发顺延授权、未调用真实换日'),
        拒例=refused,现行原R5接受第31天=False,运行账SHA256=sha_file(root/RUNTIME)),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main(Path(sys.argv[1]).resolve())
