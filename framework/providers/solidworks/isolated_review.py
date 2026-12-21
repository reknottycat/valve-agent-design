"""Run a small, read-only drawing check on a separate Windows copy via the
existing Codex desktop relay. Example and prerequisites in README.md.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import signal
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from session import Hold, safe_to_close  # noqa: E402


def transport():
    proc = subprocess.run(['codex', 'mcp', 'get', 'solidworks', '--json'],
                          check=True, capture_output=True, timeout=12)
    cfg = json.loads(proc.stdout)
    tp = cfg['transport']
    args = tp['args']
    # No eval of a shell command from a config or input file.
    if (not cfg['enabled'] or tp['command'] != '/usr/bin/ssh'
            or '-T' not in args or 'BatchMode=yes' not in args
            or not re.fullmatch(r'[A-Za-z0-9_.-]+', args[-2]) or args[-2].startswith('-')):
        raise Hold('CHECK_DESKTOP_RELAY')
    m = re.fullmatch(r'([a-zA-Z]:/[a-zA-Z0-9_./-]+/python.exe) -I -X utf8 '
                     r'[a-zA-Z]:/[a-zA-Z0-9_./-]+/solidworks-desktop/desktop.py relay', args[-1])
    if not m:
        raise Hold('CHECK_DESKTOP_RELAY')
    return ['/usr/bin/ssh', *args], m[1]


def plan(drafts, folder, local):
    if not str(folder).isprintable() or not folder.is_absolute() or '..' in folder.parts or not folder.drive.endswith(':'):
        raise Hold('COPY_FOLDER')
    items, hashes = [], {}
    if not drafts or len(drafts) > 4:
        raise Hold('BATCH_SIZE')
    for draft in drafts:
        names = draft.split('=')
        if (len(names) != 2 or not names[0].lower().endswith('.slddrw')
                or not names[1].lower().endswith('.sldprt')):
            raise Hold('ONE_PART_SHEET_ONLY')
        for n in names:
            if PureWindowsPath(n).name != n or ':' in n or not n.isprintable():
                raise Hold('BASENAME_ONLY')
            src = local / n
            if not src.is_file() or src.is_symlink():
                raise Hold('LOCAL_INPUT')
            hashes[str(folder / n)] = hashlib.sha256(src.read_bytes()).hexdigest()
        items.append(tuple(str(folder / n) for n in names))
    if len({PureWindowsPath(t[0]) for t in items}) != len(items):
        raise Hold('REPEATED_TARGET')
    return items, hashes


def reader(child, timeout=80):
    # Bound only the read of the local transport, never kill or auto-start CAD.
    def expired(*_):
        raise Hold('CLIENT_TIMEOUT')
    prior = signal.signal(signal.SIGALRM, expired)
    try:
        signal.alarm(timeout)
        line = child.stdout.readline(16 << 20)
        if not line.endswith(b'\n'):
            raise Hold('NO_COMPLETE_REPLY')
        return line.decode('utf-8').strip()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prior)


@contextlib.contextmanager
def pipe(command, receipt):
    p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        yield p
    finally:
        try:
            p.stdin.close()  # EOF tears down just this one task's relay.
        except (BrokenPipeError, OSError):
            pass
        try:
            rc = p.wait(timeout=12)
            receipt('TRANSPORT_EXIT', rc)
            if not sys.exc_info()[0] and rc:
                raise Hold('TRANSPORT_NOT_CLEAN')
        except subprocess.TimeoutExpired as exc:
            receipt('TRANSPORT_EXIT_UNCONFIRMED', p.pid)
            raise Hold('TRANSPORT_EXIT_UNCONFIRMED') from exc
        finally:
            p.stdout.close()


def send(proc, payload):
    proc.stdin.write(payload)
    proc.stdin.flush()


def rpc(proc):
    seq = 0
    def call(method, params, notify=False):
        nonlocal seq
        seq += 1
        req = dict(jsonrpc='2.0', method=method, params=params)
        if not notify:
            req['id'] = seq
        send(proc, (json.dumps(req) + '\n').encode('utf8'))
        if notify:
            return
        for _ in range(16):
            msg = json.loads(reader(proc))
            if msg.get('id') == seq and 'result' in msg and 'error' not in msg:
                return msg['result']
            if 'id' in msg:
                raise Hold('MCP_PROTOCOL')
        raise Hold('NO_MCP_RESULT')
    call('initialize', {'protocolVersion': '2024-11-05', 'capabilities': {},
                        'clientInfo': {'name': 'sw-isolated-review', 'version': '1'}})
    call('notifications/initialized', {}, notify=True)
    def tool(name, **kwargs):
        result = call('tools/call', dict(name=name, arguments=kwargs))
        text = result['content'][0]['text']
        if result.get('isError') or not text.startswith('[SUCCESS]') or 'Details: ' not in text:
            raise Hold('NO_RECEIPT_' + name)
        return json.loads(text.split('Details: ', 1)[1])
    return tool


def review(tool, check, proof, sheet, part):
    """Clean up on a failed check, but never on an unknown path or dirty state."""
    check('BEFORE')
    def docs():
        return tool('list_open_documents')['documents']
    if docs() != []:
        raise Hold('OCCUPIED')
    check('ACTIVE')
    op = tool('open_document', filepath=sheet)
    if op.get('active') is not True or PureWindowsPath(op['path']) != PureWindowsPath(sheet):
        raise Hold('WRONG_OPEN')
    def confirm():
        if not safe_to_close(docs(), sheet, references=[part]):
            raise Hold('CHANGED_OR_UNCONFIRMED_DOCUMENT')
    try:
        check('ACTIVE')
        confirm()
        for n in ('list_drawing_views', 'list_drawing_dimensions', 'get_rebuild_errors'):
            check('ACTIVE')
            r = tool(n, document=sheet)
            proof(n, r)
            if n == 'get_rebuild_errors' and (r.get('rebuild_ok') is not True
                    or r.get('error_count') != 0 or r.get('warning_count') != 0):
                raise Hold('REBUILD_DIAGNOSTIC')
            if n == 'list_drawing_views' and not r.get('views'):
                raise Hold('NO_VIEWS')
            if n == 'list_drawing_dimensions' and not r.get('dimensions'):
                raise Hold('NO_DIMENSIONS')
    finally:
        check('ACTIVE', cleanup=True)
        confirm()
        result = tool('close_document', document=sheet)
        if (result.get('closed') is not True or result.get('was_modified') is not False
                or result.get('action') != 'closed_clean'
                or PureWindowsPath(result['path']) != PureWindowsPath(sheet)):
            raise Hold('CLOSE_UNCONFIRMED')
        proof('closed_clean', result)
        check('ACTIVE', cleanup=True)
        if docs() != []:
            raise Hold('RESIDUAL_DOCUMENTS')
        proof('empty', [])
    check('CLEAN')


def guarded(proxy, interpreter, args, items, expected, log):
    """Stream only the repository's own lease reader. No credentials or CAD files."""
    payload = (HERE / 'session.py').read_bytes()
    manifest = ''.join(f'{digest}\t{path}\n' for path, digest in expected.items())
    cmd = (f'{interpreter} -I -X utf8 -B -u -c "import sys;exec(sys.stdin.buffer.read({len(payload)}))" '
           f'{args.pid} {args.job} --wait {args.wait} --files {len(expected)}')
    with pipe(proxy[:-1] + [cmd], log) as lease:
        send(lease, payload + manifest.encode('utf8'))
        def observe(want):
            text = reader(lease, 20 + args.wait)
            log(text)
            fields = text.split('\t')
            if fields[0] == 'HOLD':
                raise Hold('RESOURCE_GUARD_' + fields[-1])
            if fields[0] != want or len(fields) < 3 or fields[1] != args.job:
                raise Hold('RESOURCE_PROTOCOL')
            return fields
        observe('FIELDS')
        observe('BASE')
        def check(op, cleanup=False):
            if op != 'READY':
                send(lease, (op + '\n').encode())
            fields = observe(op)
            if fields[-1] != 'WITHIN_BUDGET' and not cleanup:
                raise Hold('RESOURCE_LIMIT')
        check('READY')
        with pipe(proxy, log) as mcp:
            tool = rpc(mcp)
            for idx, (drawing, part) in enumerate(items, 1):
                def proof(event, result):
                    with (args.out / f'{idx:02d}-{event}.txt').open('x', encoding='utf8') as f:
                        print(json.dumps(result, indent=2, ensure_ascii=False), file=f)
                    log(event, PureWindowsPath(drawing).name)
                review(tool, check, proof, drawing, part)
        send(lease, b'DONE\n')
        observe('FINAL')
        if int(observe('FINISHED')[-1]) != len(items):
            raise Hold('INCOMPLETE_COUNT')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--pid', required=True, type=int)
    ap.add_argument('--job', required=True)
    ap.add_argument('--copy', type=PureWindowsPath, required=True)
    ap.add_argument('--local', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--wait', type=int, choices=range(121), default=0, metavar='SECONDS')
    ap.add_argument('drawings', nargs='+', metavar='DRAWING=PART')
    args = ap.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', args.job) or args.pid < 1:
        raise Hold('JOB_OR_PID')
    args.out.mkdir(parents=True, exist_ok=False)
    with (args.out / 'session.tsv').open('x', encoding='utf8') as log:
        def record(*fields):
            print(*fields, sep='\t', file=log, flush=True)
        try:
            items, expected = plan(args.drawings, args.copy, args.local)
            proxy, interpreter = transport()
            for p in (Path(__file__), HERE / 'session.py'):
                record('CODE', p.name, hashlib.sha256(p.read_bytes()).hexdigest())
            for path, digest in expected.items():
                record('INPUT', PureWindowsPath(path).name, digest)
            guarded(proxy, interpreter, args, items, expected, record)
        except Exception as exc:
            record('HOLD', type(exc).__name__, str(exc) if isinstance(exc, Hold) else 'CHECK_INPUT')
            raise
        record('OBSERVED_ONLY', len(items), 'NO_TRANSFER')
    print('Document checks only. No production approval.')


if __name__ == '__main__':
    try:
        main()
    except (Hold, OSError, subprocess.SubprocessError, ValueError, KeyError) as err:
        print('HOLD', str(err) if isinstance(err, Hold) else type(err).__name__, file=sys.stderr)
        sys.exit(3)
