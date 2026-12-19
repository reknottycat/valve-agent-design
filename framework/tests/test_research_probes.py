"""Small structural counterexamples. No answers to historical papers."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from path_questions import Edge, FOCUS, LINKS
import research_probes as probes
import study_gate

FOC = FOCUS + "\nmap\tguide\tstage\tframe\t-\tE01\tstudy only"
SRC = {"E01": "E01 guide may touch stage", "E02": "E02 stage on frame",
       "E03": "E03 service guide frame unusual", "E04": "E04 unused"}


class TestProbes(unittest.TestCase):
    def test_parallel_cut_and_multiple_unknowns_are_minimal_and_never_revive_a_block(self):
        edges = [Edge("a","b","seen","E01"), Edge("a","c","if","E02"),
                 Edge("b","t","seen","E03"), Edge("c","t","seen","E04")]
        cuts = list(probes.joint_changes(edges,"a","t"))
        self.assertEqual(len(cuts),4)
        self.assertTrue(all(tag=="JOINT_CUT" for tag,_,_ in cuts))
        unknown = [Edge("a","b","unknown","E01"), Edge("b","t","unknown","E02")]
        self.assertEqual(list(probes.joint_changes(unknown,"a","t")), [("JOINT_GAP",*unknown)])
        self.assertFalse(probes.reachable(unknown,"a","t"))
        self.assertFalse(list(probes.joint_changes([unknown[0], Edge("b","t","blocked","E02")],"a","t")))

    def test_reversal_prompt_only_for_a_relevant_declared_direction(self):
        edges = [Edge("b","a","if","E01"),Edge("b","t","seen","E02")]
        self.assertEqual(list(probes.direction_checks(edges,"a","t")),edges[:1])
        self.assertFalse(probes.reachable(edges,"a","t"))
        self.assertFalse(list(probes.direction_checks([*edges,Edge("a","t","if","E01")],"a","t")))

    def test_edge_sensitivity_distinguishes_a_cut_and_a_conditional_bypass(self):
        a = Edge("guide", "stage", "seen", "E01")
        b = Edge("stage", "frame", "if", "E02")
        c = Edge("guide", "frame", "if", "E03")
        d = Edge("frame", "guide", "seen", "E04")
        self.assertEqual(list(probes.pivotal([a,b,d], "guide", "frame")), [("CUT", a), ("CUT", b)])
        self.assertEqual(list(probes.pivotal([a,b,c,d], "guide", "frame")), [])

    def test_unknown_edge_never_stands_in_for_two_unknowns_or_a_blocked_edge(self):
        a = Edge("guide", "stage", "unknown", "E01")
        b = Edge("stage", "frame", "seen", "E02")
        self.assertEqual(list(probes.pivotal([a,b], "guide", "frame")), [("GAP", a)])
        self.assertFalse(probes.reachable([a,b], "guide", "frame"))
        for tag in ["blocked", "unknown"]:
            hidden = Edge("stage", "frame", tag, "E02")
            self.assertFalse(list(probes.pivotal([a,hidden], "guide", "frame")))

    def test_state_separation_and_source_hints(self):
        top = LINKS + "\napply\tguide\tstage\tseen\tE01\tsupported\nreset\tstage\tframe\tif\tE02\thypothesis"
        review = probes.prompts(FOC, top, SRC)
        self.assertTrue(any(r.startswith("PAIR [E03]") for r in review))
        self.assertTrue(any(r.startswith("UNLINKED [E04]") for r in review))
        self.assertFalse(any(r.startswith(("CUT", "GAP")) for r in review))
        self.assertEqual(sum(r.startswith("INCOMPLETE") for r in review), 2)
        self.assertFalse(probes.prompts(FOCUS + "\nunknown\t-\t-\t-\t-\tE01\tno model", LINKS, SRC))

    def test_text_similarity_neither_invents_a_source_nor_displays_dimensions(self):
        lines = {"E01": "E01 活动部件一端", "E02": "E02 活动部件 999.9 mm", "E03": "E03 端面"}
        self.assertEqual(list(probes.related_sources(lines, {"E01"})), [("E01", "E02")])
        state = LINKS + "\nwork\tguide\tstage\tseen\tE01\tcontact"
        answers = probes.prompts(FOC, state, lines)
        self.assertFalse(any("999" in s for s in answers))
        self.assertTrue(any("RECHECK " in s for s in answers))
        self.assertEqual(probes.mentions({"柱", "销轴", "销轴基座", "clip"}, "销轴基座 clip_extra"), {"销轴基座"})

    def test_screen_not_visible_to_author_selfcheck(self):
        links = LINKS + "\nlive\tguide\tstage\tseen\tE01\ta\nlive\tstage\tframe\tif\tE02\tb"
        sample = {"main.md":"\n".join(SRC.values()), "study.md":"trace [E01]",
                  "links.tsv":links, "focus.tsv":FOC}
        self.assertEqual(study_gate.evaluate("B", sample), [])
        self.assertEqual(sum(r.startswith("CUT") for r in study_gate.evaluate("B", sample, screen=True)), 2)


if __name__ == "__main__":
    unittest.main()
