"""Exclusive desktop lease and resource budget for bounded SOLIDWORKS jobs.

Use inside Windows (same account for SSH and interactive jobs). The lease
accepts a handful of state transitions, never paths to delete or commands.
No COM connection, process creation, registry writes, or CAD restarts here.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
from dataclasses import astuple, dataclass, fields
from datetime import datetime, timezone
import math
from pathlib import Path, PureWindowsPath
import os
import re
import sys
import time


class Hold(RuntimeError):
    """An incomplete observation or a resource boundary, never a product result."""


@dataclass(frozen=True)
class Resources:
    pid: int
    birth: int
    desktop: int
    available_mb: int
    commit_free_mb: int
    private_mb: int
    resident_mb: int
    threads: int
    handles: int
    gdi: int | None
    user: int | None


@dataclass(frozen=True)
class Budget:
    # Project scheduling margins, not vendor requirements or design tolerances.
    available_mb: int = 6144
    commit_free_mb: int = 12288
    threads: int = 768
    handles: int = 16000
    gui_count: int = 7000
    retained_threads: int = 192
    retained_handles: int = 3000
    retained_mb: int = 2048
    retained_gui: int = 1200
    next_threads: int = 32  # pilot estimate for one more drawing, admission only


def boundaries(s: Resources, base: Resources | None = None,
               budget: Budget = Budget()) -> tuple[str, ...]:
    """Check identity and hard margins, plus growth ONLY at idle after a unit."""
    reasons = []
    for f in fields(s):
        value = getattr(s, f.name)
        if value is None and f.name in ('gdi', 'user'):
            continue  # Different logon session. Report it as unknown, never zero.
        if type(value) is not int or value < 0 or (
                not value and f.name not in ('gdi', 'user', 'available_mb', 'commit_free_mb')):
            reasons.append('MISSING_' + f.name.upper())
    if reasons:
        return tuple(reasons)
    if base is not None and astuple(base)[:3] != astuple(s)[:3]:
        reasons.append('INSTANCE_CHANGED')
    for k in ('available_mb', 'commit_free_mb'):
        if getattr(s, k) < getattr(budget, k):
            reasons.append('LOW_' + k.upper())
    for k in ('threads', 'handles'):
        if getattr(s, k) >= getattr(budget, k):
            reasons.append('HIGH_' + k.upper())
    for k in ('gdi', 'user'):
        if getattr(s, k) is not None and getattr(s, k) >= budget.gui_count:
            reasons.append('HIGH_' + k.upper())
    if base is not None:
        for key, cap in (('threads', budget.retained_threads),
                         ('handles', budget.retained_handles),
                         ('private_mb', budget.retained_mb),
                         ('gdi', budget.retained_gui), ('user', budget.retained_gui)):
            prev, curr = getattr(base, key), getattr(s, key)
            if prev is not None:
                if curr is None:
                    reasons.append('LOST_' + key.upper())
                elif curr - prev >= cap:
                    reasons.append('RETAINED_' + key.upper())
    return tuple(reasons)


def before_unit(s: Resources, base: Resources, budget: Budget = Budget()) -> tuple[str, ...]:
    limits = boundaries(s, base, budget)
    if limits:
        return limits
    threshold = min(budget.threads, base.threads + budget.retained_threads)
    return ('NEXT_THREAD_MARGIN',) if s.threads + budget.next_threads >= threshold else ()


def safe_to_close(docs, owned, preexisting=(), references=()):
    """Check an exact active target and every implicit, clean reference.

    Caller must have verified the isolated copy against a manifest, started
    from an empty workspace and obtained a fresh document list. Never close
    the references by title; let the CAD release hidden dependencies.
    """
    if preexisting not in ((), []) or not isinstance(owned, str) or not owned:
        return False
    if not isinstance(references, (tuple, list)) or not isinstance(docs, list):
        return False
    paths = set()
    target = PureWindowsPath(owned)
    for name in [owned, *references]:
        if not isinstance(name, str) or not name:
            return False
        path = PureWindowsPath(name)
        if (not path.is_absolute() or '..' in path.parts or path.parent != target.parent
                or path in paths or path.suffix.lower() not in {'.sldprt', '.sldasm', '.slddrw'}):
            return False
        paths.add(path)
    for d in docs:
        if (not isinstance(d, dict) or type(d.get('path')) is not str
                or d.get('unsaved_changes') is not False):
            return False
        path = PureWindowsPath(d['path'])
        if path not in paths or d.get('active') is not (path == target):
            return False
        paths.remove(path)
    return not paths


@contextlib.contextmanager
def exclusive(path: Path, wait: float = 0):
    """One byte, one account. OS releases the lock on exit, even on EOF/crash."""
    if not math.isfinite(wait) or not 0 <= wait <= 120:
        raise ValueError('wait range: 0..120 seconds')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b', buffering=0) as f:
        if os.name == 'nt':
            import msvcrt
            def take():
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:  # also lets the pure checks run on the development host
            import fcntl
            def take():
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        until = time.monotonic() + wait
        while True:
            try:
                take()
                break
            except OSError as e:
                if e.errno not in (11, 13, 35, 36):
                    raise
                remaining = until - time.monotonic()
                if remaining <= 0:
                    raise Hold('BUSY') from e
                time.sleep(min(.2, remaining))
        yield


def measure(pid: int) -> Resources:
    """Read the unique interactive instance. Windows Python with pywin32."""
    import ctypes as ct
    from ctypes import wintypes as w
    import win32api
    import win32process
    class Perf(ct.Structure):
        _fields_ = [('cb', w.DWORD)] + [(k, ct.c_size_t) for k in (
            'commit', 'limit', 'peak', 'physical', 'available', 'cache', 'kernel',
            'paged', 'nonpaged', 'size')] + [(k, w.DWORD) for k in (
            'handles', 'processes', 'threads')]
    class Counters(ct.Structure):
        _fields_ = [('cb', w.DWORD), ('faults', w.DWORD)] + [(key, ct.c_size_t) for key in (
            'peak_rss', 'rss', 'peak_paged', 'paged', 'peak_nonpaged', 'nonpaged',
            'pagefile', 'peak_pagefile', 'private')]
    class Task(ct.Structure):
        _fields_ = [('size', w.DWORD), ('used', w.DWORD), ('pid', w.DWORD),
                    ('heap', ct.c_size_t), ('module', w.DWORD), ('threads', w.DWORD),
                    ('ppid', w.DWORD), ('priority', w.LONG), ('flags', w.DWORD),
                    ('exe', w.WCHAR * 260)]
    k = ct.WinDLL('kernel32', use_last_error=True)
    ps = ct.WinDLL('psapi', use_last_error=True)
    ui = ct.WinDLL('user32', use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = w.HANDLE
    raw = k.CreateToolhelp32Snapshot(2, 0)
    if raw in (None, ct.c_void_p(-1).value):
        raise ct.WinError(ct.get_last_error())
    item = Task()
    item.size = ct.sizeof(item)
    found, other = [], []
    h = w.HANDLE(raw)
    try:
        more = k.Process32FirstW(h, ct.byref(item))
        while more:
            exe = item.exe.lower()
            if exe == 'sldworks.exe':
                found.append((int(item.pid), int(item.threads)))
            if exe in {'werfault.exe', 'efdswsolver.exe', 'efsolver.exe',
                       'efdsolver.exe', 'star.exe', 'femsolver.exe', 'swsolver.exe'}:
                other.append(exe)
            more = k.Process32NextW(h, ct.byref(item))
        if ct.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ct.WinError(ct.get_last_error())
    finally:
        k.CloseHandle(h)
    if len(found) != 1 or pid != found[0][0]:
        raise Hold('INSTANCE_COUNT_OR_PID')
    if other:
        raise Hold('FAULT_OR_SOLVER_PRESENT')
    desktop = w.DWORD()
    if not k.ProcessIdToSessionId(pid, ct.byref(desktop)) or not desktop.value:
        raise Hold('NO_INTERACTIVE_SESSION')
    p = Perf()
    p.cb = ct.sizeof(p)
    if not ps.GetPerformanceInfo(ct.byref(p), p.cb) or not p.size:
        raise Hold('PERFORMANCE_QUERY')
    handle = win32api.OpenProcess(0x0410, False, pid)  # query information, VM read only
    try:
        hv = w.HANDLE(int(handle))
        times = win32process.GetProcessTimes(handle)
        birth = int(times['CreationTime'].timestamp() * 1_000_000)
        m = Counters()
        m.cb = ct.sizeof(m)
        if not ps.GetProcessMemoryInfo(hv, ct.byref(m), m.cb):
            raise Hold('PROCESS_MEMORY_QUERY')
        count = w.DWORD()
        if not k.GetProcessHandleCount(hv, ct.byref(count)):
            raise Hold('HANDLE_QUERY')
        def gui(kind):
            ct.set_last_error(0)
            val = ui.GetGuiResources(hv, kind)
            return int(val) if val else None
        return Resources(pid, birth, desktop.value,
                         p.available*p.size//2**20, (p.limit-p.commit)*p.size//2**20,
                         m.private//2**20, m.rss//2**20,
                         found[0][1], count.value, gui(0), gui(1))
    finally:
        handle.Close()


def check_command(line):
    if line not in ('BEFORE', 'ACTIVE', 'CLEAN', 'DONE', 'ABORT'):
        raise Hold('UNEXPECTED_COMMAND')
    return line


def read_manifest(count, reader):
    if not (0 <= count <= 8):
        raise Hold('MANIFEST_SIZE')
    expected = {}
    for _ in range(count):
        row = reader.readline(16384)
        if not row.endswith('\n'):
            raise Hold('MANIFEST_TRUNCATED')
        digest, key = row.rstrip('\r\n').split('\t', 1)
        file = Path(key)
        if (not re.fullmatch('[0-9a-f]{64}', digest) or not file.is_absolute()
                or '..' in file.parts or file in expected or file.suffix.lower() not in {
                '.slddrw', '.sldprt'}):
            raise Hold('MANIFEST_ENTRY')
        expected[file] = digest
    def verify():
        for file, digest in expected.items():
            if file.is_symlink() or not file.is_file():
                raise Hold('COPY_MISSING')
            with file.open('rb') as stream:
                got = hashlib.file_digest(stream, 'sha256').hexdigest()
            if got != digest:
                raise Hold('COPY_MISMATCH')
    return verify


def baseline(root: Path, current: Resources) -> Resources:
    """One observation per CAD lifetime, independent of project folders."""
    if boundaries(current):
        raise Hold(','.join(boundaries(current)))
    root = root / 'baselines'
    root.mkdir(exist_ok=True)
    path = root / f'{current.pid}-{current.birth}-{current.desktop}.tsv'
    if not path.exists():
        with path.open('x', encoding='ascii', newline='') as stream:
            stream.write('\t'.join('NA' if v is None else str(v) for v in astuple(current))+'\n')
    try:
        vals = path.read_text(encoding='ascii').strip().split('\t')
        base = Resources(*(None if x == 'NA' else int(x) for x in vals))
    except (TypeError, ValueError) as err:
        raise Hold('INVALID_BASELINE') from err
    if boundaries(base) or astuple(base)[:3] != astuple(current)[:3]:
        raise Hold('INVALID_BASELINE')
    return base


def supervise(pid, job, wait=0, *, probe=measure, commands=None, out=None, root=None,
              verify=lambda: None):
    """BEFORE → ACTIVE* → CLEAN per unit. Only DONE after CLEAN is complete."""
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,64}', job) or type(pid) is not int or pid <= 0:
        raise Hold('INVALID_JOB')
    if root is None:
        root = Path(os.environ['LOCALAPPDATA'])/'Codex'/'engineering-sessions'
    if out is None:
        out = sys.stdout
    def log(tag, *data):
        print(tag, job, datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
              *('NA' if x is None else x for x in data), sep='\t', file=out, flush=True)
    with exclusive(root/'solidworks.lock', wait):
        log('FIELDS', *(q.name for q in fields(Resources)))
        initial = probe(pid)
        if initial.pid != pid:
            raise Hold('INSTANCE_CHANGED')
        base = baseline(root, initial)
        log('BASE', *astuple(base))
        active, count, draining = False, 0, False
        def sample(tag, s, idle):
            reasons = (before_unit(s, base) if tag == 'BEFORE'
                       else boundaries(s, base if idle else None))
            if s.pid != pid or (s.pid, s.birth, s.desktop) != (base.pid, base.birth, base.desktop):
                reasons += ('INSTANCE_CHANGED',)
            if tag == 'ACTIVE' and draining and not reasons:
                reasons = ('DRAIN_ONLY',)
            log(tag, *astuple(s), ','.join(reasons) or 'WITHIN_BUDGET')
            if reasons and tag == 'ACTIVE' and 'INSTANCE_CHANGED' not in reasons:
                # Retain exclusivity for safe closure. No further productive step.
                return True
            if reasons:
                raise Hold(','.join(reasons))
            return False
        verify()
        sample('READY', initial, True)
        for text in (sys.stdin if commands is None else commands):
            op = check_command(text.rstrip('\r\n'))
            if op == 'ABORT':
                raise Hold('CLIENT_ABORT')
            if op == 'DONE' and not active and count:
                verify()
                sample('FINAL', probe(pid), True)
                log('FINISHED', count)
                return
            if op == 'BEFORE' and not active and count >= 4:
                raise Hold('BATCH_SIZE')
            if op == 'BEFORE' and not active:
                verify()
                sample(op, probe(pid), True)
                active = True
            elif op == 'ACTIVE' and active:
                draining = sample(op, probe(pid), False) or draining
            elif op == 'CLEAN' and active:
                verify()
                sample(op, probe(pid), True)
                if draining:
                    raise Hold('RESOURCE_PAUSE')
                active = False
                count += 1
            else:
                raise Hold('INCOMPLETE_OR_INTERLEAVED_UNIT')
        raise Hold('CLIENT_EOF')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pid', type=int)
    parser.add_argument('job')
    parser.add_argument('--wait', type=float, default=0)
    parser.add_argument('--files', type=int, default=0)
    args = parser.parse_args()
    try:
        supervise(args.pid, args.job, args.wait, verify=read_manifest(args.files, sys.stdin))
    except (Hold, OSError, KeyError, ImportError, ValueError) as err:
        print('HOLD', type(err).__name__, str(err) if isinstance(err, Hold) else 'UNAVAILABLE',
              sep='\t', flush=True)
        sys.exit(3)
