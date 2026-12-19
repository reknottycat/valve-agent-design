"""Tests of predictive locking, limited retrieval and counterevidence boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_route as route
import premise_check as token
from test_premise_check import PLAN as LEGACY, measured
from test_study_gate import STUDY

PLAN = {k: STUDY[k] for k in ("main.md", "first.tsv")}
PLAN["catalog.tsv"] = route.CATALOG + "\nscope\tbaseline\tmaterial\nangles\tobservations\tphase\ncheck\treadback\tposition"
PLAN["plan.tsv"] = route.PLAN + ("\njoint\tE02\tangles\tassume separation\tcheck motion"
                                "\tno contact\tcontinuous contact\tchange offset\tkeep reference")
MAPPING = route.MAPPING + "\ncheck\tL03\nangles\tL02\nscope\tL01"
ARCHIVE = "L01 initial material\nL02 observed continuous contact\nL03 late readback\n"
PICKED = "L02 observed continuous contact\n"
READING = route.RESULT + "\njoint\topposes\tL02\tcontinuous contact\treview the actual observed gap [L02]"
FULL = {**PLAN, "selected.md": PICKED, "reading.tsv": READING}


def changed(source, old, new):
    return {**PLAN, source: PLAN[source].replace(old, new)}


def lock(folder, files, key):
    receipt = folder / key
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    receipt.write_text("\n".join(sha256(text.encode()).hexdigest() + "  " + name
                                 for name, text in files.items()))
    return ["--" + key, receipt, "--" + key + "-digest", sha256(receipt.read_bytes()).hexdigest()]


class TestEvidenceRoute(unittest.TestCase):
    def test_qualitative_boundary_in_test_plans_and_reading(self):
        for phrase in ("载荷达五千牛", "转矩三牛米", "长度预计半米", "温升十五度",
                       "压力约十巴", "运行三秒", "fourteen millimetres", "twenty newtons"):
            with self.assertRaisesRegex(ValueError,"QUANTITATIVE_TEXT_REVIEW"):
                route.request(changed("plan.tsv","check motion",phrase))
            with self.assertRaisesRegex(ValueError,"QUANTITATIVE_TEXT_REVIEW"):
                route.observation({**FULL,"reading.tsv":READING+" "+phrase},PLAN)
        route.request(changed("plan.tsv","check motion","检查同一周向位置的相对运动"))
        route.request(changed("plan.tsv","check motion","check the safety bar"))
        for label in ("间隙三毫米", "拉力十牛", "loadⅣ", "载荷三\u200b帕"):
            with self.assertRaisesRegex(ValueError,"NUMERIC_LABEL"):
                route.gate.check_label(label, set())
        route.gate.check_label("M04", {"M04"})

    def test_custodian_must_recompute_even_a_signed_copy(self):
        result = route.audit_delivery(PLAN, PICKED.encode(), MAPPING, ARCHIVE)
        self.assertEqual(result["delivered"], sha256(PICKED.encode()).hexdigest())
        for raw in (ARCHIVE, PICKED.strip(), PICKED + "L03 late readback\n", "L02 other evidence\n"):
            with self.assertRaisesRegex(ValueError, "MISROUTED_OR_CHANGED_EVIDENCE"):
                route.audit_delivery(PLAN, raw.encode(), MAPPING, ARCHIVE)

    def test_pick_only_named_groups_preserving_source_order_and_bytes(self):
        self.assertEqual(route.select(PLAN, MAPPING, ARCHIVE), PICKED)
        combo = changed("plan.tsv","angles","angles,scope")
        self.assertEqual(route.select(combo, MAPPING, ARCHIVE), ARCHIVE.split("L03")[0])
        self.assertIn("\ttested\tL02\t", route.observation(FULL, PLAN))

    def test_undeclared_claim_citations_and_anchor_cannot_supply_a_witness(self):
        for old, new in [("joint","study"), ("L02\tcontinuous","L01\tcontinuous"),
                         ("[L02]","[L03]"), ("continuous contact","not found"),
                         ("actual observed gap","height = 3.4"), ("opposes","tested")]:
            with self.assertRaises(ValueError):
                route.observation({**FULL, "reading.tsv":READING.replace(old, new)}, PLAN)

    def test_none_is_explicit_and_cannot_prove_failure(self):
        prior = changed("plan.tsv","angles","none")
        self.assertEqual(route.select(prior, MAPPING, ARCHIVE), route.EMPTY)
        observation = route.RESULT + "\njoint\tunknown\tL999\t-\tobservation unavailable"
        data = {**prior, "selected.md":route.EMPTY, "reading.tsv":observation}
        self.assertIn("\tuntested\t", route.observation(data, prior))
        with self.assertRaises(ValueError):
            route.observation({**data, "reading.tsv":observation.replace("unknown","supports")}, prior)

    def test_plan_cannot_use_the_conclusion_or_a_disconnected_item(self):
        for old,new in [("joint","spare"),("joint","study"),("joint","untouched"),
                        ("angles","angles,check,scope"),("angles","angles,angles"),
                        ("angles","later"),("continuous contact","no contact"),
                        ("keep reference","change offset [E01]"), ("motion","motion [L01]")]:
            with self.assertRaises(ValueError):
                route.request(changed("plan.tsv", old, new))

    def test_incomplete_or_conflicting_catalog(self):
        for mapping in [MAPPING.replace("L03","L02"), MAPPING.replace("angles","scope"),
                        MAPPING.replace("scope","unlisted"), MAPPING.replace("L02","L08")]:
            with self.assertRaises(ValueError):
                route.select(PLAN, mapping, ARCHIVE)
        for data in [ARCHIVE+"Not a record",ARCHIVE+"L999 reserved",ARCHIVE+"L02 duplicate"]:
            with self.assertRaises(ValueError):
                route.select(PLAN, MAPPING, data)

    def test_untested_not_claimed_as_falsification(self):
        for result in ("both","neither","unknown","conflict"):
            reading = READING.replace("opposes",result)
            self.assertIn("\tuntested\t",route.observation({**FULL,"reading.tsv":reading},PLAN))

    def test_lock_new_inputs_after_the_plan(self):
        for key in ["parts.tsv", "sections.tsv", "dimensions.csv"]:
            with self.assertRaisesRegex(ValueError,"EARLY_PLAN_CHANGED"):
                token.compare(LEGACY, {**measured(LEGACY), key:"injected"})
            with self.assertRaisesRegex(ValueError,"CHANGED_QUESTION_OR_CONTEXT"):
                route.observation({**FULL,key:"injected"},PLAN)
        for blank in ["no_evidence","not_observed","not_measured","not_tested","not_recorded"]:
            with self.assertRaisesRegex(ValueError,"BAD_CATEGORY"):
                token.compare(LEGACY, measured(LEGACY,blank))
        self.assertIn("CANDIDATE_ONLY", token.ADVICE["CHALLENGE_PREMISE"])

    def test_official_entry_and_check_only(self):
        with TemporaryDirectory() as name:
            folder = Path(name)
            def run(stage,*opts):
                return subprocess.run([sys.executable,"-IB",route.__file__,"--folder",folder,
                                       "--stage",stage,*opts],capture_output=True,text=True)
            prior = lock(folder, PLAN, "prior")
            self.assertEqual(run("plan",*prior).returncode,0)
            self.assertEqual(run("plan","--check").stdout.strip(),"FORMAT_ONLY. HOLD.")
            current = lock(folder, FULL, "current")
            self.assertEqual(run("plan",*prior).returncode,2)
            self.assertEqual(run("read",*prior).returncode,2)
            self.assertEqual(run("read",*prior,*current).returncode,0)
            self.assertIn("NO_SEMANTIC_VERDICT",run("read",*prior,*current).stdout)
            (folder / "selected.md").write_text("L01 something else")
            self.assertEqual(run("read",*prior,*current).returncode,2)


if __name__ == "__main__":
    unittest.main()
