"""Offline tests for the read-only drawing register. Synthetic graphs are fixtures, not CAD."""
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import drawing_register as dr

WORKSPACE = Path(__file__).resolve().parents[5]
GRAPH = WORKSPACE / "outputs/r05q-config-20261223/当前/configuration-graph.json"
PAGE_PROOF = WORKSPACE / "outputs/r05q-config-20261223/当前/页证.tsv"
CLI = TOOLS / "drawing_register.py"


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def evidence(name, *, sha256=None, path=None, include_sha=True):
    node = {
        "id": f"ev:{name}",
        "kind": "Evidence",
        "config": "",
        "status": "CONFIRMED",
        "depends": [],
        "path": f"fixture/{name}" if path is None else path,
        "locator": "fixture",
    }
    if include_sha:
        node["sha256"] = sha(name) if sha256 is None else sha256
    return node


def drawing_files(drawing, revision):
    return [evidence(f"native:{drawing}:{revision}"),
            evidence(f"pdf:{drawing}:{revision}")]


def link(node_id, drawing, revision, *, view="工程图视图1", config="J", state="trial",
         target="P1", model=None, native=None, pdf=None, refs=(), uses=(), status="CONFIRMED"):
    return {
        "id": node_id,
        "kind": "DrawingLink",
        "config": config,
        "evidence": [],
        "status": status,
        "depends": [],
        "target": target,
        "state": state,
        "model_sha256": sha(f"model:{drawing}") if model is None else model,
        "drawing": drawing,
        "revision": revision,
        "native": f"ev:native:{drawing}:{revision}" if native is None else native,
        "pdf": f"ev:pdf:{drawing}:{revision}" if pdf is None else pdf,
        "view": view,
        "references": [{"drawing": d, "revision": r} for d, r in refs],
        "uses": list(uses),
    }


def graph_of(*nodes):
    return {"version": 1, "revision": "TEST-1", "nodes": list(nodes)}


def codes(register):
    return {issue["code"] for issue in register["issues"]}


def get_drawing(register, drawing):
    return next(d for d in register["drawings"] if d["drawing"] == drawing)


def write_history(path, rows, header=None):
    columns = header or dr.HISTORY_FIELDS
    lines = ["\t".join(columns)]
    lines.extend("\t".join(row) for row in rows)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@unittest.skipUnless(GRAPH.is_file(), "private R05Q configuration graph is not distributed in the public repository")
class RealGraph(unittest.TestCase):
    def test_real_graph_register_and_two_stale_references(self):
        graph, graph_sha = dr.load_graph(GRAPH)
        raw_links = [n for n in graph["nodes"] if n.get("kind") == "DrawingLink"]
        self.assertEqual(len(raw_links), 26)
        self.assertEqual(len({n["drawing"] for n in raw_links}), 10)
        self.assertEqual(sum(len(n["references"]) for n in raw_links), 9)
        register = dr.register_from_path(GRAPH, root=WORKSPACE)

        self.assertEqual(register["source"]["graph_revision"], "R05Q-FIT23-DRAW")
        self.assertEqual(register["source"]["graph_sha256"], graph_sha)
        self.assertEqual(register["source"]["nodes"], 140)
        self.assertEqual(register["source"]["drawing_links"], 26)
        self.assertEqual(register["source"]["drawings"], 10)
        self.assertEqual(register["summary"], {
            "drawings": 10, "records": 26, "references": 9, "ok_references": 7,
            "stale_references": 2, "dangling_references": 0, "unknown_references": 0,
            "issues": 2, "blocking": True,
        })
        self.assertTrue(register["blocking"])
        self.assertEqual({i["code"] for i in register["issues"]}, {"STALE_REFERENCE"})
        stale = {i["node"]: i for i in register["issues"]}
        self.assertEqual(set(stale), {"view:B01_Z_N02:1", "view:S03-U_N01:1"})
        for node, issue in stale.items():
            self.assertEqual(issue["detail"], "references B01 N01; current N02")
        self.assertEqual(stale["view:B01_Z_N02:1"]["drawing"], "B01_Z")
        self.assertEqual(stale["view:B01_Z_N02:1"]["revision"], "N02")
        self.assertEqual(stale["view:S03-U_N01:1"]["drawing"], "S03-U")
        self.assertEqual(stale["view:S03-U_N01:1"]["revision"], "N01")

        by_id = {record["id"]: record for record in register["records"]}
        self.assertEqual(len(by_id), len(raw_links))
        evidence_nodes = {n["id"]: n for n in graph["nodes"] if n["kind"] == "Evidence"}
        for raw in raw_links:
            record = by_id[raw["id"]]
            for field in ("drawing", "revision", "view", "config", "state", "target",
                          "model_sha256", "native", "pdf", "uses", "evidence", "status"):
                self.assertEqual(record[field], raw[field], (raw["id"], field))
            self.assertEqual(record["references"], raw["references"])
            self.assertEqual(record["native_sha256"], evidence_nodes[raw["native"]]["sha256"])
            self.assertEqual(record["pdf_sha256"], evidence_nodes[raw["pdf"]]["sha256"])

        expected_current = {
            "B01": "N02", "B01_Z": "N02", "F07": "N01", "MJ": "N01", "P10": "N03",
            "S02": "N02", "S02-K": "N01", "S02-X": "N01", "S03": "N02", "S03-U": "N01",
        }
        self.assertEqual({d["drawing"]: d["current_revision"] for d in register["drawings"]},
                         expected_current)
        for drawing in register["drawings"]:
            self.assertEqual(drawing["history"]["state"], "UNKNOWN")
            self.assertEqual(drawing["history"]["order"], [])
        self.assertEqual(sum(len(d["views"]) for d in register["drawings"]), 26)

        b01 = get_drawing(register, "B01")
        self.assertEqual(b01["configurations"], ["J"])
        self.assertEqual(b01["states"], ["trial"])
        self.assertEqual(b01["targets"], ["B01"])
        self.assertEqual(b01["native_sha256"],
                         "b4eb1a29842ae9d875db0f5cd31fbf1fb6dd7360f4035e3f0e475466d088242a")
        self.assertEqual(b01["pdf_sha256"],
                         "972f567245c1850c4abcd65a35830ce771174de7ff06046b3c46aa83cfeee796")
        self.assertEqual(b01["model_sha256"],
                         ["3e854396ae73b8e69927e70e389bb7ed02ff0c64d1bbb0dd1c3b28d3185e0fbd"])
        self.assertEqual({r["view"] for r in b01["views"]}, {"工程图视图1", "剖面视图 A-A"})
        self.assertEqual(len(b01["inbound"]), 2)
        self.assertEqual({e["status"] for e in b01["inbound"]}, {"STALE"})
        self.assertEqual({(e["source_drawing"], e["source_view"]) for e in b01["inbound"]},
                         {("B01_Z", "工程图视图1"), ("S03-U", "工程图视图1")})
        self.assertEqual(b01["status"], "BLOCKED")
        self.assertEqual(b01["issues"], [])

        s03u = get_drawing(register, "S03-U")
        self.assertEqual(s03u["revisions"], ["N01"])
        self.assertEqual(s03u["configurations"], ["B60", "J"])
        self.assertEqual(s03u["targets"], ["METAL_J", "S03"])
        self.assertEqual(len(s03u["views"]), 3)
        self.assertEqual(len(s03u["outbound"]), 6)
        self.assertEqual(sorted(e["status"] for e in s03u["outbound"]),
                         ["OK", "OK", "OK", "OK", "OK", "STALE"])
        self.assertEqual(s03u["status"], "BLOCKED")

        p10_view1 = next(r for r in register["records"]
                         if r["id"] == "view:P10_N03:1")
        self.assertEqual(len(p10_view1["uses"]), 3)
        self.assertEqual(p10_view1["uses"][0]["parameter"], "dim:clearance_hole:nominal")
        self.assertEqual(p10_view1["uses"][0]["value"], "13.5000")

        page_proof = {}
        with PAGE_PROOF.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                page_proof[row["图号"]] = row
        for drawing in register["drawings"]:
            key = f"{drawing['drawing']}_{drawing['current_revision']}"
            self.assertIn(key, page_proof)
            self.assertEqual(drawing["native_sha256"], page_proof[key]["SLDDRW_SHA256"])
            self.assertEqual(drawing["pdf_sha256"], page_proof[key]["PDF_SHA256"])

    def test_real_graph_cli_export_and_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "register"
            run = subprocess.run(
                [sys.executable, "-B", str(CLI), str(GRAPH), str(out), "--root", "."],
                capture_output=True, text=True, cwd=WORKSPACE,
            )
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertIn("drawings=10 records=26 references=9 ok=7 stale=2", run.stdout)
            self.assertIn("view:B01_Z_N02:1", run.stdout)
            self.assertIn("view:S03-U_N01:1", run.stdout)
            for name in ("register.tsv", "records.tsv", "issues.tsv", "register.json"):
                self.assertTrue((out / name).is_file(), name)

            with (out / "register.tsv").open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream, delimiter="\t")
                self.assertEqual(tuple(reader.fieldnames), dr.REGISTER_FIELDS)
                rows = list(reader)
            self.assertEqual(len(rows), 10)
            by_drawing = {row["drawing"]: row for row in rows}
            self.assertEqual(by_drawing["B01"]["current_revision"], "N02")
            self.assertEqual(by_drawing["B01"]["history"], "UNKNOWN")
            self.assertEqual(by_drawing["B01"]["status"], "BLOCKED")
            self.assertIn("B01_Z(J)/工程图视图1@N02->N01[STALE]", by_drawing["B01"]["inbound"])
            self.assertEqual(by_drawing["B01_Z"]["outbound"], "B01@N01[STALE]")
            self.assertEqual(by_drawing["S03"]["status"], "OK")

            with (out / "records.tsv").open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream, delimiter="\t")
                self.assertEqual(tuple(reader.fieldnames), dr.RECORD_FIELDS)
                record_rows = list(reader)
            self.assertEqual(len(record_rows), 26)
            b01z_view1 = next(r for r in record_rows if r["id"] == "view:B01_Z_N02:1")
            self.assertEqual(b01z_view1["references"], "B01@N01")
            self.assertEqual(b01z_view1["reference_checks"], "B01@N01[STALE]")
            p10_view1 = next(r for r in record_rows if r["id"] == "view:P10_N03:1")
            self.assertIn("dim:clearance_hole:nominal|trial|mm|圆柱孔|13.5000", p10_view1["uses"])

            with (out / "issues.tsv").open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream, delimiter="\t")
                self.assertEqual(tuple(reader.fieldnames), dr.ISSUE_FIELDS)
                issue_rows = list(reader)
            self.assertEqual(len(issue_rows), 2)
            self.assertEqual({r["node"] for r in issue_rows},
                             {"view:B01_Z_N02:1", "view:S03-U_N01:1"})
            data = json.loads((out / "register.json").read_text(encoding="utf-8"))
            self.assertTrue(data["blocking"])
            self.assertEqual(data["summary"], dr.build_register(
                dr.load_graph(GRAPH)[0], root=WORKSPACE)["summary"])
            self.assertIn("NO_TRANSFER", data["note"])

            again = subprocess.run(
                [sys.executable, "-B", str(CLI), str(GRAPH), str(out)],
                capture_output=True, text=True, cwd=WORKSPACE,
            )
            self.assertEqual(again.returncode, 2)
            self.assertIn("DRAWING_REGISTER_ERROR", again.stderr)

        check = subprocess.run(
            [sys.executable, "-B", str(CLI), "--check", str(GRAPH)],
            capture_output=True, text=True, cwd=WORKSPACE,
        )
        self.assertEqual(check.returncode, 2, check.stderr)
        self.assertIn("stale=2", check.stdout)
        self.assertEqual(check.stdout.count("STALE_REFERENCE"), 2)

        query = subprocess.run(
            [sys.executable, "-B", str(CLI), "--drawing", "B01", str(GRAPH)],
            capture_output=True, text=True, cwd=WORKSPACE,
        )
        self.assertEqual(query.returncode, 0, query.stderr)
        for text in ("current_revision: N02", "history: UNKNOWN",
                     "工程图视图1", "剖面视图 A-A", "B01_Z(J)", "S03-U(J)", "status: BLOCKED"):
            self.assertIn(text, query.stdout)

        unknown = subprocess.run(
            [sys.executable, "-B", str(CLI), "--drawing", "NOPE", str(GRAPH)],
            capture_output=True, text=True, cwd=WORKSPACE,
        )
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("UNKNOWN_DRAWING", unknown.stderr)

        as_json = subprocess.run(
            [sys.executable, "-B", str(CLI), "--drawing", "MJ", "--json", str(GRAPH)],
            capture_output=True, text=True, cwd=WORKSPACE,
        )
        self.assertEqual(as_json.returncode, 0, as_json.stderr)
        payload = json.loads(as_json.stdout)
        self.assertEqual(payload["current_revision"], "N01")
        self.assertEqual(payload["configurations"], ["B60", "J"])


class Synthetic(unittest.TestCase):
    def test_positive_all_references_current_passes(self):
        graph = graph_of(
            *drawing_files("A", "N01"), *drawing_files("B", "N01"),
            link("view:A_N01:1", "A", "N01", view="工程图视图1"),
            link("view:A_N01:2", "A", "N01", view="剖面视图 A-A"),
            link("view:B_N01:1", "B", "N01", refs=[("A", "N01")]),
        )
        register = dr.build_register(graph)
        self.assertFalse(register["blocking"])
        self.assertEqual(register["issues"], [])
        self.assertEqual(register["summary"], {
            "drawings": 2, "records": 3, "references": 1, "ok_references": 1,
            "stale_references": 0, "dangling_references": 0, "unknown_references": 0,
            "issues": 0, "blocking": False,
        })
        a, b = get_drawing(register, "A"), get_drawing(register, "B")
        self.assertEqual(a["current_revision"], "N01")
        self.assertEqual(a["history"], {"state": "UNKNOWN", "order": [], "edges": [], "evidence": []})
        self.assertEqual(a["native_sha256"], sha("native:A:N01"))
        self.assertEqual(a["pdf_sha256"], sha("pdf:A:N01"))
        self.assertEqual(a["model_sha256"], [sha("model:A")])
        self.assertEqual(a["status"], "OK")
        self.assertEqual(len(a["views"]), 2)
        self.assertEqual(len(a["inbound"]), 1)
        self.assertEqual(a["inbound"][0]["status"], "OK")
        self.assertEqual(b["outbound"][0]["status"], "OK")
        self.assertEqual(b["outbound"][0]["expected_revision"], "N01")

        with tempfile.TemporaryDirectory() as tmp:
            out = dr.write_register(register, Path(tmp) / "out")
            with (out / "register.tsv").open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["drawing"], "A")
            self.assertEqual(rows[0]["status"], "OK")
            self.assertEqual(rows[0]["history"], "UNKNOWN")
            with (out / "issues.tsv").open(encoding="utf-8", newline="") as stream:
                self.assertEqual(list(csv.DictReader(stream, delimiter="\t")), [])
            with (out / "records.tsv").open(encoding="utf-8", newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream, delimiter="\t"))), 3)

            path = Path(tmp) / "graph.json"
            path.write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
            check = subprocess.run(
                [sys.executable, "-B", str(CLI), "--check", str(path)],
                capture_output=True, text=True,
            )
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertIn("blocking=NO", check.stdout)
            export = subprocess.run(
                [sys.executable, "-B", str(CLI), str(path), str(Path(tmp) / "cli-out")],
                capture_output=True, text=True,
            )
            self.assertEqual(export.returncode, 0, export.stderr)
            self.assertTrue((Path(tmp) / "cli-out" / "register.json").is_file())

    def test_negative_stale_and_unknown_revision_are_blocked(self):
        graph = graph_of(
            *drawing_files("A", "N02"), *drawing_files("B", "N01"), *drawing_files("C", "N01"),
            link("view:A_N02:1", "A", "N02"),
            link("view:B_N01:1", "B", "N01", refs=[("A", "N01")]),
            link("view:C_N01:1", "C", "N01", refs=[("A", "N99")]),
        )
        register = dr.build_register(graph)
        self.assertTrue(register["blocking"])
        self.assertEqual(codes(register), {"STALE_REFERENCE"})
        stale = {i["node"]: i["detail"] for i in register["issues"]}
        self.assertEqual(stale["view:B_N01:1"], "references A N01; current N02")
        self.assertEqual(stale["view:C_N01:1"], "references A N99; current N02")
        self.assertEqual(register["summary"]["stale_references"], 2)
        self.assertEqual(get_drawing(register, "B")["status"], "BLOCKED")
        self.assertEqual(get_drawing(register, "A")["inbound"][0]["status"], "STALE")

    def test_negative_dangling_drawing_reference_is_blocked(self):
        graph = graph_of(
            *drawing_files("B", "N01"),
            link("view:B_N01:1", "B", "N01", refs=[("Z", "N01")]),
        )
        register = dr.build_register(graph)
        self.assertTrue(register["blocking"])
        self.assertEqual(codes(register), {"DANGLING_REFERENCE"})
        self.assertEqual(register["summary"]["dangling_references"], 1)
        entry = get_drawing(register, "B")["outbound"][0]
        self.assertEqual(entry["status"], "DANGLING")
        self.assertEqual(entry["drawing"], "Z")

    def test_negative_missing_digest_is_blocked(self):
        graph = graph_of(
            *drawing_files("A", "N01"), *drawing_files("B", "N01"),
            link("view:A_N01:1", "A", "N01", model="",
                 native="ev:native:A:N01", pdf="ev:pdf:A:N01"),
            link("view:B_N01:1", "B", "N01", native="ev:does-not-exist",
                 pdf="ev:pdf:B:N01"),
        )
        register = dr.build_register(graph)
        self.assertTrue(register["blocking"])
        self.assertIn("MISSING_DIGEST", codes(register))
        missing = [i for i in register["issues"] if i["code"] == "MISSING_DIGEST"]
        self.assertGreaterEqual(len(missing), 2)
        self.assertTrue(any("model_sha256" in i["detail"] for i in missing))
        self.assertTrue(any("native" in i["detail"] for i in missing))
        self.assertEqual(get_drawing(register, "A")["model_sha256"], [])
        self.assertEqual(get_drawing(register, "B")["native_sha256"], "")

        no_sha = evidence("native:C:N01", include_sha=False)
        graph2 = graph_of(
            no_sha, evidence("pdf:C:N01"),
            link("view:C_N01:1", "C", "N01", native="ev:native:C:N01", pdf="ev:pdf:C:N01"),
        )
        register2 = dr.build_register(graph2)
        self.assertIn("MISSING_DIGEST", codes(register2))
        self.assertTrue(register2["blocking"])

    def test_negative_duplicate_drawing_revision_conflict_is_blocked(self):
        graph = graph_of(
            evidence("native:A:N01"), evidence("pdf:A:N01"),
            evidence("native:A:N01-alt"),
            link("view:A_N01:1", "A", "N01", view="工程图视图1",
                 native="ev:native:A:N01", pdf="ev:pdf:A:N01"),
            link("view:A_N01:2", "A", "N01", view="剖面视图 A-A",
                 native="ev:native:A:N01-alt", pdf="ev:pdf:A:N01"),
        )
        register = dr.build_register(graph)
        self.assertTrue(register["blocking"])
        self.assertIn("DRAWING_REVISION_CONFLICT", codes(register))
        conflict = next(i for i in register["issues"]
                        if i["code"] == "DRAWING_REVISION_CONFLICT")
        self.assertEqual(conflict["drawing"], "A")
        self.assertEqual(conflict["revision"], "N01")
        self.assertIn(sha("native:A:N01"), conflict["detail"])
        self.assertIn(sha("native:A:N01-alt"), conflict["detail"])
        self.assertEqual(get_drawing(register, "A")["native_sha256"], "")

    def test_negative_duplicate_view_is_blocked(self):
        graph = graph_of(
            *drawing_files("A", "N01"),
            link("view:A_N01:1", "A", "N01", view="工程图视图1"),
            link("view:A_N01:2", "A", "N01", view="工程图视图1"),
        )
        register = dr.build_register(graph)
        self.assertTrue(register["blocking"])
        self.assertIn("DUPLICATE_VIEW", codes(register))
        dup = next(i for i in register["issues"] if i["code"] == "DUPLICATE_VIEW")
        self.assertEqual(dup["node"], "view:A_N01:2")
        self.assertIn("view:A_N01:1", dup["detail"])

    def test_negative_multiple_revisions_without_history_are_ambiguous(self):
        graph = graph_of(
            *drawing_files("A", "N01"), *drawing_files("A", "N02"),
            *drawing_files("B", "N01"),
            link("view:A_N01:1", "A", "N01", config="J"),
            link("view:A_N02:1", "A", "N02", config="B60"),
            link("view:B_N01:1", "B", "N01", refs=[("A", "N01")]),
        )
        register = dr.build_register(graph)
        self.assertTrue(register["blocking"])
        self.assertIn("AMBIGUOUS_CURRENT_REVISION", codes(register))
        self.assertIn("UNVERIFIED_REFERENCE", codes(register))
        drawing = get_drawing(register, "A")
        self.assertEqual(drawing["current_revision"], "UNKNOWN")
        self.assertEqual(drawing["revisions"], ["N01", "N02"])
        self.assertEqual(drawing["history"]["state"], "UNKNOWN")
        self.assertEqual(get_drawing(register, "B")["outbound"][0]["status"], "UNKNOWN")

    def test_revision_history_with_evidence_orders_current(self):
        base = [
            *drawing_files("A", "N01"), *drawing_files("A", "N02"),
            *drawing_files("B", "N01"),
            link("view:A_N01:1", "A", "N01", config="J"),
            link("view:A_N02:1", "A", "N02", config="B60"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.tsv"
            write_history(history, [("A", "N01", "N02", "ev:history")])
            graph = graph_of(*base, evidence("history"),
                             link("view:B_N01:1", "B", "N01", refs=[("A", "N02")]))
            register = dr.build_register(graph, history_path=history)
            self.assertFalse(register["blocking"], register["issues"])
            drawing = get_drawing(register, "A")
            self.assertEqual(drawing["current_revision"], "N02")
            self.assertEqual(drawing["history"], {
                "state": "REGISTERED",
                "order": ["N01", "N02"],
                "edges": [{"older": "N01", "newer": "N02", "evidence": "ev:history"}],
                "evidence": ["ev:history"],
            })
            self.assertEqual(register["source"]["history_file"], str(history))
            self.assertEqual(get_drawing(register, "B")["outbound"][0]["status"], "OK")

            graph_old = graph_of(*base, evidence("history"),
                                 link("view:B_N01:1", "B", "N01", refs=[("A", "N01")]))
            stale = dr.build_register(graph_old, history_path=history)
            self.assertEqual(codes(stale), {"STALE_REFERENCE"})
            self.assertEqual(stale["issues"][0]["detail"], "references A N01; current N02")

    def test_history_rejects_unregistered_evidence_and_conflicts(self):
        base = [
            *drawing_files("A", "N01"), *drawing_files("A", "N02"),
            link("view:A_N01:1", "A", "N01", config="J"),
            link("view:A_N02:1", "A", "N02", config="B60"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.tsv"
            write_history(history, [("A", "N01", "N02", "ev:not-there")])
            graph = graph_of(*base, evidence("history"))
            invalid = dr.build_register(graph, history_path=history)
            self.assertIn("INVALID_HISTORY", codes(invalid))
            self.assertEqual(get_drawing(invalid, "A")["history"]["state"], "UNKNOWN")
            self.assertEqual(get_drawing(invalid, "A")["current_revision"], "UNKNOWN")

            write_history(history, [("A", "N01", "N02", "ev:history"),
                                    ("A", "N02", "N01", "ev:history")])
            conflict = dr.build_register(graph, history_path=history)
            self.assertIn("HISTORY_CONFLICT", codes(conflict))
            self.assertEqual(get_drawing(conflict, "A")["history"]["state"], "CONFLICT")

            write_history(history, [("A", "N01", "N02", "ev:history")], header=("a", "b"))
            header = dr.build_register(graph, history_path=history)
            self.assertIn("INVALID_HISTORY", codes(header))

    def test_root_verifies_actual_file_digests(self):
        native_text, pdf_text = "native A N01 bytes", "pdf A N01 bytes"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "fixture").mkdir()
            (root / "fixture/native:A:N01").write_text(native_text, encoding="utf-8")
            (root / "fixture/pdf:A:N01").write_text(pdf_text, encoding="utf-8")
            graph = graph_of(
                evidence("native:A:N01", sha256=sha(native_text)),
                evidence("pdf:A:N01", sha256=sha(pdf_text)),
                link("view:A_N01:1", "A", "N01"),
            )
            ok = dr.build_register(graph, root=root)
            self.assertFalse(ok["blocking"], ok["issues"])
            self.assertEqual(ok["source"]["root"], str(root))

            (root / "fixture/native:A:N01").write_text("changed", encoding="utf-8")
            mismatch = dr.build_register(graph, root=root)
            self.assertIn("FILE_SHA256_MISMATCH", codes(mismatch))
            self.assertTrue(mismatch["blocking"])

            (root / "fixture/pdf:A:N01").unlink()
            missing = dr.build_register(graph, root=root)
            self.assertIn("FILE_MISSING", codes(missing))

    def test_normalization_and_missing_fields(self):
        graph = graph_of(
            *drawing_files("A", "N01"),
            link("view:A_N01:1", "A", "N01"),
            link("view:a_N01:2", "a", "N01", view="剖面视图 A-A"),
            link("", "B", "N01", view=""),
        )
        register = dr.build_register(graph)
        self.assertIn("DRAWING_NAME_CONFLICT", codes(register))
        self.assertIn("MISSING_FIELD", codes(register))
        self.assertTrue(register["blocking"])


if __name__ == "__main__":
    unittest.main()
