"""在运行副本使用真实主入口；仅连接隔离副本登记的收件进程。"""
import importlib.util
import sys

from 隔离 import need, rehearsal_side_state, sandbox


def module(path, name):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def main():
    run,root,_=sandbox(sys.argv[1])
    gate=module(root/'发送闸门.py','sandbox_gate')
    args=sys.argv[2:]
    missing = args[:1] == ['--无收件端']
    if missing:
        args = args[1:]

    def sandbox_request(side, operation, payload):
        from 受控收件 import rehearsal_receiver_request
        need(not missing, '缺少本演练收件端')
        state = run
        if not (run/'受控进程.json').is_file() and (run/'分端').is_dir():
            state = rehearsal_side_state(run, side)
        need((state/'受控进程.json').is_file(), '缺少本演练收件端')
        return rehearsal_receiver_request(state, side, operation, payload)

    gate.evidence.host_request = sandbox_request
    return gate.main(args)


if __name__=='__main__':
    sys.exit(main())
