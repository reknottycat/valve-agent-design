"""Synthetic fixture only; no real standard or engineering result is asserted."""
import copy
from contextlib import closing, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import sys
import subprocess
import shutil
from urllib.request import urlopen
from urllib.error import HTTPError
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
import workbench_parts as wp
import task_ledger as ledger
import workbench_projection as projection


class WorkbenchPartsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.nodes = []
        self.evidence("EV-MODEL", "fake.sldprt")
        self.evidence("EV-ASSEMBLY", "fake.sldasm")
        self.evidence("EV-NATIVE", "fake.slddrw")
        self.evidence("EV-PDF", "fake.pdf")
        self.evidence("EV-STD", "synthetic-standard.txt")
        self.add_node("PRODUCT-A", "Product", "", ["EV-STD"], name="Synthetic product")
        self.add_node("PRODUCT-B", "Product", "", ["EV-STD"], name="Other synthetic product")
        for cfg, product in [("CFG-A","PRODUCT-A"), ("CFG-B","PRODUCT-B")]:
            self.add_node(cfg,"Configuration",cfg,["EV-STD"], product=product, scope="assembly", state="design", mass_basis="synthetic",total_mass_kg="")
            ident="PART-"+cfg
            self.add_node(ident,"PartRevision",cfg,["EV-STD","EV-MODEL"],part="Synthetic-part",revision="R1",state="design",model="EV-MODEL",material="synthetic",mass_basis="synthetic",unit_mass_kg="",count_unit="piece")
            model_sha=self.evsha("EV-MODEL")
            self.add_node("OCC-"+cfg,"AssemblyOccurrence",cfg,["EV-MODEL","EV-ASSEMBLY"],target=ident,state="design",model_sha256=model_sha,assembly="EV-ASSEMBLY",occurrence="occ-1",transform=[1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0],quantity=1)
            self.add_node("BOM-"+cfg,"BOMRow",cfg,["EV-MODEL"],target=ident,state="design",model_sha256=model_sha,qty=1,unit="piece",material="synthetic",mass_basis="synthetic",unit_mass_kg="",total_mass_kg="")
            self.add_node("DRAW-"+cfg,"DrawingLink",cfg,["EV-NATIVE","EV-PDF"],target=ident,state="design",model_sha256=model_sha,drawing="SYN-DWG",revision="R1",native="EV-NATIVE",pdf="EV-PDF",view="front",references=[],uses=[])
        self.graph={"version":1,"revision":"SYN-GRAPH-R1","nodes":self.nodes}
        self.freeze_graph()
        self.ledger={"stages":[{"tasks":[{"run_id":"RUN-1","evidence":[{"run_id":"RUN-1","artifact_id":"ART-1","sha256":"b"*64}]}]}],"unmapped_tasks":[]}
        self.binding={
            "schema":"part-standard-binding/1","product_id":"PRODUCT-A","configuration_id":"CFG-A","graph_revision":"SYN-GRAPH-R1",
            "bindings":[{"binding_id":"SYN-BIND","part_id":"PART-CFG-A","part_revision":"R1","model_sha256":self.evsha("EV-MODEL"),
                         "standard":{"code":"SYNTHETIC-STD","edition":"SYN-EDITION","clause":"SYN-CLAUSE","locator":"Synthetic page 1","source_evidence_id":"EV-STD","source_sha256":self.evsha("EV-STD"),"validity":"CURRENT_DECLARED","valid_until":"2099-01-01"},
                         "applicability":{"status":"APPLICABLE_DECLARED","conditions":[{"property":"synthetic property","operator":"EQ","value":"synthetic value","unit":None}]},
                         "verification":{"artifact_id":"ART-1","run_id":"RUN-1","sha256":"b"*64,"result":"PASS_DECLARED"},"human_review":"NOT_REVIEWED"}]
        }
        self.binding_file=self.root/"bindings.json"
        self.write_binding()

    def add_node(self, ident, kind, cfg, evidence, **fields):
        self.nodes.append({"id":ident,"kind":kind,"config":cfg,"status":"CONFIRMED","evidence":evidence,"depends":[],**fields})

    def evidence(self, ident, fname):
        (self.root/fname).write_text("%PDF-1.4\n%%EOF" if fname.endswith(".pdf") else "synthetic bytes "+fname)
        self.add_node(ident,"Evidence","",[],path=fname,sha256=sha256((self.root/fname).read_bytes()).hexdigest(),locator="Synthetic fixture")

    def evsha(self, ident):
        return next(n["sha256"] for n in self.nodes if n["id"]==ident)

    def freeze_graph(self):
        (self.root/"configuration-graph.json").write_text(json.dumps(self.graph))
        fields=wp.config_graph.FIELDS
        lines=["\t".join(fields)]
        for n in self.nodes:
            row={"revision":self.graph["revision"],**{k:n.get(k,"") for k in fields[1:-1]},"digest":wp.config_graph.fingerprint(n)}
            row["revision"]=self.graph["revision"]
            lines.append("\t".join(str(row[k]) for k in fields))
        (self.root/"configuration-plan.tsv").write_text("\n".join(lines)+"\n")

    def write_binding(self):
        self.binding_file.write_text(json.dumps(self.binding))

    def view(self, binding=True):
        return wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,bindings_path=self.binding_file if binding else None,as_of="2026-12-30")

    def test_scoped_exact_identity_and_no_transfer(self):
        result=self.view()
        self.assertEqual([x["id"] for x in result["parts"]],["PART-CFG-A"])
        self.assertEqual(result["bom"][0]["qty"],1)
        p=result["parts"][0]
        self.assertEqual(p["model"]["status"],"HASH_MATCH")
        self.assertEqual(p["drawings"][0]["pdf"]["status"],"HASH_MATCH")
        b=p["standards"][0]
        self.assertTrue(b["ledger_artifact_match"])
        self.assertEqual(b["reference_status"],"BOUND_DECLARATION")
        self.assertEqual(b["compliance_status"],"HOLD_INDEPENDENT_VERIFICATION_REQUIRED")
        self.assertEqual(b["signature_status"],"UNVERIFIED")
        self.assertEqual(result["transfer"],"NO_TRANSFER")
        self.assertNotIn(str(self.root),json.dumps(result))
        self.assertNotIn("fake.pdf",json.dumps(result))
        self.assertNotIn("PART-CFG-B",json.dumps(result))

    def test_mismatch_and_absent_binding(self):
        with self.assertRaisesRegex(ValueError,"CONFIGURATION_PRODUCT_MISMATCH"):
            wp.project_parts(self.root,"PRODUCT-A","CFG-B",self.ledger)
        self.assertEqual(self.view(False)["parts"][0]["standards_status"],"STANDARD_BINDINGS_MISSING")
        self.binding["configuration_id"]="CFG-B"
        self.write_binding()
        with self.assertRaisesRegex(ValueError,"STANDARD_BINDING_CONFIGURATION_MISMATCH"):
            self.view()

    def test_stale_model_revision_expired_source_and_wrong_run(self):
        b=self.binding["bindings"][0]
        b["part_revision"]="R0"
        b["standard"]["valid_until"]="2020-01-01"
        b["standard"]["source_sha256"]="f"*64
        b["verification"]["run_id"]="UNKNOWN-RUN"
        self.write_binding()
        p=self.view()["parts"][0]
        self.assertEqual(p["impact"],"STALE")
        self.assertIn("STALE_PART_OR_GRAPH_VERSION",p["standards"][0]["reasons"])
        self.assertIn("HOLD_STANDARD_VALIDITY",p["standards"][0]["reasons"])
        self.assertIn("HOLD_STANDARD_SOURCE",p["standards"][0]["reasons"])
        self.assertIn("HOLD_VERIFICATION",p["standards"][0]["reasons"])
        self.assertFalse(p["standards"][0]["ledger_artifact_match"])

    def test_file_drift_and_plan_drift(self):
        (self.root/"fake.sldprt").write_text("changed fixture")
        result=self.view()
        self.assertEqual(result["parts"][0]["model"]["status"],"STALE_HASH_MISMATCH")
        self.assertEqual(result["parts"][0]["impact"],"STALE")
        target=next(n for n in self.nodes if n["id"]=="PART-CFG-A")
        target["revision"]="R2"
        (self.root/"configuration-graph.json").write_text(json.dumps(self.graph))
        result=self.view()
        self.assertIn("PLAN_DRIFT",result["plan_issue_codes"])
        self.assertEqual(result["parts"][0]["impact"],"STALE")

    def test_opt_in_pdf_candidate_and_stale_rejection(self):
        self.assertIsNone(self.view()["parts"][0]["drawings"][0]["preview_token"])
        result=wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,enable_pdf_preview=True)
        token=result["parts"][0]["drawings"][0]["preview_token"]
        self.assertTrue(token)
        self.assertEqual(wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",token),b"%PDF-1.4\n%%EOF")
        with self.assertRaises(ValueError):
            wp.read_pdf_preview(self.root,"PRODUCT-B","CFG-B",token)
        with self.assertRaises(ValueError):
            wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A","../fake.pdf")
        (self.root/"fake.pdf").write_text("tampered")
        with self.assertRaisesRegex(ValueError,"PREVIEW_REVOKED|PREVIEW_HASH_STALE"):
            wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",token)

    def test_standard_source_drift_revokes_old_preview(self):
        kwargs={"bindings_path":self.binding_file,"enable_pdf_preview":True,"as_of":"2026-12-30"}
        initial=wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,**kwargs)
        token=initial["parts"][0]["drawings"][0]["preview_token"]
        self.assertTrue(token)
        (self.root/"synthetic-standard.txt").write_text("changed source after initial snapshot")
        changed=wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,**kwargs)
        self.assertEqual(changed["parts"][0]["impact"],"STALE")
        self.assertIsNone(changed["parts"][0]["drawings"][0]["preview_token"])
        with self.assertRaisesRegex(ValueError,"PREVIEW_REVOKED"):
            wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",token,bindings_path=self.binding_file,ledger_snapshot=self.ledger,as_of="2026-12-30")
        # Omission of the original binding input cannot resurrect the token.
        with self.assertRaisesRegex(ValueError,"PREVIEW_REVOKED"):
            wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",token)
        (self.root/"synthetic-standard.txt").unlink()
        missing=wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,**kwargs)
        self.assertIsNone(missing["parts"][0]["drawings"][0]["preview_token"])
        with self.assertRaisesRegex(ValueError,"PREVIEW_REVOKED"):
            wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",token,bindings_path=self.binding_file,ledger_snapshot=self.ledger,as_of="2026-12-30")

    def test_binding_revision_drift_revokes_old_preview(self):
        kwargs={"bindings_path":self.binding_file,"ledger_snapshot":self.ledger,"as_of":"2026-12-30"}
        initial=wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,bindings_path=self.binding_file,enable_pdf_preview=True,as_of="2026-12-30")
        token=initial["parts"][0]["drawings"][0]["preview_token"]
        self.assertTrue(token)
        self.assertTrue(wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",token,**kwargs).startswith(b"%PDF-"))
        self.binding["bindings"][0]["standard"]["edition"]="NEW-DECLARED-EDITION"
        self.write_binding()
        updated=wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,bindings_path=self.binding_file,enable_pdf_preview=True,as_of="2026-12-30")
        self.assertTrue(updated["parts"][0]["drawings"][0]["preview_token"])
        self.assertNotEqual(token,updated["parts"][0]["drawings"][0]["preview_token"])
        with self.assertRaisesRegex(ValueError,"PREVIEW_REVOKED"):
            wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",token,**kwargs)
        self.binding["bindings"][0]["part_revision"]="R0"
        self.write_binding()
        changed=wp.project_parts(self.root,"PRODUCT-A","CFG-A",self.ledger,bindings_path=self.binding_file,enable_pdf_preview=True,as_of="2026-12-30")
        self.assertIsNone(changed["parts"][0]["drawings"][0]["preview_token"])
        with self.assertRaisesRegex(ValueError,"PREVIEW_REVOKED"):
            wp.read_pdf_preview(self.root,"PRODUCT-A","CFG-A",updated["parts"][0]["drawings"][0]["preview_token"],**kwargs)

    def test_real_loopback_snapshot_and_pdf(self):
        db=self.root/"tasks.sqlite"
        with closing(ledger.connect(db)) as conn:
            ledger.create_project(conn,"SYN","Synthetic only")
            ledger.create_iteration(conn,"SYN","IT-SYN-20261230-01")
            ledger.activate_iteration(conn,"IT-SYN-20261230-01")
        foundation=Path(__file__).resolve().parents[1]
        plugin=foundation.parent/"plugins/industrial-workbench/assets/serve_workbench.py"
        adapter=foundation/"workflow/workbench_projection.py"
        cmd=[sys.executable,"-B",str(plugin),"--adapter",str(adapter),"--db",str(db),"--project","SYN",
             "--config-dir",str(self.root),"--config-product","PRODUCT-A","--config-id","CFG-A","--standard-bindings",str(self.binding_file),"--enable-pdf-preview"]
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            url=proc.stdout.readline().strip()
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            with urlopen(url+"snapshot.json",timeout=8) as response:
                sample=json.load(response)
            part=sample["parts"]["parts"][0]
            self.assertEqual(part["id"],"PART-CFG-A")
            self.assertFalse(part["standards"][0]["ledger_artifact_match"])
            token=part["drawings"][0]["preview_token"]
            if shutil.which("node"):
                harness=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const code=fs.readFileSync(process.argv[1],'utf8').split('<script>')[1].split('</script>')[0];
const sample=JSON.parse(fs.readFileSync(0,'utf8')); const nodes=new Map();
const el=id=>{if(!nodes.has(id))nodes.set(id,{innerHTML:'',textContent:'',dataset:{},checked:false,hidden:false,value:'',classList:{toggle(){}},addEventListener(){}});return nodes.get(id)};
const document={getElementById:el,querySelectorAll:()=>[],body:el('body'),addEventListener(){}};
const ctx=vm.createContext({document,location:{protocol:'http:'},navigator:{},console,setTimeout,clearInterval,setInterval,URL,Blob,sample,assert});
vm.runInContext(code,ctx);
vm.runInContext("load(sample,'同源账本接口 /snapshot.json',false,true,true);state.view='parts';render();assert(partsView().includes('PART-CFG-A'));assert(partsView().includes('SYNTHETIC-STD'));assert(partsView().includes('/parts-preview/'));assert(!partsView().includes('PART-CFG-B'));load(sample,'同源账本伪装文件.json');state.view='parts';render();assert(!partsView().includes('/parts-preview/'));let bad=JSON.parse(JSON.stringify(sample));bad.parts.plan_issue_codes='invalid';assert.throws(()=>validate(bad));",ctx);
"""
                subprocess.run(["node","-e",harness,str(plugin.with_name("workbench.html"))],input=json.dumps(sample),text=True,check=True,timeout=10)
            with urlopen(url+"parts-preview/"+token,timeout=8) as response:
                self.assertEqual(response.headers["Content-Type"],"application/pdf")
                self.assertEqual(response.read(),b"%PDF-1.4\n%%EOF")
            with urlopen(url+"events",timeout=8) as response:
                self.assertTrue(response.readline().startswith(b"event: snapshot"))
                initial=json.loads(response.readline()[6:])
                self.assertEqual(initial["parts"]["configuration_id"],"CFG-A")
            (self.root/"synthetic-standard.txt").write_text("tampered standard source")
            with urlopen(url+"snapshot.json",timeout=8) as response:
                revoked=json.load(response)
            self.assertIsNone(revoked["parts"]["parts"][0]["drawings"][0]["preview_token"])
            with self.assertRaises(HTTPError) as err:
                urlopen(url+"parts-preview/"+token,timeout=8)
            self.assertEqual(err.exception.code,404)
        finally:
            proc.terminate();proc.wait(timeout=5);proc.stdout.close();proc.stderr.close()

    def test_reject_forged_review_and_malformed_conditions(self):
        b=self.binding["bindings"][0]
        b["human_review"]="APPROVED"
        with self.assertRaisesRegex(ValueError,"STANDARD_BINDING_HUMAN_REVIEW"):
            wp.validate_bindings(self.binding)
        b["human_review"]="NOT_REVIEWED"
        b["applicability"]["conditions"]=[None]
        with self.assertRaisesRegex(ValueError,"STANDARD_BINDING_FIELDS"):
            wp.validate_bindings(self.binding)


class R1EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.fixture = WorkbenchPartsTest()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.binding = self.fixture.binding
        self.row = self.binding["bindings"][0]
        self.root = self.fixture.root
        self.graph = self.root / "configuration-graph.json"
        self.plan = self.root / "configuration-plan.tsv"
        self.fixture.ledger["project_id"] = "SYN"
        self.binding.update(schema="part-standard-binding/2", project_id="SYN",
                            r1_sources={"research_basis": "EV-BASIS", "variant_input_matrix": "EV-STD"})
        self.fixture.evidence("EV-BASIS", "research_basis.json")
        self.part = next(n for n in self.fixture.nodes if n["id"] == "PART-CFG-A")
        self.part["evidence"].append("EV-BASIS")
        self.install_sources()
        self.freeze_graph()
        self.select_duty("522-35.4179-02")
        self.row["verification"] = None

    def install_sources(self):
        folder = os.environ.get("WORKBENCH_R1_FIXTURES")
        if folder:
            data = {key: (Path(folder) / f"{key}.json").read_bytes() for key in wp.R1_GRAPH_HASHES}
        else:
            # Stand-in originals keep CI independent of the archived files.
            # Only the byte pins change; the projection still reads the source structure.
            base, suffix = "522-35.4179", "522-35.4179-02"
            sea = dict(medium="seawater", t_min_C=-2, t_max_C=50, source_note=4)
            brine = dict(medium="28% calcium chloride solution", t_min_C=-40, t_max_C=50, source_note=5)
            target = dict(designation=base, selection="USER_SELECTED_UNSUFFIXED_BASE",
                          medium="seawater", service_temperature_C=[-2, 50], source="SOURCE_DRAWING_NOTE4")
            basis = dict(schema="valve.c4-study-basis/1.0", target=target)
            variants = [dict(designation=variant, applicable_notes=notes, service_cases=cases,
                             design_pressure_MPa=None, proof_pressure_MPa=None,
                             material_grades_status="UNSPECIFIED_IN_REVIEWED_DRAWING")
                        for variant, notes, cases in ((base, [4], [sea]), (suffix, [4, 5], [sea, brine]))]
            matrix = dict(schema="valve.variant_evidence/1.0", variants=variants,
                          notes=[dict(number=4, applies_to=[base, suffix]), dict(number=5, applies_to=[suffix])])
            data = {key: json.dumps(value).encode() for key, value in
                    (("research_basis", basis), ("variant_input_matrix", matrix))}
            self.enterContext(patch.dict(wp.R1_GRAPH_HASHES, {key: sha256(raw).hexdigest() for key, raw in data.items()}))
        for key, raw in data.items():
            eid = self.binding["r1_sources"][key]
            ev = next(n for n in self.fixture.nodes if n["id"] == eid)
            (self.root / ev["path"]).write_bytes(raw)
            ev["sha256"] = sha256(raw).hexdigest()

    def freeze_graph(self):
        self.fixture.freeze_graph()
        self.binding["graph_sha256"] = sha256(self.graph.read_bytes()).hexdigest()

    def select_duty(self, variant, medium="seawater", lower=-2, note=4):
        duty = dict(variant_id=variant, medium=medium, temperature_degC=[lower, 50], drawing_note=note)
        self.binding["duty"] = duty
        self.row["standard"].update(code="R1-MATRIX", edition="aa80b87b6ee9617754101a238f70bec99393ad9a",
                                    clause=f"note {note}", locator=f"notes {note}",
                                    source_sha256=self.fixture.evsha("EV-STD"))
        self.row["applicability"] = {"status": "APPLICABLE_DECLARED", "conditions": [
            dict(property=key, operator="EQ", value=str(value), unit="degC" if key == "temperature_degC" else None)
            for key, value in duty.items()
        ]}

    def result(self):
        self.fixture.write_binding()
        view = self.fixture.view()
        row = view["parts"][0]["standards"][0]
        self.assertEqual(row["compliance_status"], "HOLD_INDEPENDENT_VERIFICATION_REQUIRED")
        self.assertEqual(row["signature_status"], "UNVERIFIED")
        self.assertEqual(view["transfer"], "NO_TRANSFER")
        return row

    def test_fixed_positive_and_negative_duties(self):
        base, suffix, sea, salt = "522-35.4179", "522-35.4179-02", "seawater", "28% calcium chloride solution"
        cases = (
            ("B4", base, sea, -2, 4, "APPLICABLE"),
            ("S4", suffix, sea, -2, 4, "APPLICABLE"),
            ("S5", suffix, salt, -40, 5, "APPLICABLE"),
            ("B5", base, salt, -40, 5, "NOT_APPLICABLE"),
            ("note", base, sea, -2, 5, "NOT_APPLICABLE"),
            ("medium", suffix, sea, -40, 5, "NOT_APPLICABLE"),
            ("temperature", base, sea, -40, 4, "NOT_APPLICABLE"),
            ("outside", base + "-01", sea, -2, 4, "UNKNOWN"),
        )
        for label, variant, medium, lower, note, expected in cases:
            with self.subTest(case=label):
                self.select_duty(variant, medium, lower, note)
                row = self.result()
                self.assertEqual(row["kb_source_status"], "R1_SOURCES_VERIFIED")
                self.assertEqual(row["source_status"], "HASH_MATCH")
                self.assertEqual(row["source_applicability"], expected)
                if expected == "APPLICABLE":
                    self.assertEqual(row["reference_status"], "SOURCE_APPLICABLE_ENGINEERING_HOLD")
                elif expected == "NOT_APPLICABLE":
                    self.assertIn("R1_DUTY_MISMATCH", row["reasons"])
                    self.assertEqual(row["reference_status"], "HOLD_R1_DECLARATION_CONFLICT")
                    self.row["applicability"]["status"] = "NOT_APPLICABLE_DECLARED"
                    self.assertEqual(self.result()["reference_status"], "SOURCE_NOT_APPLICABLE")
                else:
                    self.assertIn("HOLD_R1_VARIANT_OUTSIDE_SCOPE", row["reasons"])

    def test_missing_conflicting_or_substituted_evidence(self):
        initial = copy.deepcopy(self.row)
        self.row["standard"]["clause"] = "note 5"
        self.assertIn("HOLD_R1_DECLARATION_CONFLICT", self.result()["reasons"])
        self.row.update(copy.deepcopy(initial))
        self.row["applicability"]["conditions"].append(dict(property="medium", operator="EQ", value="oil", unit=None))
        self.assertIn("HOLD_R1_DECLARATION_CONFLICT", self.result()["reasons"])
        self.row.update(copy.deepcopy(initial))
        self.row["applicability"]["status"] = "NOT_APPLICABLE_DECLARED"
        self.assertIn("HOLD_R1_DECLARATION_CONFLICT", self.result()["reasons"])
        self.row.update(copy.deepcopy(initial))
        self.binding["bindings"].append(dict(copy.deepcopy(initial), binding_id="OTHER-BINDING"))
        self.assertIn("HOLD_R1_DECLARATION_CONFLICT", self.result()["reasons"])
        self.binding["bindings"].pop()
        self.row["applicability"]["conditions"].clear()
        self.assertIn("HOLD_R1_DECLARATION_MISSING", self.result()["reasons"])
        self.row.update(initial)
        self.binding["duty"]["temperature_degC"][0] = None
        self.assertIn("HOLD_R1_DUTY_INCOMPLETE", self.result()["reasons"])
        self.select_duty("522-35.4179-02")
        (self.root / "research_basis.json").unlink()
        self.assertEqual(self.result()["kb_source_status"], "HOLD_R1_SOURCE_MISSING")
        invented = b'{"looks_like":"a new authentic research basis"}'
        (self.root / "research_basis.json").write_bytes(invented)
        next(n for n in self.fixture.nodes if n["id"] == "EV-BASIS")["sha256"] = sha256(invented).hexdigest()
        self.freeze_graph()
        row = self.result()
        self.assertEqual(row["kb_source_status"], "HOLD_R1_SOURCE_UNVERIFIED")
        self.assertEqual(row["source_applicability"], "UNKNOWN")

    def test_cli_ledger_context_rejects_same_hash_in_other_duty_or_version(self):
        task, run, artifact = "SYN-E1-VER-001", "SYN-E1-VER-001#R1", "ART-CONTEXT"
        ver = dict(artifact_id=artifact, run_id=run, result="PASS_DECLARED")
        context = dict(project_id="SYN", product_id="PRODUCT-A", configuration_id="CFG-A",
                       graph_revision="SYN-GRAPH-R1", graph_sha256=sha256(self.graph.read_bytes()).hexdigest(),
                       plan_sha256=sha256(self.plan.read_bytes()).hexdigest(), part_id="PART-CFG-A",
                       part_revision="R1", model_sha256=self.fixture.evsha("EV-MODEL"),
                       binding_id="SYN-BIND", standard=self.row["standard"], r1_sources=self.binding["r1_sources"],
                       duty=dict(variant_id="522-35.4179-02", medium="seawater",
                                 temperature_degC=[-2, 50], drawing_note=4))
        context_sha = sha256(json.dumps(context, sort_keys=True, separators=(",", ":"),
                                       ensure_ascii=False).encode()).hexdigest()
        receipt = json.dumps(dict(ver, schema="workbench-verification-context/1", task_id=task,
                                  context_sha256=context_sha)).encode()
        receipt_sha = sha256(receipt).hexdigest()
        receipt_path = self.root / "verification" / f"{receipt_sha}.json"
        receipt_path.parent.mkdir()
        receipt_path.write_bytes(receipt)
        self.row["verification"] = dict(ver, sha256=receipt_sha)
        database = self.root / "tasks.sqlite"
        iteration = "IT-SYN-20261230-01"

        def cli_row():
            self.fixture.write_binding()
            output = StringIO()
            argv = ["--db", str(database), "--project", "SYN", "--config-dir", str(self.root),
                    "--config-product", "PRODUCT-A", "--config-id", "CFG-A",
                    "--standard-bindings", str(self.fixture.binding_file)]
            with redirect_stdout(output):
                self.assertEqual(projection.main(argv), 0)
            snapshot = json.loads(output.getvalue())
            self.assertNotIn(str(self.root), output.getvalue())
            row = snapshot["parts"]["parts"][0]["standards"][0]
            self.assertEqual(row["compliance_status"], "HOLD_INDEPENDENT_VERIFICATION_REQUIRED")
            return row

        with closing(ledger.connect(database)) as conn:
            ledger.create_project(conn, "SYN", "Fixture only")
            ledger.create_iteration(conn, "SYN", iteration)
            ledger.activate_iteration(conn, iteration)
            ledger.create_task(conn, "SYN", iteration, task, "Verify fixture", "VER", initial_state="READY")
            ledger.start_run(conn, task, "TEST", "fixture")
            ledger.link_artifact(conn, task, run, artifact, str(receipt_path), receipt_sha)
            untyped = cli_row()
            self.assertTrue(untyped["ledger_artifact_match"])
            self.assertEqual(untyped["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_LEDGER")
            ledger.link_artifact(conn, task, run, artifact, str(receipt_path), receipt_sha,
                                 kind="workbench_verification_context")
        valid = cli_row()
        self.assertEqual(valid["verification_context_status"], "CONTEXT_MATCH_ENGINEERING_HOLD")
        self.assertEqual(valid["verification_context_sha256"], context_sha)
        self.select_duty("522-35.4179-02", "28% calcium chloride solution", -40, 5)
        reused = cli_row()
        self.assertTrue(reused["ledger_artifact_match"])
        self.assertEqual(reused["source_applicability"], "APPLICABLE")
        self.assertEqual(reused["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_MISMATCH")
        self.select_duty("522-35.4179-02")
        self.row["verification"]["run_id"] = task + "#R2"
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_LEDGER")
        self.row["verification"]["run_id"] = run
        self.row["verification"]["artifact_id"] = "OTHER-ARTIFACT"
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_LEDGER")
        self.row["verification"]["artifact_id"] = artifact
        self.binding["project_id"] = "OTHER"
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_INELIGIBLE")
        self.binding["project_id"] = "SYN"
        receipt_path.write_bytes(receipt + b" ")
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_MISMATCH")
        receipt_path.unlink()
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_MISSING")
        receipt_path.write_bytes(receipt)
        self.part["revision"] = "R2"
        self.row["part_revision"] = "R2"
        self.freeze_graph()
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_MISMATCH")
        self.part["revision"] = "R1"
        self.row["part_revision"] = "R1"
        drawing = next(n for n in self.fixture.nodes if n["id"] == "DRAW-CFG-A")
        drawing["revision"] = "R2"
        self.freeze_graph()
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_MISMATCH")
        drawing["revision"] = "R1"
        self.freeze_graph()
        with closing(ledger.connect(database)) as conn:
            ledger.link_artifact(conn, task, run, artifact, "other.json", "a" * 64,
                                 kind="workbench_verification_context")
        self.assertEqual(cli_row()["verification_context_status"], "HOLD_VERIFICATION_CONTEXT_LEDGER")


if __name__=="__main__":
    unittest.main()
