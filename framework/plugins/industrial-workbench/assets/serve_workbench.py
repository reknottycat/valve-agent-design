#!/usr/bin/env python3
"""Read-only local cockpit; no command or mutation endpoint."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import hashlib
import threading
import tempfile
import time
from pathlib import Path
import subprocess
import sys

MAX_SNAPSHOT = 8 * 1024 * 1024

def serve(args):
    asset = Path(__file__).with_name("workbench.html")
    if not asset.is_file():
        raise SystemExit("Workbench HTML missing")
    adapter = Path(args.adapter).resolve(strict=True)
    if adapter.name != "workbench_projection.py" or not adapter.is_file():
        raise SystemExit("Use the existing project workbench_projection.py")
    cmd = [sys.executable, "-B", str(adapter), "--db",
           str(Path(args.db).resolve(strict=True)), "--project", args.project]
    ledger_paths = [Path(args.db).resolve(strict=True)]
    for key in ("env_db", "knowledge_db"):
        value = getattr(args, key)
        if value:
            resolved = Path(value).resolve(strict=True)
            ledger_paths.append(resolved)
            cmd.extend(["--" + key.replace("_", "-"), str(resolved)])
    if any((args.config_dir, args.config_product, args.config_id, args.config_evidence_root, args.standard_bindings, args.enable_pdf_preview)):
        if not all((args.config_dir, args.config_product, args.config_id)):
            raise SystemExit("Select config-dir, config-product and config-id together")
        folder = Path(args.config_dir).resolve(strict=True)
        cmd.extend(["--config-dir", str(folder), "--config-product", args.config_product,
                    "--config-id", args.config_id])
        ledger_paths.extend([folder / "configuration-graph.json", folder / "configuration-plan.tsv"])
        for key in ("config_evidence_root", "standard_bindings"):
            value = getattr(args, key)
            if value:
                resolved = Path(value).resolve(strict=True)
                cmd.extend(["--" + key.replace("_", "-"), str(resolved)])
                if key == "standard_bindings":
                    ledger_paths.append(resolved)
    if args.enable_pdf_preview:
        cmd.append("--enable-pdf-preview")
        sys.path.insert(0, str(adapter.parent))
        from workbench_parts import read_pdf_preview
    if args.offline:
        cmd.append("--offline")
    projection_lock = threading.Lock()
    def snapshot():
        if not projection_lock.acquire(timeout=2):
            raise TimeoutError("projection busy")
        try:
            # One subprocess at a time; don't accumulate unlimited stdout in RAM.
            # The temporary spool is removed even on timeout/failure.
            with tempfile.TemporaryFile() as output:
                subprocess.run(cmd, stdout=output, stderr=subprocess.DEVNULL,
                               timeout=15, check=True)
                if output.tell() > MAX_SNAPSHOT:
                    raise ValueError("snapshot too large")
                output.seek(0)
                body = output.read(MAX_SNAPSHOT + 1)
            data = json.loads(body)
            if data.get("schema") != "workbench-snapshot/1":
                raise ValueError("schema mismatch")
            return body
        finally:
            projection_lock.release()
    # Fail before listening if the selected data is not readable.
    try:
        snapshot()
    except (OSError, ValueError, subprocess.SubprocessError):
        raise SystemExit("Snapshot unavailable: verify approved ledger paths/project/schema")
    # Local SQLite change bridge. Not a native Codex/Orca event subscription.
    # Watch only the explicitly selected DBs and WAL sidecars. A bounded periodic
    # reread covers filesystem granularity/atomic replacement. Never launch jobs.
    event_slots = threading.BoundedSemaphore(4)
    def signature():
        values = []
        for path in ledger_paths:
            for candidate in (path, Path(str(path) + "-wal")):
                try:
                    stat = candidate.stat()
                    values.append((stat.st_ino, stat.st_mtime_ns, stat.st_size))
                except OSError:
                    values.append(None)
        return tuple(values)
    def fingerprint(body):
        data = json.loads(body)
        data.pop("generated_at", None)
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def respond(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)
        def event_stream(self):
            if not event_slots.acquire(blocking=False):
                self.respond(503, "text/plain", b"Too many event connections")
                return
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.connection.settimeout(8)
                prior_signature, prior_hash = None, None
                last_read, heartbeat = 0.0, time.monotonic()
                unavailable = False
                def emit(kind, payload):
                    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                    self.wfile.write(("event: "+kind+"\ndata: "+data+"\n\n").encode())
                    self.wfile.flush()
                while True:
                    now = time.monotonic()
                    sig = signature()
                    if sig != prior_signature or now - last_read >= 15:
                        prior_signature, last_read = sig, now
                        try:
                            body = snapshot()
                            current_hash = fingerprint(body)
                            if current_hash != prior_hash or unavailable:
                                emit("snapshot", json.loads(body))
                                prior_hash, unavailable = current_hash, False
                        except (OSError, ValueError, subprocess.SubprocessError):
                            if not unavailable:
                                emit("unavailable", {"error": "SNAPSHOT_UNAVAILABLE"})
                                unavailable = True
                    if now - heartbeat >= 10:
                        self.wfile.write(b": heartbeat\n\n")
                        self.wfile.flush()
                        heartbeat = now
                    time.sleep(0.75)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                pass
            finally:
                event_slots.release()
        def do_GET(self):
            if self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}"}:
                self.respond(403, "text/plain", b"Local access only")
                return
            if self.path == "/":
                self.respond(200, "text/html; charset=utf-8", asset.read_bytes())
            elif self.path == "/events":
                self.event_stream()
            elif args.enable_pdf_preview and re.fullmatch(r"/parts-preview/[a-f0-9]{64}", self.path):
                try:
                    body = read_pdf_preview(args.config_dir, args.config_product, args.config_id,
                                            self.path.rsplit("/", 1)[-1],
                                            evidence_root=args.config_evidence_root,
                                            bindings_path=args.standard_bindings,
                                            ledger_snapshot=json.loads(snapshot()))
                    self.respond(200, "application/pdf", body)
                except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                    self.respond(404, "text/plain", b"Preview unavailable or stale")
            elif self.path == "/snapshot.json":
                try:
                    self.respond(200, "application/json; charset=utf-8", snapshot())
                except (OSError, ValueError, subprocess.SubprocessError):
                    self.respond(503, "application/json", b'{"error":"SNAPSHOT_UNAVAILABLE"}')
            else:
                self.respond(404, "text/plain", b"Not found")
        def do_POST(self):
            self.respond(405, "text/plain", b"Read only")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True, help="Trusted project projection script")
    parser.add_argument("--db", required=True, help="Existing controlled task ledger")
    parser.add_argument("--project", required=True)
    parser.add_argument("--env-db")
    parser.add_argument("--knowledge-db")
    parser.add_argument("--config-dir")
    parser.add_argument("--config-product")
    parser.add_argument("--config-id")
    parser.add_argument("--config-evidence-root")
    parser.add_argument("--standard-bindings")
    parser.add_argument("--enable-pdf-preview", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--port", type=int, default=0, help="Loopback port, 0 selects a free port")
    serve(parser.parse_args())
if __name__ == "__main__":
    main()
