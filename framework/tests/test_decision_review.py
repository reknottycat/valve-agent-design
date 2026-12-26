"""Public WF controls, using the original belt-drive example. No product answer key."""
from contextlib import redirect_stdout
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"framework/tools"))
import decision_review as d
import engineering_workflow as wf
import engineering_lessons as lessons
import research_scope as scope
import research_providers as provider
import research_actions as worker

DEMO=ROOT/"research/wf-001/entry"
SCOPE="RevA\tloaded\twheel\tcontact\treadback"


def trial(key="AX", node="Catch", cost="local", access="ready", a="touch", b="free"):
    return "\t".join((node,key,cost,access,SCOPE,a,b,"不承载","核验受力","改查间隙"))


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.case=self.folder/"case"
        self.case.mkdir()
        for f in ("first.tsv","tasks.tsv","later.md","challenge.tsv","update.tsv"):
            shutil.copyfile(DEMO/"records"/f,self.case/f)
        (self.case/"main.md").write_text((DEMO/"change.md").read_text())
        (self.folder/"verification").mkdir()

    def plan(self,*rows):
        (self.case/"trials.tsv").write_text("\n".join((d.TRIALS,*rows))+"\n")

    def read(self,*rows):
        lines=[d.READINGS]
        extra=[]
        for i,(name,value,identity) in enumerate(rows):
            quote=f"对照记录字母{chr(65+i)}"
            extra.append(quote)
            src=self.folder/"verification"/f"raw{i}.txt"
            src.write_text(quote)
            lines.append("\t".join((name,identity,value,src.name,sha256(src.read_bytes()).hexdigest(),quote)))
        (self.case/"readings.tsv").write_text("\n".join(lines)+"\n")
        (self.case/"later.md").write_text((DEMO/"records/later.md").read_text()+"\n"+"\n".join(extra))

    def rows(self,stage):
        return {r["probe"]:r for r in csv.DictReader(StringIO(d.review(self.folder,stage)),delimiter="\t")}

    def test_cost_diagnostic_power_and_dependencies(self):
        self.plan(trial("U","Catch","existing",a="touch,slip"),
                  trial("M","Catch","existing",a="touch,slip",b="slip"),
                  trial("Expensive",cost="facility"),trial("Dependent","Bend"),
                  trial("Other","Place"),trial("No","Seat",access="permission"),
                  trial("Stop","Seat",a="free"))
        r=self.rows("first")
        self.assertEqual(r["U"]["order"],"FIRST_REVIEW")
        self.assertEqual(r["Expensive"]["order"],"ALTERNATIVE")
        self.assertEqual(r["Dependent"]["order"],"DEPENDENT")
        self.assertEqual(r["Other"]["order"],"PARALLEL")
        self.assertEqual(r["M"]["power"],"OVERLAP")
        self.assertEqual(r["No"]["next"],"HOLD_PERMISSION")
        self.assertEqual(r["Stop"]["next"],"STOP_LOW_VALUE")
        self.assertEqual(self.rows("impact")["U"]["next"],"WAIT_EVIDENCE")

    def test_changed_scope_uncertainty_and_mixed_outcomes(self):
        self.plan(trial(a="touch,slip",b="free,slip"))
        for value,outcome in (("slip","SWITCH_METHOD"),("unknown","HOLD_EVIDENCE"),
                              ("touch","CONTINUE_REVIEW"),("free","SWITCH_REVIEW"),
                              ("unmodeled","REOPEN_BOTH")):
            self.read(("AX",value,SCOPE))
            self.assertEqual(self.rows("impact")["AX"]["next"],outcome)
        self.read(("AX","touch",SCOPE.replace("RevA","RevB")))
        self.assertEqual(self.rows("impact")["AX"]["finding"],"SCOPE_MISMATCH")
        self.read(("AX","free",SCOPE),("AX","touch",SCOPE))
        self.assertEqual(self.rows("impact")["AX"]["next"],"HOLD_AND_REOPEN")
        self.plan(trial(),trial("Other"))
        self.read(("AX","free",SCOPE),("Other","touch",SCOPE))
        self.assertEqual(self.rows("impact")["Other"]["finding"],"CONFLICTING_OBSERVATIONS")

    def test_raw_drift_and_unchallenged_branch(self):
        self.plan(trial(node="Place"))
        self.read(("AX","free",SCOPE))
        with self.assertRaisesRegex(ValueError,"UNREVIEWED_COUNTEREXAMPLE"):
            self.rows("update")
        (self.folder/"verification/raw0.txt").write_text("另一份数据")
        with self.assertRaisesRegex(ValueError,"UNBOUND_OBSERVATION"):
            self.rows("impact")

    def test_new_evidence_never_hides_a_prior_reopening(self):
        self.plan(trial(node="Place"))
        for other in [("AX","touch",SCOPE.replace("RevA","RevB")),("AX","unknown",SCOPE)]:
            self.read(("AX","free",SCOPE),other)
            self.assertEqual(self.rows("impact")["AX"]["next"],"HOLD_AND_REOPEN")
            with self.assertRaisesRegex(ValueError,"UNREVIEWED_COUNTEREXAMPLE"):
                self.rows("update")
        self.plan(trial(node="Place",a="touch",b="touch"))
        self.read(("AX","free",SCOPE))
        self.assertEqual(self.rows("impact")["AX"]["next"],"REOPEN_BOTH")
        with self.assertRaisesRegex(ValueError,"UNREVIEWED_COUNTEREXAMPLE"):
            self.rows("update")

    def test_replay_projects_observed_roots_even_on_verify_and_rechecks_originals(self):
        self.plan(trial(node="Place"))
        self.read(("AX","free",SCOPE))
        f=self.case/"update.tsv"
        f.write_text(f.read_text().replace("Place\tkeep","Place\tverify"))
        (self.folder/"decision.sha256").write_text(wf.implementation(wf.DECIDER))
        for stage in wf.STAGES:
            seal=wf.core_seal(self.case,stage)
            (self.folder/f"{stage}.pin").write_text(seal)
            (self.folder/f"decision-{stage}.tsv").write_text(d.review(self.folder,stage))
            projection=wf.audit(self.folder,stage,seal,False)
        rows={r["id"]:r for r in csv.DictReader(StringIO(projection),delimiter="\t")}
        self.assertEqual(rows["Place"]["audit"],"REOPEN")
        self.assertIn("Place",rows["Choice"]["reopen_roots"].split(","))
        self.assertEqual(rows["Datum"]["audit"],"UNCHALLENGED")
        self.assertEqual(lessons.flag(self.folder),2)
        lessons.capture(self.folder)
        self.assertIn("Place",{r["node"] for r in lessons.read(self.folder/"lessons.tsv")})
        # A reuse request never obtains a fresh call to cover for lost evidence.
        for n in ("request.md","route.tsv","consult.tsv","implementation.sha256","instructions.md"):
            (self.folder/n).write_text("fixed inputs\n")
        (self.folder/"start.sha256").write_text(wf.manifest(self.folder))
        (self.folder/"r1.research").touch()
        cfg=dict(mode="auto",state="REUSE",previous=str(self.folder),key="job",version="v",round="1")
        (self.folder/"verification/raw0.txt").write_text("changed")
        with patch.object(worker.ledger,"info",return_value=cfg), patch.object(
                worker.ledger,"home",return_value=self.folder), patch.object(
                wf,"prior_identity",return_value="job"), self.assertRaisesRegex(ValueError,"UNBOUND_OBSERVATION"):
            worker.reuse(wf,self.folder)

    def test_low_value_filtered_before_transport_and_sr_not_revived(self):
        self.plan(trial(a="free"),trial("Support","Seat"))
        (self.folder/"decision.sha256").write_text("present")
        (self.folder/"decision-first.tsv").write_text(d.review(self.folder,"first"))
        q,s,focus=worker.prioritize(wf,self.folder,[("Catch","first")],
                                    [("Catch","search","x","y"),("Seat","REUSE_EVIDENCE","z","x")])
        self.assertEqual((q,s[0][1],s[1][1],focus),([],"NO_CONTRAST","REUSE_EVIDENCE",None))

    def test_off_preserves_main_precommit_and_detects_late_insert(self):
        state=StringIO()
        request=self.folder/"original.md"
        request.write_text((DEMO/"change.md").read_text()+"\n关闭额外咨询。\n")
        job=self.folder/"normal"
        with redirect_stdout(state):
            wf.intake(job,request,[],None,"local",None)
            self.assertEqual(wf.consult.info(job)["mode"],"off")
            for name in ("first.tsv","tasks.tsv"):
                shutil.copyfile(self.case/name,job/"case"/name)
            wf.advance(job,False,None)
            self.assertIn("COMPARE_BEFORE_TEST",(job/"decision-first.tsv").read_text())
            self.plan(trial())
            shutil.copyfile(self.case/"trials.tsv",job/"case/trials.tsv")
            with self.assertRaisesRegex(ValueError,"LATE_DECISION_FILE"):
                wf.advance(job,False,None)

    def test_full_auto_extra_seal_and_integrity(self):
        self.plan(trial())
        seal=wf.execute(wf.SEAL,"--case",self.case,"--stage","first").strip()
        self.assertIn("trials.tsv",(self.case/"first.sha256").read_text())
        self.read(("AX","free",SCOPE))
        wf.execute(wf.SEAL,"--case",self.case,"--stage","impact","--prior-sha256",seal)
        self.assertIn("readings.tsv",(self.case/"impact.sha256").read_text())
        self.plan(trial(cost="facility"))
        with self.assertRaisesRegex(ValueError,"STALE_OR_MISSING"):
            wf.audit(self.folder,"first",seal,True)

    def _resume_projection(self):
        (self.folder/"decision.sha256").write_text(wf.implementation(wf.DECIDER))
        for stage in wf.STAGES:
            seal = wf.core_seal(self.case, stage)
            (self.folder/(stage + ".pin")).write_text(seal)
            (self.folder/("decision-" + stage + ".tsv")).write_text(d.review(self.folder, stage))
            (self.folder/(stage + ".tsv")).write_text(wf.audit(self.folder, stage, seal, False))
        with patch.object(wf, "_recorded_inputs", return_value={"key":"a"*64, "version":"b"*64, "mode":"off"}):
            outcome = wf.collect_outcome(self.folder, receipts={}, history=[], verified=True)
        return outcome, {r["issue"]:r for r in outcome["pending"]}

    def test_reviewed_probe_and_prerequisite_do_not_spawn_repeat_work(self):
        self.plan(trial("Done", "Seat"), trial("Need", "Catch", access="needs_input"))
        self.read(("Done", "free", SCOPE))
        outcome, rows = self._resume_projection()
        self.assertIn("Seat", outcome["engineering"]["unresolved"])
        self.assertEqual(rows["Seat"]["_state"], "WAIT_REVIEW")
        self.assertFalse(rows["Seat"]["_eligible"])
        self.assertIn("TESTED_PROBE_NEEDS_DISPOSITION", rows["Seat"]["_flags"])
        self.assertNotEqual(rows["Seat"]["action"], "查两座反力符号和座体约束")

    def test_ready_unperformed_contrast_is_not_swallowed_by_completed_probe(self):
        self.plan(trial("Done", "Seat"), trial("New", "Seat", a="slip", b="free"))
        self.read(("Done", "free", SCOPE))
        _, rows = self._resume_projection()
        self.assertEqual(rows["Seat"]["_state"], "OPEN")
        self.assertTrue(rows["Seat"]["_eligible"])

    def test_waiting_prerequisite_holds_unprobed_dependent_option(self):
        self.plan(trial("Need", "Seat", access="needs_input"))
        _, rows = self._resume_projection()
        self.assertEqual(rows["Seat"]["_state"], "WAIT_EVIDENCE")
        self.assertEqual(rows["Access"]["_state"], "WAIT_EVIDENCE")
        self.assertFalse(rows["Access"]["_eligible"])
        self.assertIn("Seat", rows["Access"]["depends"])

    def test_numerical_paths_and_true_mechanical_mixed_requests(self):
        request="切换到瞬态，选择辨别路径"
        fields=[("flow","用速度场与面通量定位湍流问题")]
        tags=scope.topics(request,fields)
        self.assertEqual(tags[:2],["flux_balance","flow"])
        self.assertFalse({"access","constraint","vibration"}&set(tags))
        tags=scope.topics(request,fields+[("s","振动是否引起支撑碰撞")])
        self.assertTrue({"access","constraint","vibration"}<=set(tags))
        q="刀杆夹具运动中如何检测碰撞"
        self.assertIn("主动选刀",provider.method_question(scope.topics(q,[("a",q)])))
        q="不同工序中探针球心位置如何影响检验覆盖"
        self.assertIn("实际量测",provider.method_question(scope.topics(q,[("b",q)])))
        q="内孔离散点测量分布对圆度检验的影响"
        self.assertEqual(provider.select(scope.topics(q,[("b",q)])),("TEXT",provider.CIRCLE))
        q="流体在圆柱尾流的时间采样"
        self.assertNotIn("circular_sampling",scope.topics(q,[("b",q)]))

    def test_coordinated_user_restrictions_and_double_negative(self):
        for order in ("请复核间隙，禁止联网、禁止次级模型咨询。","禁止联网和调用次级模型。",
                      "不允许外部公开资料搜索和次级模型咨询。","no web search or model advice"):
            self.assertTrue(wf.user_stops(order,"public"),order)
            self.assertTrue(wf.user_stops(order,"model"),order)
            self.assertFalse(wf.user_stops(order),order)
        self.assertFalse(wf.user_stops("不得关闭公开检索和次级模型咨询。","model"))
        self.assertFalse(wf.user_stops("关闭公开搜索和模型复核是否可行？","public"))
        self.assertFalse(wf.user_stops("只读核查，禁止付费和外传。","public"))

class RevisionInputTests(unittest.TestCase):
    """Plan line 35: what to change, why, and what stays untouched."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.case = self.folder / "case"
        self.case.mkdir()
        for f in ("first.tsv", "tasks.tsv", "later.md", "challenge.tsv", "update.tsv"):
            shutil.copyfile(DEMO / "records" / f, self.case / f)
        (self.case / "main.md").write_text((DEMO / "change.md").read_text())
        (self.folder / "verification").mkdir()

    def plan(self, *rows):
        (self.case / "trials.tsv").write_text("\n".join((d.TRIALS, *rows)) + "\n")

    def read(self, *rows):
        lines = [d.READINGS]
        extra = []
        for i, (name, value, identity) in enumerate(rows):
            quote = "对照记录字母" + chr(65 + i)
            extra.append(quote)
            src = self.folder / "verification" / ("raw" + str(i) + ".txt")
            src.write_text(quote)
            lines.append("\t".join((name, identity, value, src.name,
                                     sha256(src.read_bytes()).hexdigest(), quote)))
        (self.case / "readings.tsv").write_text("\n".join(lines) + "\n")
        (self.case / "later.md").write_text((DEMO / "records/later.md").read_text() + "\n" +
                                            "\n".join(extra))

    def rows(self):
        return {row["node"]: row for row in d.revision_inputs(self.folder, "impact")}

    def test_earliest_premise_is_the_first_changed_ancestor(self):
        self.plan(trial("AX", "Bend"), trial("SEAT", "Seat"))
        self.read(("AX", "free", SCOPE), ("SEAT", "free", SCOPE))
        rows = self.rows()
        self.assertEqual(rows["Bend"]["change"], "YES")
        self.assertEqual(rows["Bend"]["earliest_premise"], "Bend")
        # The seat hangs on the bend. The premise to reopen first is the bend,
        # not the seat and not every ancestor.
        self.assertEqual(rows["Seat"]["change"], "YES")
        self.assertEqual(rows["Seat"]["earliest_premise"], "Bend")
        self.assertIn("SEAT", rows["Seat"]["counterexample"])

    def test_unchanged_items_state_why_they_are_kept(self):
        self.plan(trial("AX", "Bend"), trial("SEAT", "Seat"))
        self.read(("AX", "free", SCOPE), ("SEAT", "free", SCOPE))
        rows = self.rows()
        untouched = [row for row in rows.values() if row["change"] == "NO"]
        self.assertTrue(untouched)
        for row in untouched:
            self.assertTrue(row["unchanged_keep_reason"])
            self.assertTrue(row["unchanged_keep_reason"].startswith("UNCHANGED_"))
            self.assertEqual(row["earliest_premise"], "-")
        # The place is not downstream of the changed node.
        self.assertIn("UNCHANGED_NO_COUNTEREXAMPLE", rows["Place"]["unchanged_keep_reason"])
        # The catch hangs on the changed bend, so it is kept with that reason.
        self.assertIn("UNCHANGED_DOWNSTREAM", rows["Catch"]["unchanged_keep_reason"])

    def test_one_action_vocabulary_covers_three_word_lists(self):
        for name in ("SWITCH_METHOD", "REOPEN_PREMISE", "HOLD_EVIDENCE"):
            self.assertIn(name, d.ACTION_SEMANTICS)
        self.assertEqual(d.canonical_action("CHALLENGE_PREMISE"), "REOPEN_PREMISE")
        self.assertEqual(d.canonical_action("BOTH_COMPATIBLE"), "SWITCH_METHOD")
        self.assertEqual(d.canonical_action("change"), "REOPEN_PREMISE")
        self.assertEqual(d.canonical_action("keep"), "HOLD_EVIDENCE")
        self.assertEqual(d.canonical_action("drop"), "STOP_LOW_VALUE")
        self.assertEqual(d.canonical_action("something else"), "UNKNOWN_ACTION")
        for family, _meaning, _evidence in d.ACTION_SEMANTICS.values():
            self.assertIn(family, {"CHANGE", "HOLD", "STOP", "REVIEW", "KEEP"})

    def test_an_unknown_hold_word_is_reported_and_never_guessed(self):
        for name in ("HOLD_WHATEVER", "HOLD_", "WAIT_WHATEVER", "HOLD_EVIDENCE_X"):
            self.assertEqual(d.canonical_action(name), "UNKNOWN_ACTION", name)
        for name in ("HOLD_EVIDENCE", "HOLD_PERMISSION", "HOLD_NEEDS_INPUT",
                     "HOLD_CONFLICT", "WAIT_EVIDENCE"):
            self.assertEqual(d.canonical_action(name), name, name)

    def test_every_report_action_maps_into_the_vocabulary(self):
        self.plan(trial("AX", "Bend"))
        self.read(("AX", "free", SCOPE))
        for line in d.review(self.folder, "impact").rstrip("\n").split("\n")[1:]:
            action = line.split("\t")[9]
            self.assertNotEqual(d.canonical_action(action), "UNKNOWN_ACTION", action)

    def test_proposed_events_are_drafts_not_registered_events(self):
        self.plan(trial("AX", "Bend"))
        self.read(("AX", "free", SCOPE))
        rows = d.revision_inputs(self.folder, "impact")
        body, proposed = d.proposed_events(rows)
        # No review issue is known here, so no event may be proposed.
        self.assertEqual(proposed, [])
        self.assertEqual(body.count("\n"), 1)
        self.assertIn("issue", body.split("\n")[0])

    def test_one_row_per_node_and_only_contrary_probes_trigger_changes(self):
        self.plan(trial("Good", "Bend"), trial("Hold", "Bend", access="permission"),
                  trial("Overlap", "Place", a="touch,slip", b="slip,free"),
                  trial("SeatTest", "Seat"))
        self.read(("Good", "touch", SCOPE), ("Overlap", "slip", SCOPE),
                  ("SeatTest", "free", SCOPE))
        raw = d.revision_inputs(self.folder)
        self.assertCountEqual([r["node"] for r in raw], d.graph(self.case)[0])
        rows = {r["node"]: r for r in raw}
        self.assertEqual([n for n in rows if rows[n]["change"] == "YES"], ["Seat"])
        self.assertEqual(rows["Seat"]["earliest_premise"], "Seat")
        self.assertEqual(rows["Seat"]["counterexample"], "SeatTest")
        self.assertIn("右座载荷", rows["Seat"]["why"])
        self.assertIn("HOLD_PERMISSION", rows["Bend"]["why"])
        self.assertEqual(rows["Place"]["action"], "SWITCH_METHOD")
        self.assertEqual(rows["Place"]["affected"], "-")
        self.assertEqual(rows["Seat"]["affected"], "Brace,Access,Choice")
        self.assertIn("UNCHANGED_DOWNSTREAM", rows["Choice"]["unchanged_keep_reason"])
        self.assertEqual(d.canonical_action("CHALLENGE_RIVAL"), "CONTINUE_REVIEW")

    def test_conflict_keeps_the_counterexample_but_does_not_relabel_support(self):
        self.plan(trial("For", "Bend"), trial("Against", "Bend"))
        self.read(("For", "touch", SCOPE), ("Against", "free", SCOPE))
        row = self.rows()["Bend"]
        self.assertEqual(row["action"], "HOLD_AND_REOPEN")
        self.assertEqual(row["counterexample"], "Against")
        self.assertIn("For", row["why"])
        self.assertIn("Against", row["why"])

    def test_trace_only_updates_include_changed_options_and_converging_pick(self):
        impact = self.rows()
        self.assertIn("Catch", impact["Brace"]["unchanged_keep_reason"])
        self.assertNotIn("Catch", impact["Access"]["unchanged_keep_reason"])
        self.assertFalse(any(r["change"] == "YES" for r in impact.values()))
        updates = {r["node"]: r for r in d.revision_inputs(self.folder, "update")}
        self.assertEqual({n for n,r in updates.items() if r["change"] == "YES"},
                         {"Catch", "Brace", "Choice"})
        self.assertEqual(updates["Choice"]["earliest_premise"], "Catch")
        self.assertEqual(updates["Seat"]["action"], "WAIT_EVIDENCE")
        self.assertEqual(updates["Place"]["change"], "NO")

    def test_issue_mapping_requires_a_unique_reference_not_a_substring(self):
        with (self.folder/"issues.tsv").open("w") as stream:
            print(d.ISSUES, file=stream)
            for code, area in (("ER-1", "运动,检验"), ("ER-10", "装夹,检验")):
                print(code,"title","P0","J","B","B","cause",area,"before","blocker",
                      "next","accept", sep="\t", file=stream)
        matches = d.issue_map(self.folder, {"a":"运动视频的校验", "b":"检验",
                              "c":"ER-10 运动与装夹", "d":"ER-1 和 ER-10", "e":"装夹"})
        self.assertEqual(matches, {"c":"ER-10","e":"ER-10"})

    def test_an_author_edit_does_not_file_a_repeat_return_without_a_counterexample(self):
        with (self.folder/"issues.tsv").open("w") as stream:
            print(d.ISSUES, file=stream)
            print("ER-1","title","P0","J","B","B","cause","检验","before","blocker",
                  "next","accept", sep="\t", file=stream)
        first = self.case/"first.tsv"
        first.write_text(first.read_text().replace("若在新带轮处", "ER-1 若在新带轮处"))
        self.plan(trial())
        self.read(("AX","touch",SCOPE))
        rows = d.revision_inputs(self.folder,"update",records=self.folder)
        self.assertEqual(d.proposed_events(rows)[1], [])
        self.read(("AX","free",SCOPE))
        rows = d.revision_inputs(self.folder,"update",records=self.folder)
        event, = d.proposed_events(rows)[1]
        self.assertEqual((event["issue"], event["counterexample"]), ("ER-1", "AX"))
        self.assertIn("Catch", event["summary"])
        self.assertIn("Brace", event["summary"])

    def test_revision_rechecks_staged_inputs_and_never_reads_later_stages_early(self):
        self.plan(trial("AX", "Bend"))
        self.read(("AX", "free", SCOPE))
        (self.folder/"decision.sha256").write_text(wf.implementation(wf.DECIDER))
        for stage in ("first","impact"):
            seal = wf.core_seal(self.case,stage)
            (self.folder/f"{stage}.pin").write_text(seal)
            (self.folder/f"decision-{stage}.tsv").write_text(d.review(self.folder,stage))
        self.assertEqual(self.rows()["Bend"]["change"], "YES")
        (self.case/"challenge.tsv").write_text("replaced")
        self.assertFalse(any(r["change"] == "YES" for r in d.revision_inputs(self.folder, "first")))
        with self.assertRaisesRegex(ValueError,"STALE_OR_MISSING"):
            self.rows()
        with self.assertRaisesRegex(ValueError,"BAD_STAGE"):
            d.revision_inputs(self.folder, "typo")
