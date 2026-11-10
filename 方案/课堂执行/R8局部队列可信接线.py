"""当前R8队列的锁/CAS接线；不提供学生写入入口，不授开课或学习成果。"""
from pathlib import Path
import hashlib,importlib.util,json

def install(api):
    rt=api['recovery'];base=api['B']
    file=Path(api['__file__']).with_name('R8局部队列运行.py')
    spec=importlib.util.spec_from_file_location('r8_local_queue_runtime',file)
    queue=importlib.util.module_from_spec(spec);spec.loader.exec_module(queue)
    old_schedule=rt.check_runtime_schedule;old_register=rt.register_reviewed;old_close=rt.close_reviewed
    def check_schedule(registry,runtime):
        errors=old_schedule(registry,runtime)
        for origin in runtime.get(queue.KEY,{}):
            try:queue.validate(rt,registry,runtime,origin)
            except (KeyError,ValueError,TypeError,AttributeError,StopIteration) as exc:
                errors.append('R8局部队列全局记录不一致：'+str(exc))
        return list(dict.fromkeys(errors))
    def register(registry,runtime,cid):
        proposal=runtime.get('continuationReviews',{}).get(cid,{}).get('proposal',{})
        origin=proposal.get('originStageId');q=runtime.get(queue.KEY,{}).get(origin)
        if any(s.get('originStageId')==origin for s in registry.get('R8ConditionalAbilityRecoverySpecs',[])) and not q:
            raise ValueError('本版R8菜单须先建立真实源缺项队列并绑定CID；不能沿旧孤立local路径解除源断点')
        if q:
            queue.validate(rt,registry,runtime,origin)
            entries=[e for e in q['entries'].values() if e.get('continuationId')==cid and e['status']=='bound']
            if len(entries)!=1:raise ValueError('R8局部预约必须先绑定本菜单唯一CID')
        return old_register(registry,runtime,cid)
    def close(registry,runtime,cid,round_feedback_validator=None,final_submission_check=None):
        origin=runtime.get('continuations',{}).get(cid,{}).get('proposal',{}).get('originStageId')
        if origin in runtime.get(queue.KEY,{}):
            return queue.close_local(rt,registry,runtime,cid,api['check_final_frozen_submission'],generic_close=old_close)
        if any(s.get('originStageId')==origin for s in registry.get('R8ConditionalAbilityRecoverySpecs',[])):
            raise ValueError('本版R8菜单不能绕过源队列关闭；局部新稿不代授源报告返回')
        return old_close(registry,runtime,cid,round_feedback_validator,final_submission_check)
    rt.check_runtime_schedule=check_schedule;rt.register_reviewed=register;rt.close_reviewed=close
    def commit(operation,expected_runtime_sha256,payload):
        admission=api['inspect_current']()
        if not admission['allowed']:raise ValueError('当前真实课堂尚未准入：'+'；'.join(admission['reasons']))
        regpath=base/'方案/课堂执行/已审课堂活动登记R5.json';raw=regpath.read_bytes();registry=json.loads(raw.decode('utf-8-sig'))
        digest=hashlib.sha256(raw).hexdigest()
        def mutate(runtime):
            if hashlib.sha256(regpath.read_bytes()).hexdigest()!=digest:raise ValueError('当前登记已变，须重新核源')
            auth=runtime.get('authorization',{})
            if not (runtime.get('formalStarted') is True and auth.get('explicitFormalStart') is True and
                    auth.get('grantedAfterUpgrade') is True and auth.get('sourceUserMessage')):
                raise ValueError('没有当前真实正式开课授权')
            if rt.check_clock(runtime):raise ValueError('当前占用时钟未核清，不能提交队列审单')
            origin=payload.get('originStageId');review=payload.get('review',{})
            if operation=='prepare':new=queue.prepare_queue(rt,registry,runtime,origin,payload['taskIds'],review)
            elif operation=='bind':new=queue.bind_cid(rt,registry,runtime,origin,payload['taskId'],payload['continuationId'])
            elif operation=='save-source-return':
                new=queue.save_source_return(rt,registry,runtime,payload['continuationId'],payload['draft'],review,api['check_final_frozen_submission'])
            elif operation=='finalize-source-return':
                new=queue.finalize_source_return(rt,registry,runtime,origin,review,api['check_final_frozen_submission'])
            else:raise ValueError('未知R8局部队列操作')
            if hashlib.sha256(regpath.read_bytes()).hexdigest()!=digest:raise ValueError('提交前当前登记已变')
            errors=rt.check_runtime_schedule(registry,new)
            if errors:raise ValueError('；'.join(errors))
            return new
        controls=[base/'方案/课堂执行/R5当前升级准入.json',base/'当前版本.json']
        if not all(p.is_file() for p in controls):raise ValueError('当前准入或版本控制不存在')
        bindings={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in controls}
        def admitted_mutate(runtime):
            def recheck():
                if any(not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=h for p,h in bindings.items()):raise ValueError('等锁或事务期间准入/版本控制已变')
                if not api['inspect_current']().get('allowed'):raise ValueError('锁内当前准入已关闭或来源已变')
                if any(hashlib.sha256(p.read_bytes()).hexdigest()!=h for p,h in bindings.items()):raise ValueError('重核期间准入/版本控制已变')
                if hashlib.sha256(regpath.read_bytes()).hexdigest()!=digest:raise ValueError('事务期间登记已变')
            recheck();new=mutate(runtime);recheck();return new
        result=rt.atomic_runtime_update(base/'方案/课堂执行/正式课堂运行证据R5.json',expected_runtime_sha256,admitted_mutate)
        result['operation']='R8-queue:'+operation
        return result
    api['commit_trusted_r8_queue']=commit
    api['R8QueueRuntime']=queue
