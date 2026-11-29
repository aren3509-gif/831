"""831 放行日志与宿主接入。仓库只存授权；实际投递和呈现由宿主提供。"""
import contextlib
from datetime import datetime, timedelta
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
import secrets
import socket
import stat
import struct
import subprocess
import tempfile

BRANCH = 'refs/heads/发送闸门放行日志'
LOCAL_OPERATIONS = frozenset({'local-availability', 'record-local-message', 'read-local-message', 'record-local-intent',
                              'reserve-local-release', 'deliver-local-release', 'lookup-local-release',
                              'read-local-release-figures'})


class EvidenceError(RuntimeError):
    pass


def require(value, message):
    if not value:
        raise EvidenceError(message)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def store(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('wb', dir=path.parent, delete=False) as stream:
        name = stream.name
        try:
            stream.write(encoded(value) + b'\n')
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            os.unlink(name)
            raise
    try:
        os.replace(name, path)
        if os.name == 'posix':
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextlib.contextmanager
def checkout_lock(root):
    import fcntl
    here = Path(_git(root, 'rev-parse', '--absolute-git-dir').decode().strip())
    with (here / '831-gate.lock').open('ab') as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def _git(root, *args, data=None):
    run = subprocess.run(['git', '--no-optional-locks', *args], cwd=root, input=data,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if run.returncode:
        raise EvidenceError('Git 操作未完成：' + args[0] + '；请核对仓库、远端、并发写入和网络。')
    return run.stdout


class Ledger:
    """分支中每一提交仅存一个事件，并以前一提交为父。不同检出依靠非强推解决竞争。"""

    def __init__(self, root, *, read_remote=None):
        self.root = Path(root)
        self.read_remote = read_remote
        self.git_dir = Path(_git(root, 'rev-parse', '--absolute-git-dir').decode().strip())
        self.anchor = self.git_dir / '831-gate-remote-head.json'

    def read(self, *, check_events=None, remember=True):
        remote = self.read_remote or 'origin'
        if self.read_remote:
            require(_git(self.root, 'ls-remote', '--get-url', remote).decode().strip() == remote,
                    '收件见证读授权的实际远端已被重定向')
        response = _git(self.root, 'ls-remote', '--refs', remote, BRANCH).decode().splitlines()
        require(len(response) <= 1, '放行日志分支应只有一个头')
        expected = json.loads(self.anchor.read_bytes()) if self.anchor.exists() else None
        if not response:
            require(not expected, '远端放行日志已消失')
            if check_events is not None:
                check_events([])
            return None, []
        head, reference = response[0].split('\t')
        require(reference == BRANCH, '远端放行日志名称不符')
        _git(self.root, 'fetch', '--quiet', '--no-tags', remote, head)
        if expected:
            _git(self.root, 'merge-base', '--is-ancestor', expected, head)
        commits = _git(self.root, 'rev-list', '--reverse', '--parents', head).decode().splitlines()
        events = []
        previous = None
        keys = set()
        counts = {}
        for line in commits:
            oid, *parents = line.split()
            require(parents == ([previous] if previous else []), '日志须是单一只追加提交链')
            listing = _git(self.root, 'ls-tree', '-z', oid)
            records = listing.rstrip(b'\0').split(b'\0')
            require(len(records) == 1 and records[0].startswith(b'100644 blob ')
                    and records[0].endswith(b'\tevent.json'), '日志提交只能包含普通事件文件')
            event = json.loads(_git(self.root, 'show', oid + ':event.json'))
            self.validate(event, keys, counts)
            events.append(event)
            previous = oid
        if check_events is not None:
            check_events(events)
        if remember:
            store(self.anchor, head)
        return head, events

    @staticmethod
    def validate(event, keys, counts):
        require(isinstance(event, dict) and event.get('schema') == 1, '日志事件版本错误')
        key = event.get('key')
        require(isinstance(key, str) and key and key not in keys, '日志事件键缺失或重复')
        keys.add(key)
        if event.get('kind') == 'probe':
            require(key.startswith('probe:') and event.get('side') in ('GPT', 'Claude'),
                    '端能力探针格式错误')
            return
        require(event.get('kind') == 'release', '未知日志事件类型')
        record = event.get('record', {})
        day, number = record.get('day'), record.get('M')
        require(type(day) is int and day > 0 and type(number) is int, '放行编号无效')
        require(key == f'release:{day}:{number}' and number == counts.get(day, 0) + 1,
                '日志同一课程日的编号须从1连续')
        require(isinstance(event.get('body'), str) and hashlib.sha256(event['body'].encode()).hexdigest()
                == record.get('正文SHA256'), '日志正文与记录指纹不符')
        counts[day] = number

    def event_commit(self, head, rows, event, expected_parent):
        require(event in rows, '远端读回缺少本次事件')
        distance = len(rows) - 1 - rows.index(event)
        line = _git(self.root, 'rev-list', '--parents', '-n', '1', f'{head}~{distance}').decode().split()
        require(line[1:] == ([expected_parent] if expected_parent else []), '本次事件的实际提交前像不符')
        return line[0]

    def append(self, event, expected_head):
        head, events = self.read()
        old = next((r for r in events if r['key'] == event['key']), None)
        if old is not None:
            require(old == event, '同一日志键已有不同内容')
            return self.event_commit(head, events, event, expected_head)
        require(head == expected_head, '远端头已变化，须按最新事实重新核对')
        keys, counts = set(), {}
        for row in events:
            self.validate(row, keys, counts)
        self.validate(event, keys, counts)
        blob = _git(self.root, 'hash-object', '-w', '--stdin', data=encoded(event)).decode().strip()
        tree = _git(self.root, 'mktree', data=f'100644 blob {blob}\tevent.json\n'.encode()).decode().strip()
        args = ['commit-tree', tree, *(['-p', head] if head else []), '-m', '831 ' + event['key']]
        commit = _git(self.root, *args).decode().strip()
        _git(self.root, 'push', '--quiet', 'origin', commit + ':' + BRANCH)
        # A concurrent writer can append after our push. Confirm our object is still in the chain.
        after, rows = self.read()
        require(self.event_commit(after, rows, event, head) == commit, '推送后读回的事件提交不符')
        return commit


def platform_connection(conn, side, operation):
    # 兼容此前由系统服务管理者独立部署的原生适配器。授课端的旧 root 模拟收件进程不具该身份。
    directory = Path('/run/831-native')
    endpoint = directory / (side + '.sock')
    require(os.geteuid() != 0 and endpoint.exists(),
            '待核独立来源：' + operation + ' 需要本端平台原件或独立签认；普通用户宿主只能证明本地收件')
    for parent in (directory.parent, directory):
        st = parent.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
                '平台适配器目录的系统属主或权限不符')
    st = endpoint.lstat()
    require(stat.S_ISSOCK(st.st_mode) and st.st_uid == 0, '平台适配器端点属主或类型不符')
    conn.connect(str(endpoint))
    pid, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    require(uid == 0, '平台适配器的实际对端身份不符')
    args = (Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0')
    require(args and not any(os.fsdecode(arg).endswith('/受控收件.py') or arg == '服务-正式'.encode()
                             for arg in args), '旧授课端收件服务不能签发独立平台证明')


def host_request(side, operation, payload):
    """本地收件和独立来源分别验证，复用相同的 nonce、端别和逐请求载荷绑定。"""
    require(side in ('GPT', 'Claude'), '端名无效')
    local = operation in LOCAL_OPERATIONS
    if local:
        launcher = Path(__file__).resolve().parent / '本地宿主' / '启动.py'
        spec = importlib.util.spec_from_file_location('gate831_local_host', launcher)
        host = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(host)
    nonce = secrets.token_hex(24)
    request = dict(version=1, operation=operation, side=side, nonce=nonce, payload=payload)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(145 if operation == 'verify-review-semantics' else 30)
        if local:
            try:
                host.connect_receiver(side, conn)
            except (ValueError, OSError) as exc:
                raise EvidenceError('本检出宿主未就绪：' + str(exc)) from exc
        else:
            platform_connection(conn, side, operation)
        conn.sendall(encoded(request) + b'\n')
        with conn.makefile('rb') as stream:
            raw = stream.readline(1024 * 1024 + 1)
    require(raw.endswith(b'\n') and len(raw) <= 1024 * 1024, '原生适配器回执不完整或过大')
    reply = json.loads(raw)
    require(isinstance(reply, dict) and reply.get('nonce') == nonce
            and reply.get('operation') == operation and reply.get('side') == side
            and reply.get('requestSHA256') == digest(request) and isinstance(reply.get('result'), dict),
            '原生适配器拒绝或回执未绑定本次输入')
    require(reply.get('ok') is True, '宿主拒绝该操作：' + str(reply['result'].get('error', operation)))
    if local:
        require(reply['result'].get('hostKind') == host.HOST_KIND and reply['result'].get('scope') == 'local-checkout',
                '宿主回执的来源范围不符')
    else:
        require(reply['result'].get('hostKind') != 'local-teacher-host'
                and reply['result'].get('scope') != 'local-checkout', '本机登记不能充当独立平台证明')
    return reply['result']


LAYOUT_MODULE = '发送闸门/完整正文排版.py'
OVERTIME_MODULE = '发送闸门/普通日续时宿主接线.py'
TEACHER_MODULES = ('发送闸门/主控指令.py', '发送闸门/分角色派工.py')
INSTALL_CORE = ('发送闸门.py','发送闸门/规则.json','发送闸门/说明.md','发送闸门/katex.json',
                '发送闸门/放行证据.py','发送闸门/经济学核验.py','发送闸门/冷读.py','发送闸门/图片边距.py','发送闸门/经济学题簇.json','发送闸门/历史纠正.py',
                '发送闸门/日计划组装.py','发送闸门/逐日备课.py','协作同步.py','发送闸门/完整正文排版.py','发送闸门/普通日续时宿主接线.py', *TEACHER_MODULES)
MANIFEST='831-base-manifest.json'
ADMISSION='方案/课堂执行/R5当前升级准入.json'


def locate_installation(root,pin=''):
    """以提交树的真实字节定位首次安装，工作树和后来写入的锚均不能改变边界。"""
    import re
    root=Path(root)
    require(_git(root,'rev-parse','--is-shallow-repository').strip()==b'false','安装历史不全，不能定位首次装入')
    require(not pin or re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',pin),'装入提交锚格式无效')
    roots=_git(root,'log','--full-history','--no-renames','--diff-filter=A','--format=%H','HEAD','--',INSTALL_CORE[0]).decode().split()
    require(len(roots)==1,'缺少唯一已装入并可核回的完整 Git 提交锚（未提交、重复引入或重建）')
    oid=roots[0]
    require(not pin or pin==oid,'指定安装锚偏离根程序的唯一首次引入提交')
    require(not _git(root,'log','--full-history','--no-renames','--diff-filter=D','--format=%H',oid+'..HEAD','--',INSTALL_CORE[0]).strip(),
            '已安装的根程序被移除')
    _git(root,'merge-base','--is-ancestor',oid,'HEAD')
    def blob(path):
        listing=_git(root,'ls-tree','-z',oid,'--',path)
        require(listing.startswith((b'100644 blob ',b'100755 blob ')) and listing.count(b'\0')==1,'安装提交缺受保护普通文件：'+path)
        return _git(root,'show',oid+':'+path)
    baseline=json.loads(blob(MANIFEST))
    admissions_raw=blob(ADMISSION)
    admission=json.loads(admissions_raw)
    files=baseline.get('files') or {}
    serialization=(json.dumps(files,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    require(baseline.get('format')=='831-mobile-base-v1' and baseline.get('systemId')=='831-DIRECT-LEARNING' and
            baseline.get('executionVersion')=='831-R11-20261110' and baseline.get('baseId')==hashlib.sha256(serialization).hexdigest(),
            '首次装入提交的手机基线身份或完整索引不符')
    require(files.get(ADMISSION)==dict(bytes=len(admissions_raw),sha256=hashlib.sha256(admissions_raw).hexdigest()),
            '手机基线未绑定首次装入提交的真实准入文件')
    protected={}
    admitted=admission.get('approvedSourceHashes') or {}
    # 使用初装提交中的入口与文件，旧版历史签名继续按原核心集合读回。
    includes_layout = (LAYOUT_MODULE.encode() in blob(INSTALL_CORE[0])
                       or bool(_git(root,'ls-tree','-z',oid,'--',LAYOUT_MODULE)))
    includes_overtime = OVERTIME_MODULE.encode() in blob(INSTALL_CORE[0])
    entry = blob(INSTALL_CORE[0])
    includes_teacher = (any(name.encode() in entry for name in TEACHER_MODULES)
                        or bool(_git(root, 'ls-tree', '-z', oid, '--', *TEACHER_MODULES)))
    for name in INSTALL_CORE:
        if name in TEACHER_MODULES and not includes_teacher:
            continue
        if name == OVERTIME_MODULE and not includes_overtime:
            continue
        if name == LAYOUT_MODULE and not includes_layout:
            continue
        raw=blob(name)
        sha=hashlib.sha256(raw).hexdigest()
        require(files.get(name)==dict(bytes=len(raw),sha256=sha) and admitted.get(name)==sha,'手机基线和准入没有同时登记实际核心字节：'+name)
        protected[name]=sha
    return dict(commit=oid,tree=_git(root,'rev-parse',oid+'^{tree}').decode().strip(),core=protected,baseId=baseline['baseId'])


def verify_installation_signature(root,proof,signers):
    """Git SSH 验签的可信主体验证。正式调用只接受系统管理员部署的授权公钥表。"""
    ref=Path(signers)
    require(ref.is_file() and not ref.is_symlink(),'缺少可信安装签名者配置')
    _git(root,'-c','gpg.format=ssh','-c','gpg.ssh.program=/usr/bin/ssh-keygen',
         '-c','gpg.ssh.allowedSignersFile='+str(ref.resolve()),'verify-commit',proof['commit'])


def checked_lock_holder(lock, source):
    require(isinstance(lock, dict), f'{source}：授课权必须是 JSON 对象')
    require('holder' in lock, f'{source}：授课权缺少 holder 字段')
    holder = lock['holder']
    if holder is not None:
        require(isinstance(holder, str), f'{source}：授课权 holder 类型错误')
        require(holder in ('GPT', 'Claude'), f'{source}：授课权 holder 是未知端别')
    return holder


def parse_teaching_lock(raw, source):
    try:
        lock = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(f'{source}：授课权不是有效 JSON：{exc}') from exc
    checked_lock_holder(lock, source)
    return lock


def lock_transition(previous,current):
    import datetime
    import re
    try:
        holder = checked_lock_holder(previous, '父提交')
        current_holder = checked_lock_holder(current, '子提交')
    except EvidenceError:
        return False
    ph,ch=previous.get('history'),current.get('history')
    if not isinstance(ph,list) or not isinstance(ch,list) or len(ch)!=len(ph)+1 or ch[:-1]!=ph or not isinstance(ch[-1],dict):
        return False
    last=ch[-1]
    actor,kind,at=last.get('actor'),last.get('event'),last.get('at')
    if actor not in ('GPT','Claude') or not isinstance(at,str):
        return False
    try:
        when=datetime.datetime.fromisoformat(at)
        if when.tzinfo is None or ph and when<datetime.datetime.fromisoformat(ph[-1]['at']):
            return False
    except (KeyError,TypeError,ValueError):
        return False
    if kind=='release':
        if holder!=actor or current_holder is not None or any(current.get(k) is not None for k in ('since','sessionHash')):
            return False
        fields={'holder','history','since'}
        if set(current)==fields | {'releasedBy','releasedAt'}:
            # 协作同步 save --release 写入的既有记录格式。
            return current['releasedBy']==actor and current['releasedAt']==at
        return set(current)==fields | {'sessionHash'}
    if kind not in ('takeover','claim') or (kind=='claim')!=(holder is None) or last.get('previousHolder')!=holder:
        return False
    if kind=='takeover' and not (isinstance(last.get('reason'),str) and last['reason'].strip()):
        return False
    return (set(current)=={'holder','history','since','sessionHash'} and current_holder==actor and current.get('since')==at
            and bool(re.fullmatch('[0-9a-f]{64}',str(current.get('sessionHash','')))) and current.get('sessionHash')!=previous.get('sessionHash'))


_STOP_ACTION = r'(?:停(?:一下)?课|下课)'
_HERE = r'这[里儿]'
DIRECT_STOP = re.compile(
    r'(?:请\s*)?'
    rf'(?:(?:我们)?今天(?:的课)?(?:就|先)?(?:{_STOP_ACTION}|学到{_HERE}|到{_HERE}|学完了)'
    rf'|(?:我们\s*)?(?:先|就|暂时)?{_STOP_ACTION}'
    r'|(?:先|暂时)?暂停(?:(?:本|这)[节堂]课|上课)'
    r'|(?:结束|停止)(?:本[节堂]课|这[节堂]课|今天的课)'
    rf'|(?:本[节堂]课|这[节堂]课)(?:到{_HERE}就停课|先到{_HERE}|就到{_HERE}))'
    r'(?:吧)?')
_STOP_PREFIX = re.compile(r'^(?:(?:好(?:的)?|老师(?:您好)?)[，,：:]\s*){1,2}')
_STOP_SUFFIX = re.compile(r'[，,]\s*(?:谢谢(?:老师)?|老师)$')
_TERMINAL_STOP_MARK = re.compile(r'[。.!！]$')
_CLAUSE_END = '。.!！?？;；\r\n'
_CLAUSE_BOUNDARY = _CLAUSE_END + '，,：:'
_QUOTE_END = {'“': '”', '‘': '’', '「': '」', '『': '』', '"': '"'}
_STOP_REPORTED = re.compile(r'(?:转述|复述|(?:他|她|老师)说|不要说|别说)[^。.!！?？;；]*$')
_STOP_QUESTION = re.compile(r'[？?]|(?:吗|么)[。.!！\s]*$|(?:能不能|可不可以|要不要|是否|如何|怎么)|(行|好)不\1')
_STOP_NEGATED = re.compile(r'(?:别|不(?:要|用|必|想|该|能|准备|打算)|无需|暂不)[^，,。.!！?？;；\n]{0,12}'
                           r'(?:停|下课|结束|收尾|到这[里儿])')
_CONTINUE_COMMAND = re.compile(r'(?:^|[。.!！?？;；：:,，\r\n])\s*(?:请|先|我们)?\s*(?:继续|接着)'
                                r'(?:讲(?:课|下一[题段])?|上课|讲解|做题|下一[题段])(?:吧)?\s*(?=$|[。.!！?？;；,，\r\n])')


def direct_stop_command(words):
    if not isinstance(words, str):
        return False
    command = _TERMINAL_STOP_MARK.sub('', words.strip())
    command = _STOP_PREFIX.sub('', command)
    command = _STOP_SUFFIX.sub('', command).strip()
    return bool(DIRECT_STOP.fullmatch(command))


def checked_stop_span(raw, span, excluded, combined):
    left, selected, right = (part.decode('utf-8') for part in (raw[:span[0]], raw[span[0]:span[1]], raw[span[1]:]))
    claim = selected.strip()
    require(any(c.isalnum() for c in claim), '独立判读未选定停课原句')
    prefix, suffix = left.rstrip(' \t'), right.lstrip(' \t')
    adjacent_submission = combined and re.search(r'(?:^|[。；，,\r\n])\s*(?:请)?(?:交卷|收卷)(?:并|同时)$', prefix)
    require((not prefix or prefix[-1] in _CLAUSE_BOUNDARY or adjacent_submission) and
            (not suffix or claim[-1] in _CLAUSE_END or suffix[0] in _CLAUSE_BOUNDARY),
            '停课判读须指向完整原句，不能截去语气、否定或引述')
    open_quotes = []
    for char in left:
        if open_quotes and char == open_quotes[-1]:
            open_quotes.pop()
        elif char in _QUOTE_END:
            open_quotes.append(_QUOTE_END[char])
    require(not open_quotes and not any(char in _QUOTE_END for char in claim) and not _STOP_REPORTED.search(prefix)
            and not _STOP_REPORTED.search(claim), '停课原句属于引述或转述')
    question_tail = re.split(r'[。.!！;；,，\r\n]', suffix[1:], maxsplit=1)[0] if suffix.startswith(('，', ',')) else ''
    require(not (_STOP_QUESTION.search(claim) or _STOP_NEGATED.search(claim)
                 or suffix.startswith(('？', '?')) or _STOP_QUESTION.search(question_tail)), '停课原句有否定或疑问')
    visible = bytearray(raw)
    for spans in excluded:
        for start, end in spans:
            visible[start:end] = b' ' * (end - start)
    require(not _CONTINUE_COMMAND.search(visible.decode('utf-8')), '同一消息另有明确继续课堂的相冲突指令')


def student_stop_control(proof, side, day, segment, *, starting=False):
    """验证原端的明确停课，或核复杂同条控制的原事实绑定。"""
    original = proof.get('original')
    require(isinstance(original, str) and original, '停课缺原学生消息文字')
    if 'control' not in proof:
        require(direct_stop_command(original), '停课原话不是明确的单独停课指令；合并交卷须有原端独立控制判读')
        if starting or 'hasSubmission' in proof:
            require(proof.get('hasSubmission') is False, '原端未确认单独停课消息没有同条终稿或附件')
        return None
    control = proof['control']
    require(isinstance(proof.get('hostKind'), str) and proof['hostKind'].strip()
            and proof['hostKind'] != 'local-teacher-host' and proof.get('scope') != 'local-checkout'
            and isinstance(control, dict) and control.get('policy') == '831-stop-control-1'
            and control.get('decision') == 'affirmative' and control.get('otherControls') == []
            and control.get('prerequisite') in ('none', 'same-message-final-receipt')
            and isinstance(control.get('attestationId'), str) and control['attestationId'].strip(),
            '停课缺原端独立判读、指令有冲突或条件尚待核实')
    event = segment.get('宿主开课事件')
    require(event and control.get('segment') == dict(eventId=event, startedAt=segment.get('at'))
            and control.get('side') == side and control.get('day') == day and control.get('eventId') == proof.get('eventId'),
            '独立停课判读与当天、授课端、原消息或当前续段不同')
    combined = control['prerequisite'] == 'same-message-final-receipt'
    binding = control.get('submissionBinding')
    if combined:
        require(isinstance(binding, dict) and binding.get('studentMessageId') == proof.get('eventId')
                and binding.get('day') == day and all(binding.get(k) for k in ('stage', 'activityId', 'attemptId', 'question')),
                '独立停课判读未绑定同条最终稿的题面、活动及尝试')
    else:
        require(proof.get('hasSubmission') is False and binding is None and control.get('answerSpans') == []
                and control.get('attachmentRefsSHA256') == digest([]), '单独停课判读须证明本条没有终稿或附件')
    when = datetime.fromisoformat(control.get('observedAtUTC', ''))
    began = datetime.fromisoformat(segment['at'])
    require(when.utcoffset() == timedelta(0) and began.utcoffset() is not None and began <= when,
            '停课的原消息时间未绑定本续段')
    raw = original.encode('utf-8')
    require(hashlib.sha256(raw).hexdigest() == control.get('originalSHA256') and
            isinstance(control.get('attachmentRefsSHA256'), str) and
            re.fullmatch(r'[0-9a-f]{64}', control['attachmentRefsSHA256']), '独立判读未绑定完整原文和原附件')
    excluded = [control.get(key) for key in ('answerSpans', 'quotationSpans')]
    require(all(isinstance(spans, list) for spans in excluded), '停课须区分答卷及转述区间')
    stop = control.get('stopSpan')
    spans = [stop, *(span for group in excluded for span in group)]
    require(all(isinstance(span, list) and len(span) == 2 and all(type(i) is int for i in span)
                and 0 <= span[0] < span[1] <= len(raw) for span in spans), '停课、答卷或转述的字节区间不符')
    ordered = sorted(spans)
    require(all(first[1] <= second[0] for first, second in zip(ordered, ordered[1:])), '停课控制与答卷或转述区间重叠')
    for start, end in ordered:
        raw[start:end].decode('utf-8')
    checked_stop_span(raw, stop, excluded, combined)
    return control


def stop_takeover_event(root, commit, side):
    """从单父接管提交取实际交割原因，禁止把提交号当作原话。"""
    require(isinstance(commit, str) and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit),
            '须有可查回的接管提交')
    lineage = _git(root, '--no-replace-objects', 'rev-list', '--parents', '-n', '1', commit).decode().split()
    require(len(lineage) == 2 and lineage[0] == commit, '须为单父接管提交')
    def teaching_lock_at(oid):
        return parse_teaching_lock(_git(root, '--no-replace-objects', 'show', oid + ':授课权.json'),
                                   f'提交 {oid[:8]} 的授课权.json')

    previous, current = teaching_lock_at(lineage[1]), teaching_lock_at(commit)
    require(lock_transition(previous, current), '接管与当前段原授课权交割记录不同')
    event = current['history'][-1]
    require(event['event'] == 'takeover' and event['actor'] == side, '接管与当前段原授课权交割记录不同')
    return event
