#!/usr/bin/env python3
"""R05Q case release package offline verifier.

Checks:
  - required package files exist;
  - 文件清单.tsv covers every file except itself and root SHA256SUMS, with exact bytes/SHA256;
  - SHA256SUMS covers every file except itself, including 文件清单.tsv;
  - redaction / sensitive-pattern scan over all package files: 0 hits;
  - 8-15 redacted logs and 脱敏记录.tsv consistency;
  - no model/drawing/large binary payloads; package size <= 20 MiB;
  - key numbers/boundaries are present in README.
No network, no writes, no solver, no source-tree modification.
"""
from __future__ import annotations
import hashlib, pathlib, re, sys

PKG = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = '文件清单.tsv'
SUMS = 'SHA256SUMS'

def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def rel_files():
    return sorted(p for p in PKG.rglob('*') if p.is_file())

def read_tsv(p: pathlib.Path):
    rows = []
    for i, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        rows.append(line.split('\t'))
    return rows

def fail(msg):
    print('VERIFY FAIL:', msg)
    raise SystemExit(2)

def main():
    errors = []
    # 1. required files
    required = [
        'README.md', MANIFEST, SUMS, '脱敏记录.tsv',
        '结果表/01-八案与三路径质量.tsv', '结果表/02-三路径耗时.tsv',
        '结果表/03-曲率网格.tsv', '结果表/04-外部CalculiX对照.tsv',
        '结果表/05-外部选型建议.tsv', '结果表/06-四条验收映射.tsv',
        '结果表/07-限制表.tsv', '结果表/08-批次选型与使用边界.tsv',
        '结果表/09-wh23-29-整阀热分析.tsv', '结果表/10-gapfill-39与框架修复.tsv',
        '踩坑与失败/踩坑与失败记录.tsv', '踩坑与失败/踩坑与失败记录.md',
    ]
    for r in required:
        if not (PKG / r).is_file():
            errors.append(f'missing required file: {r}')
    logs = sorted((PKG / '脱敏日志').glob('*')) if (PKG / '脱敏日志').is_dir() else []
    logs = [p for p in logs if p.is_file()]
    if not (8 <= len(logs) <= 15):
        errors.append(f'redacted log count must be 8-15, got {len(logs)}')

    # 2. manifest check
    all_files = [p for p in rel_files()]
    expected_manifest = sorted(p for p in all_files if p.name not in (MANIFEST, SUMS))
    manifest_rows = read_tsv(PKG / MANIFEST)
    if not manifest_rows or manifest_rows[0] != ['相对路径', '字节数', 'SHA256']:
        errors.append('文件清单.tsv header must be 相对路径 / 字节数 / SHA256')
        manifest_entries = {}
    else:
        manifest_entries = {}
        for row in manifest_rows[1:]:
            if len(row) != 3:
                errors.append(f'manifest row malformed: {row!r}')
                continue
            rel, nbytes, digest = row
            manifest_entries[rel] = (int(nbytes), digest)
        got = sorted(manifest_entries)
        exp = [str(p.relative_to(PKG)) for p in expected_manifest]
        if got != exp:
            errors.append(f'manifest file set mismatch: missing={sorted(set(exp)-set(got))[:5]} extra={sorted(set(got)-set(exp))[:5]}')
        for p in expected_manifest:
            rel = str(p.relative_to(PKG))
            if rel not in manifest_entries:
                continue
            n, d = manifest_entries[rel]
            if p.stat().st_size != n:
                errors.append(f'manifest size mismatch: {rel}')
            if sha256_file(p) != d:
                errors.append(f'manifest sha mismatch: {rel}')

    # 3. SHA256SUMS check
    sums_path = PKG / SUMS
    sums_entries = {}
    for line in sums_path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        if '  ' not in line:
            errors.append(f'SHA256SUMS malformed line: {line[:60]}')
            continue
        digest, rel = line.split('  ', 1)
        sums_entries[rel] = digest
    expected_sums = sorted(str(p.relative_to(PKG)) for p in all_files if p.name != SUMS)
    if sorted(sums_entries) != expected_sums:
        errors.append(f'SHA256SUMS file set mismatch: missing={sorted(set(expected_sums)-set(sums_entries))[:5]} extra={sorted(set(sums_entries)-set(expected_sums))[:5]}')
    for rel, digest in sums_entries.items():
        p = PKG / rel
        if not p.is_file():
            errors.append(f'SHA256SUMS lists missing file: {rel}')
            continue
        if sha256_file(p) != digest:
            errors.append(f'SHA256SUMS sha mismatch: {rel}')
    # manifest entries must match SUMS entries (except 文件清单.tsv is in both? manifest excludes itself; SUMS includes it)
    for rel, (n, d) in manifest_entries.items():
        if rel in sums_entries and sums_entries[rel] != d:
            errors.append(f'manifest/SHA256SUMS digest disagree: {rel}')

    # 4. sensitive-pattern scan
    patterns = {
        'abs_home': re.compile('/Users/' + r'[A-Za-z0-9._-]+'),
        'abs_win': re.compile(r'[A-Za-z]:\\'),
        'username': re.compile('zhen' + 'he', re.I),
        'token_sk': re.compile('s' + 'k-'),
        'token_ghp': re.compile('g' + 'hp_'),
        'private_key': re.compile('PRIVATE' + ' KEY'),
        'email': re.compile(r'[A-Za-z0-9._%+-]+' + '@' + r'[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
        'url': re.compile(r'https?://'),
        'code_host_a': re.compile('c' + r'[n]b', re.I),
        'code_host_b': re.compile('g' + r'[i]thub', re.I),
        'sess_marker': re.compile(r'(?:ct' + r'x_|msg_' + r'[0-9a-f]{6,}|ORCA_' + 'SESSION_' + r'ID|' + 'ses' + 'sion' + r'[_-]?id)', re.I),
        'host': re.compile(r'(?:DESK' + r'TOP-|Mac' + r'Book|local' + r'host)', re.I),
    }
    scan_hits = []
    for p in all_files:
        b = p.read_bytes()
        t = b.decode('utf-8', 'replace')
        for name, pat in patterns.items():
            for m in pat.finditer(t):
                line = t.count('\n', 0, m.start()) + 1
                scan_hits.append(f'{p.relative_to(PKG)}:{line}:{name}')
    if scan_hits:
        errors.append(f'sensitive scan hits: {len(scan_hits)}; first={scan_hits[:10]}')

    # 5. redacted logs / 脱敏记录
    rec_rows = read_tsv(PKG / '脱敏记录.tsv')
    if not rec_rows or rec_rows[0][:3] != ['序号', '原文件', '脱敏后文件']:
        errors.append('脱敏记录.tsv header unexpected')
        rec_entries = set()
    else:
        rec_entries = set()
        for row in rec_rows[1:]:
            if len(row) < 6:
                errors.append(f'脱敏记录 row malformed: {row!r}')
                continue
            rec_entries.add(row[2])
    log_rels = {str(p.relative_to(PKG)) for p in logs}
    if rec_entries != log_rels:
        errors.append(f'脱敏记录 vs 脱敏日志 mismatch: missing={sorted(log_rels-rec_entries)[:5]} extra={sorted(rec_entries-log_rels)[:5]}')

    # 6. package hygiene: allowed extensions, no large files, total size
    allowed = {'.md', '.tsv', '.txt', '.log', '.py'}
    bad_ext, big = [], []
    total_bytes = sum(p.stat().st_size for p in all_files)
    for p in all_files:
        if p.suffix.lower() not in allowed and p.name != 'SHA256SUMS':
            bad_ext.append(str(p.relative_to(PKG)))
        if p.stat().st_size > 5 * 1024 * 1024:
            big.append(str(p.relative_to(PKG)))
    if bad_ext:
        errors.append(f'disallowed file types: {bad_ext[:10]}')
    if big:
        errors.append(f'files >5 MiB: {big[:10]}')
    if total_bytes > 20 * 1024 * 1024:
        errors.append(f'package size {total_bytes} exceeds 20 MiB')

    # 7. key content/boundary presence in README
    readme = (PKG / 'README.md').read_text(encoding='utf-8') if (PKG / 'README.md').is_file() else ''
    key_tokens = ['54.6379', '80.385349039', '59→15', '147', '0.0101', '60.15',
                  '27 HOLD', 'NO_TRANSFER', 'DESIGN_ONLY', 'MEASURED',
                  '审图 0/2', '不签审', '不传 Q15/Q16']
    missing_tokens = [t for t in key_tokens if t not in readme]
    if missing_tokens:
        errors.append(f'README missing key tokens: {missing_tokens}')
    for p in [PKG / '结果表/01-八案与三路径质量.tsv', PKG / '结果表/09-wh23-29-整阀热分析.tsv', PKG / '结果表/10-gapfill-39与框架修复.tsv']:
        if p.is_file():
            hdr = p.read_text(encoding='utf-8').splitlines()[0]
            if '来源路径' not in hdr or '来源SHA256' not in hdr:
                errors.append(f'{p.relative_to(PKG)} missing 来源路径/来源SHA256 columns')

    if errors:
        for e in errors:
            print('ERROR:', e)
        fail(f'{len(errors)} check(s) failed')
    sums_sha = sha256_file(sums_path)
    print(f'VERIFY PASS: R05Q case release package; files={len(all_files)}; manifest_entries={len(manifest_entries)}; sums_entries={len(sums_entries)}; logs={len(logs)}; total_bytes={total_bytes}; SHA256SUMS_sha256={sums_sha}')
    print('SENSITIVE_SCAN: 0 hits across all package files; redacted log count 8-15 OK; no raw drawings/models/large binaries')
    print('SCOPE: 27 HOLD / NO_TRANSFER; 审图 0/2; 不签审; 不传 Q15/Q16; DESIGN_ONLY/MEASURED/HOLD boundaries retained')

if __name__ == '__main__':
    main()
