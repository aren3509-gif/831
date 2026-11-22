"""在运行副本使用真实主入口；生产 /run 端点保持不可达。"""
import contextlib
import importlib.util
import os
from pathlib import Path
import socket
import struct
import sys
from types import SimpleNamespace
from unittest.mock import patch

from 隔离 import need, read, sandbox


def module(path, name):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


@contextlib.contextmanager
def peer_bridge(evidence, endpoint, expected_pid):
    directory=endpoint.parent
    test_paths={directory.parent,directory,endpoint}
    lstat,sock=Path.lstat,socket.socket

    def local_lstat(p):
        actual=lstat(p)
        if p not in test_paths:
            return actual
        need(actual.st_uid==os.getuid() and not actual.st_mode&0o022,'受控端点属主或权限不符')
        return SimpleNamespace(st_mode=actual.st_mode,st_uid=0)

    class PeerSocket(sock):
        def getsockopt(self, level, option, size=0):
            result=super().getsockopt(level,option,size)
            if (level,option,size)==(socket.SOL_SOCKET,socket.SO_PEERCRED,12):
                pid,uid,gid=struct.unpack('3i',result)
                need(pid==expected_pid and uid==os.getuid(),'不是本次指定的受控收件进程')
                return struct.pack('3i',pid,0,gid)
            return result

    with patch.object(Path,'lstat',local_lstat),patch.object(socket,'socket',PeerSocket):
        yield


def main():
    run,root,_=sandbox(sys.argv[1])
    gate=module(root/'发送闸门.py','sandbox_gate')
    gate.evidence.NATIVE_DIR=run/'ipc'/'client'
    args=sys.argv[2:]
    config=run/'受控进程.json'
    if args and args[0]=='--无收件端':
        gate.evidence.NATIVE_DIR=run/'ipc'/'unavailable'
        return gate.main(args[1:])
    if not config.is_file():
        return gate.main(args)
    data=read(config)
    endpoint=gate.evidence.NATIVE_DIR/(data['side']+'.sock')
    with peer_bridge(gate.evidence,endpoint,data['pid']):
        return gate.main(args)


if __name__=='__main__':
    sys.exit(main())
