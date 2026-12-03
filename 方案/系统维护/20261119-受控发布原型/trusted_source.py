"""Independent fail-closed source resolver for the 831 controlled release adapter.

This is transport plumbing, not an additional curriculum rule or review system.
Source bindings must be deployed by a trusted administrator outside any
Codex-editable checkout, and independently reviewed against the R5 registry.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from release_adapter import ReleaseDenied, ReleaseRequest

HEX40 = re.compile(r'^[0-9a-f]{40}$')
HEX64 = re.compile(r'^[0-9a-f]{64}$')


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_path(root: Path, relative: str) -> Path:
    """Reject path traversal, absolute paths, and symlinks in all components."""
    if not isinstance(relative, str) or not relative or '\\' in relative or '\x00' in relative:
        raise ReleaseDenied('UNSAFE_SOURCE_PATH')
    p = PurePosixPath(relative)
    if p.is_absolute() or any(s in ('', '.', '..') for s in relative.split('/')) or ':' in relative:
        raise ReleaseDenied('UNSAFE_SOURCE_PATH')
    if any(s.startswith('-') for s in p.parts):
        raise ReleaseDenied('UNSAFE_SOURCE_PATH')
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ReleaseDenied('UNTRUSTED_SOURCE_ROOT')
    item = root
    for segment in p.parts:
        item = item / segment
        if item.is_symlink():
            raise ReleaseDenied('SYMLINKED_SOURCE_FORBIDDEN')
    if not item.is_file():
        raise ReleaseDenied('SOURCE_FILE_MISSING')
    if not item.resolve().is_relative_to(root.resolve()):
        raise ReleaseDenied('UNSAFE_SOURCE_PATH')
    return item


@dataclass(frozen=True)
class SourceBinding:
    activity_id: str
    stage_id: str
    material_id: str
    audience: str
    relative_path: str
    json_pointer: str
    # Derived from independent source review, not supplied by a Codex draft.
    reviewed_file_sha256: str

    @classmethod
    def from_dict(cls, o: dict) -> 'SourceBinding':
        if not isinstance(o, dict) or set(o) != set(cls.__dataclass_fields__):
            raise ReleaseDenied('SOURCE_BINDING_SCHEMA_INVALID')
        if any(not isinstance(v, str) or not v for v in o.values()):
            raise ReleaseDenied('SOURCE_BINDING_FIELD_INVALID')
        if not HEX64.fullmatch(o['reviewed_file_sha256']):
            raise ReleaseDenied('SOURCE_BINDING_SHA_INVALID')
        if o['audience'] != 'student' or not o['json_pointer'].startswith('/'):
            raise ReleaseDenied('SOURCE_BINDING_AUDIENCE_OR_POINTER_INVALID')
        return cls(**o)

    def assert_matches(self, req: ReleaseRequest) -> None:
        if (req.activity_id, req.stage_id, req.material_id, req.audience) != (
            self.activity_id, self.stage_id, self.material_id, self.audience
        ):
            raise ReleaseDenied('SOURCE_BINDING_NOT_FOR_REQUEST')


def read_exact_json_string(data: bytes, pointer: str) -> bytes:
    """RFC 6901 JSON Pointer resolving to precisely one student-visible string.

    Never serialize an object/array, never concatenate fields, and never apply a
    Markdown transformation. Independent A-K review is mandatory for this leaf.
    """
    if not pointer.startswith('/') or len(pointer) > 512:
        raise ReleaseDenied('SOURCE_POINTER_INVALID')
    try:
        node: Any = json.loads(data.decode('utf-8-sig'))
        for raw in pointer[1:].split('/'):
            if re.search(r'~(?![01])', raw):
                raise ValueError('invalid escape')
            key = raw.replace('~1', '/').replace('~0', '~')
            if isinstance(node, dict):
                node = node[key]
            elif isinstance(node, list):
                if key != '0' and key.startswith('0') or not key.isdigit():
                    raise ValueError('invalid array index')
                node = node[int(key)]
            else:
                raise ValueError('not a container')
    except (UnicodeDecodeError, json.JSONDecodeError, IndexError, KeyError, ValueError, TypeError) as exc:
        raise ReleaseDenied('SOURCE_POINTER_NOT_RESOLVED') from exc
    if not isinstance(node, str) or not node:
        raise ReleaseDenied('SOURCE_POINTER_NOT_STRING')
    return node.encode('utf-8')


class ReviewedGitSource:
    """Resolve byte-for-byte from a pinned Git commit, plus live R5 hash list."""

    def __init__(self, root: Path, pinned_commit: str, binding: SourceBinding):
        self.root = Path(root)
        if not isinstance(pinned_commit, str) or not HEX40.fullmatch(pinned_commit):
            raise ReleaseDenied('APPROVED_COMMIT_MUST_BE_FULL_SHA')
        self.pinned_commit = pinned_commit
        self.binding = binding

    def _git_blob(self, relative: str) -> bytes:
        # -C and git show in a dedicated trusted checkout; no shell execution.
        # Git subprocess ignores repository user-specific config options not used
        # for checkout and must run in an OS-isolated trust boundary.
        try:
            p = subprocess.run(
                ['git', '-C', str(self.root), 'show', f'{self.pinned_commit}:{relative}'],
                capture_output=True, check=True, timeout=20,
                env={**os.environ, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_NO_REPLACE_OBJECTS': '1'},
            )
        except (subprocess.CalledProcessError, TimeoutError, FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise ReleaseDenied('PINNED_GIT_OBJECT_UNAVAILABLE') from exc
        return p.stdout

    def extract(self, req: ReleaseRequest) -> bytes:
        self.binding.assert_matches(req)
        src = safe_path(self.root, self.binding.relative_path)
        gate_path = safe_path(self.root, '方案/课堂执行/R5当前升级准入.json')
        try:
            gate = json.loads(gate_path.read_text(encoding='utf-8-sig'))
            expected = gate['approvedSourceHashes'][self.binding.relative_path]
        except (ValueError, KeyError, TypeError) as exc:
            raise ReleaseDenied('SOURCE_NOT_IN_CURRENT_R5_APPROVAL') from exc
        data = src.read_bytes()
        if (not isinstance(expected, str) or not HEX64.fullmatch(expected) or
            digest(data) != expected or expected != self.binding.reviewed_file_sha256):
            raise ReleaseDenied('APPROVED_SOURCE_HASH_MISMATCH')
        if self._git_blob(self.binding.relative_path) != data:
            raise ReleaseDenied('PINNED_COMMIT_SOURCE_DIFFERS')
        result = read_exact_json_string(data, self.binding.json_pointer)
        if result != req.payload:
            raise ReleaseDenied('ACTUAL_STUDENT_TEXT_MISMATCH')
        return result