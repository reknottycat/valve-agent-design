"""Regressions for confusing action directions and coverage of a locked question."""
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import interface_questions as iq
import study_gate as gate
import study_route as route
from test_study_route import PLAN, lock, FULL

EVIDENCE = {
    "E01":"E01 spindle holds collar in rotation",
    "E02":"E02 spindle acts on collar in thrust",
    "E03":"E03 spindle width 37 mm",
    "E04":"E04 collar width 39 mm"}
LINKS = iq.LINKS + ("\nsteady\tfixed_spindle\tcollar\tif\tE01\ttransmit torque"
                    "\nreverse\tcollar\tfixed_spindle\tunknown\tE02\taxial stop")
BASE = {"main.md":"\n".join(EVIDENCE.values()), "study.md":"Follow the parts [E01]",
        "links.tsv":LINKS, "focus.tsv":gate.coverage.FOCUS
        + "\nmap\tfixed_spindle\tcollar\tdrive\t-\tE01\tcheck the cause"}


class QuestionBoundary(unittest.TestCase):
    def test_distinct_directions_on_same_pair_either_way(self):
        note,=iq.prompts(LINKS,EVIDENCE)
        self.assertIn("MULTIPLE_CONSTRAINTS [E01] [E02]",note)
        self.assertIn("[E03] [E04]",note)
        self.assertIn("相对转动",note)
        self.assertIn("不要合并不同状态",note)
        self.assertNotRegex(note,r"37|39|mm")

    def test_one_direction_one_record_or_distinct_pairs_do_not_trigger(self):
        for links in (LINKS.replace("axial","rotational"),LINKS.replace("E02","E01"),
                      LINKS.replace("unknown","blocked"),LINKS.replace("reverse\tcollar","reverse\tother"),
                      LINKS.replace("transmit torque","axial force and torque")):
            self.assertFalse(iq.prompts(links,EVIDENCE))

    def test_same_measure_or_shortened_name_with_multiple_owners_is_not_a_match(self):
        for lines,links in [
            ({**EVIDENCE,"E05":"E05 spindle width 40 mm"},LINKS),
            ({**EVIDENCE,"E03":"E03 spindle inside collar width 40 mm"},LINKS),
            ({**EVIDENCE,"E05":"E05 fork width 42 mm"},LINKS+"\ntest\tfork\tcollar\tif\tE05\tsupport"),
            (EVIDENCE,LINKS+"\ntest\tmoving_spindle\tcollar\tif\tE02\tsupport"),
            ({**EVIDENCE,"E03":"E03 spindle diameter and width 20",
                         "E04":"E04 collar diameter and width 22"},LINKS)]:
            note,=iq.prompts(links,lines)
            self.assertNotIn("[E03]",note)
            self.assertNotIn("[E04]",note)

    def test_unrelated_feature_cannot_suppress_a_unique_matching_pair(self):
        records={**EVIDENCE,"E03":"E03 spindle width and diameter",
                 "E04":"E04 collar width","E05":"E05 collar bolt diameter",
                 "E06":"E06 base diameter"}
        line,=iq.prompts(LINKS+"\nother\tbase\tcollar\tif\tE06\tsupport",records)
        self.assertIn("[E03] [E04]",line)
        self.assertNotIn("[E05]",line)

    def test_transverse_motion_and_axial_capture(self):
        edges=LINKS.replace("fixed_spindle","滑块").replace("collar","夹座")
        edges=edges.replace("transmit torque","限制横移").replace("axial stop","轴向支承")
        note,=iq.prompts(edges,{"E03":"E03 滑块键宽","E04":"E04 夹座槽宽"})
        self.assertIn("横向",note)
        self.assertIn("轴向",note)
        self.assertNotIn("转动",note)
        self.assertIn("[E03] [E04]",note)

    def test_third_action_is_not_hidden_by_the_first_pair(self):
        edges = LINKS + "\nreturn\tcollar\tfixed_spindle\tif\tE05\tlateral guidance"
        messages = iq.prompts(edges, {**EVIDENCE, "E05":"E05 guide relative transverse motion"})
        self.assertEqual(len(messages), 1)
        self.assertIn("[E01] [E02] [E05]", messages[0])
        for label in ("横向", "轴向", "转动"):
            self.assertIn(label, messages[0])
        self.assertFalse(iq.prompts(edges, EVIDENCE, limit=0))

    def test_only_after_first_reading_and_on_sealed_screen(self):
        self.assertEqual(gate.evaluate("A",{**BASE,"note.md":"inspect [E01]"}),[])
        self.assertEqual(gate.evaluate("B",BASE),[])
        self.assertTrue(any(x.startswith("MULTIPLE_CONSTRAINTS") for x in
                            gate.evaluate("B",BASE,screen=True)))
        other={**BASE,"focus.tsv":gate.coverage.FOCUS+"\nunknown\t-\t-\t-\t-\tE01\tno mapping"}
        self.assertFalse(any(x.startswith("MULTIPLE_CONSTRAINTS") for x in
                             gate.evaluate("B",other,screen=True)))

    def test_evidence_kind_only_uses_pinned_selection(self):
        catalog=route.inventory(PLAN["catalog.tsv"])
        plan=replace(route.request(PLAN),premise="受载接触印痕先于失去导向")
        catalog["scope"]=("unrequested","同步记录和受载实测接触")
        self.assertEqual([n.split()[0] for n in iq.scope(plan,catalog)],
                         ["SCOPE_ORDER","SCOPE_RESPONSE","SCOPE_ONLY"])
        self.assertTrue(iq.scope(replace(plan,shelves=()),catalog)[0].startswith("NO_SOURCE"))
        self.assertEqual(iq.scope(replace(plan,shelves=("scope",)),catalog),[])
        self.assertTrue(iq.scope(replace(plan,premise="exclude every path"),catalog)[0]
                        .startswith("SCOPE_COVERAGE"))

    def test_scope_advisory_does_not_disclose_or_reopen_a_locked_plan(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            source={**PLAN,"plan.tsv":PLAN["plan.tsv"].replace("assume separation","separation before return")}
            receipt=lock(root,source,"prior")
            def cmd(*args,phase="plan"):
                return subprocess.run([sys.executable,"-IB",route.__file__,"--folder",root,
                                       "--stage",phase,*args],capture_output=True,text=True)
            self.assertNotIn("SCOPE_ORDER",cmd(*receipt).stdout)
            self.assertEqual(cmd("--review-scope","--check").returncode,2)
            self.assertEqual(cmd("--check").stdout.strip(),"FORMAT_ONLY. HOLD.")
            scoped=cmd("--review-scope",*receipt)
            self.assertEqual(scoped.returncode,0)
            self.assertIn("SCOPE_ORDER",scoped.stdout)
            self.assertIn("NO_SEMANTIC_VERDICT",scoped.stdout)
            self.assertNotIn("L02",scoped.stdout)
            self.assertEqual((root/"plan.tsv").read_text(),source["plan.tsv"])
            self.assertEqual(cmd("--review-scope",*receipt,phase="read").returncode,2)
            (root/"selected.md").write_text(FULL["selected.md"])
            self.assertEqual(cmd("--review-scope",*receipt).returncode,2)
            (root/"selected.md").unlink()
            (root/"plan.tsv").write_text(PLAN["plan.tsv"])
            self.assertEqual(cmd("--review-scope",*receipt).returncode,2)

    def test_observation_request_and_negated_catalogue(self):
        catalog = route.inventory(PLAN["catalog.tsv"])
        plan = replace(route.request(PLAN), inspect="换向时核对先后")
        for scope in ("未提供同步记录", "no synchronized data", "without time series"):
            catalog["angles"] = ("position", scope)
            self.assertTrue(iq.scope(plan, catalog)[0].startswith("SCOPE_ORDER"))
        catalog["angles"] = ("position", "synchronized data")
        self.assertFalse(iq.scope(plan, catalog))


if __name__ == "__main__":
    unittest.main()
