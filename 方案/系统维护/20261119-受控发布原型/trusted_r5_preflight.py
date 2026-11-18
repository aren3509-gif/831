"""Real installed R5 read-only preflight for a separate, trusted publisher.

This is a deployable read-only admission component, *not* a teacher/sender.
It executes the real installed R5 CLI in a disposable full-checkout copy; it
never patches student facts/authorization and never acquires teaching rights.
A production sender and real after-delivery CAS integration remain separate.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from release_adapter import ReleaseDenied, ReleaseRequest, TrustedSnapshot
from trusted_source import ReviewedGitSource, SourceBinding, digest, safe_path

R5_SCRIPT = '方案/课堂执行/课堂准入核验R5.py'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
GATE = '方案/课堂执行/R5当前升级准入.json'
VERSION = '当前版本.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
TEACHING_AUTHORITY = '授课权.json'
MUST_STAY = (R5_SCRIPT, RUNTIME, GATE, VERSION, REGISTRY, TEACHING_AUTHORITY)
HEX40 = re.compile(r'^[0-9a-f]{40}$')


def subprocess_json(args: list[str], timeout_seconds: int) -> dict:
    try:
        p = subprocess.run(args, check=False, capture_output=True,
                           timeout=timeout_seconds, text=True, encoding='utf-8',
                           env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ReleaseDenied('REAL_R5_EXECUTION_UNAVAILABLE') from exc
    if p.returncode != 0:
        raise ReleaseDenied('REAL_R5_SCRIPT_FAILED')
    try:
        result = json.loads(p.stdout)
    except (ValueError, TypeError) as exc:
        raise ReleaseDenied('REAL_R5_RESPONSE_INVALID') from exc
    if not isinstance(result, dict) or result.get('readOnly') is not True or result.get('studentFactsWritten') != 0:
        raise ReleaseDenied('REAL_R5_READONLY_CONTRACT_FAILED')
    if not isinstance(result.get('allowed'), bool) or not isinstance(result.get('reasons'), list):
        raise ReleaseDenied('REAL_R5_RESPONSE_INVALID')
    return result


@dataclass(frozen=True)
class InstalledR5Preflight:
    teaching_checkout: Path
    approved_commit: str
    binding: SourceBinding
    # This code must run in an OS-protected publisher distinct from Codex.
    # The checkout must be a verified *teaching* checkout, not an in-progress
    # maintenance branch. All proof material is held by the trusted operator.
    expected_teaching_holder: str
    python_executable: str = sys.executable

    def _assert_pinned_checkout(self) -> None:
        if not isinstance(self.expected_teaching_holder, str) or not self.expected_teaching_holder.strip():
            raise ReleaseDenied('EXPECTED_TEACHING_HOLDER_REQUIRED')
        if not HEX40.fullmatch(self.approved_commit):
            raise ReleaseDenied('APPROVED_COMMIT_MUST_BE_FULL_SHA')
        if not Path(self.teaching_checkout).is_dir():
            raise ReleaseDenied('TEACHING_CHECKOUT_MISSING')
        try:
            p = subprocess.run(['git', '-C', str(self.teaching_checkout), 'rev-parse', 'HEAD'],
                               capture_output=True, text=True, check=True, timeout=15)
        except (subprocess.TimeoutExpired, OSError, subprocess.CalledProcessError) as exc:
            raise ReleaseDenied('TEACHING_CHECKOUT_GIT_UNAVAILABLE') from exc
        if p.stdout.strip() != self.approved_commit:
            raise ReleaseDenied('TEACHING_CHECKOUT_NOT_PINNED')
        # HEAD alone is insufficient: a changed on-disk R5 script could simply
        # print {allowed:true}. Reject all other dirty tracked paths and any
        # untracked file except the original runtime's stable OS-lock file.
        def changed(*args: str) -> set[str]:
            try:
                result = subprocess.run(['git','-c','core.quotePath=false','-C',
                                         str(self.teaching_checkout), *args],
                                        capture_output=True,check=True,timeout=15)
                return {name.decode('utf-8') for name in result.stdout.split(b'\0') if name}
            except (UnicodeDecodeError, subprocess.TimeoutExpired, OSError,
                    subprocess.CalledProcessError) as exc:
                raise ReleaseDenied('CHECKOUT_DIRTY_STATUS_UNAVAILABLE') from exc
        tracked = changed('diff','--name-only','-z','HEAD') | changed('diff','--cached','--name-only','-z')
        if tracked - {RUNTIME, '授课权.json'}:
            raise ReleaseDenied('TEACHING_CHECKOUT_CODE_OR_SOURCES_DIRTY')
        untracked = changed('ls-files','--others','-z')
        if untracked - {RUNTIME+'.runtime-lock-v2'}:
            raise ReleaseDenied('TEACHING_CHECKOUT_UNTRACKED_FILES')
        if (Path(self.teaching_checkout)/(RUNTIME+'.recovery-lock')).exists():
            raise ReleaseDenied('LEGACY_RUNTIME_LOCK_PRESENT')

    def _control_sha(self) -> dict[str, str]:
        return {p: digest(safe_path(self.teaching_checkout, p).read_bytes()) for p in MUST_STAY}

    def _run_real_r5(self, request: ReleaseRequest) -> dict:
        self._assert_pinned_checkout()
        before = self._control_sha()
        with tempfile.TemporaryDirectory(prefix='831-publisher-r5-readonly-') as tmp:
            dest = Path(tmp) / '831'
            # Copy all approved inputs, not selective fixtures that could
            # accidentally turn a real rejection into a different result.
            shutil.copytree(self.teaching_checkout, dest, symlinks=True,
                            ignore=shutil.ignore_patterns('.git', '__pycache__', '*.pyc', '*.pyo'))
            if any(p.is_symlink() for p in dest.rglob('*')):
                raise ReleaseDenied('UNSAFE_SOURCE_SYMLINK_IN_CHECKOUT')
            if any(digest((dest / p).read_bytes()) != h for p, h in before.items()):
                raise ReleaseDenied('R5_INPUT_CHANGED_DURING_COPY')
            request_path = dest / '.temporary-831-verified-release-request.json'
            request_path.write_text(json.dumps({
                'action': 'release',
                'audience': request.audience,
                'activityId': request.activity_id,
                'stageId': request.stage_id,
                'materialId': request.material_id,
            }, ensure_ascii=False), encoding='utf-8')
            result = subprocess_json([self.python_executable, '-I', '-B',
                                       str(dest / R5_SCRIPT), '--request', str(request_path)], 120)
        if self._control_sha() != before:
            raise ReleaseDenied('R5_INPUT_CHANGED_DURING_PREFLIGHT')
        return result

    def preflight(self, request: ReleaseRequest) -> TrustedSnapshot:
        self.binding.assert_matches(request)
        result = self._run_real_r5(request)
        if result['allowed'] is not True or result['reasons']:
            raise ReleaseDenied('ACTUAL_INSTALLED_R5_DENIED')
        data = ReviewedGitSource(self.teaching_checkout, self.approved_commit, self.binding).extract(request)
        run_sha = digest(safe_path(self.teaching_checkout, RUNTIME).read_bytes())
        gate_sha = digest(safe_path(self.teaching_checkout, GATE).read_bytes())
        clock = json.loads(safe_path(self.teaching_checkout, RUNTIME).read_text(encoding='utf-8-sig'))
        authorization = clock.get('authorization', {})
        if (clock.get('formalStarted') is not True or not authorization.get('explicitFormalStart')
            or not authorization.get('grantedAfterUpgrade') or not authorization.get('sourceUserMessage')):
            raise ReleaseDenied('REAL_FORMAL_AUTHORIZATION_MISSING')
        occupied = clock.get('occupiedClock', {})
        if (not isinstance(occupied, dict) or occupied.get('closed') is True or
            occupied.get('paused') is True or not isinstance(clock.get('day'), int) or
            not 1 <= clock['day'] <= 30):
            raise ReleaseDenied('CLASSROOM_CLOCK_NOT_ACTIVE')
        authority = json.loads(safe_path(self.teaching_checkout, TEACHING_AUTHORITY).read_text(encoding='utf-8-sig'))
        if (authority.get('holder') != self.expected_teaching_holder or not authority.get('since')):
            raise ReleaseDenied('TEACHING_AUTHORITY_NOT_HELD')
        return TrustedSnapshot(
            approved_commit=self.approved_commit, runtime_sha256=run_sha,
            admission_sha256=gate_sha, material_sha256=sha256(data).hexdigest(),
            phase_id=str(clock.get('day')) + ':' + str(clock.get('occupiedClock', {}).get('continuationSession')),
        )

    def source_bytes(self, request: ReleaseRequest, snapshot: TrustedSnapshot) -> bytes:
        if snapshot.approved_commit != self.approved_commit:
            raise ReleaseDenied('RELEASE_SNAPSHOT_COMMIT_CHANGED')
        if digest(safe_path(self.teaching_checkout, RUNTIME).read_bytes()) != snapshot.runtime_sha256:
            raise ReleaseDenied('RELEASE_RUNTIME_CHANGED')
        if digest(safe_path(self.teaching_checkout, GATE).read_bytes()) != snapshot.admission_sha256:
            raise ReleaseDenied('RELEASE_ADMISSION_CHANGED')
        data = ReviewedGitSource(self.teaching_checkout, self.approved_commit, self.binding).extract(request)
        if sha256(data).hexdigest() != snapshot.material_sha256:
            raise ReleaseDenied('RELEASE_SOURCE_CHANGED')
        return data