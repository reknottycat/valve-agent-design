"""A failed attempt may become a lesson candidate. Never a requirement."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import archive_index
import engineering_lessons as el

ISSUE = "id\ttitle\tlevel\ttask\treturnTo\towner\tcause\timpact\tbefore\tblocker\tnext\taccept"
EVENT = "id\tissue\twhen\taction\tactor\trevision\timpact\tevidence\tsummary"
PEOPLE = "id\tname\trole"
TASK = "id\ttitle\towner\tstatus\twork\tinputs\toutputs\tblocker\tnext\trecipient\taccept\tupdated\tdepends\tlinks"
SOURCE = "id\tlabel\tpath\tsha256"
WHEN = "2026-01-02T03:04:05+00:00"


def ledger(folder, actions):
    """One issue, one task, one source and the given event sequence."""
    (folder / "issues.tsv").write_text(
        ISSUE + "\nER-A\t刀具总成\tP0\tT1\tT1\t周工\t同一根因\t装夹\t原值\t缺同版实测\t按原问题号改版\t独立复审签认\n",
        encoding="utf-8")
    (folder / "events.tsv").write_text(
        EVENT + "\n" + "".join(row + "\n" for row in actions), encoding="utf-8")
    (folder / "people.tsv").write_text(
        PEOPLE + "\nP1\t林工\tlead\nP2\t周工\tengineer\nP3\t吴工\treviewer\n", encoding="utf-8")
    (folder / "tasks.tsv").write_text(
        TASK + "\nT1\t刀具复核\t周工\t在做\t复核\t刀册\t改版\t缺实测\t改版\t吴工\t签认\t" + WHEN +
        "\t-\t-\n", encoding="utf-8")
    (folder / "sources.tsv").write_text(
        SOURCE + "\ns1\t原件\tdocs/a.md\t" + "a" * 64 +
        "\ns2\t改版\tdocs/b.md\t" + "b" * 64 +
        "\ns3\t复查\tdocs/c.md\t" + "c" * 64 + "\n", encoding="utf-8")


def found():
    return "E1\tER-A\t" + WHEN + "\tFOUND\tP1\tR1\t装夹\ts1\t发现干涉"


def returned():
    return "E2\tER-A\t2026-01-02T04:00:00+00:00\tRETURN\tP1\tR1\t装夹\ts1\t证据不足退回"


def changed():
    return "E3\tER-A\t2026-01-02T05:00:00+00:00\tCHANGE\tP2\tR2\t装夹\ts2\t另存候选并改版"


def submitted():
    return "E4\tER-A\t2026-01-02T06:00:00+00:00\tSUBMIT\tP2\tR2\t装夹\ts2,s3\t交回新版与复查"


class CandidateTests(unittest.TestCase):
    def test_failed_issue_becomes_one_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            rows, problems = el.harvest_from_records(folder)
            self.assertEqual(problems, [])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["node"], "ER-A")
            self.assertEqual(rows[0]["disposition"], "RETURN")
            self.assertEqual(rows[0]["state"], "CANDIDATE_ONLY")
            self.assertEqual(rows[0]["opposite"], "独立复审签认")
            self.assertEqual(rows[0]["boundary"], "缺同版实测")
            self.assertIn("s1", rows[0]["evidence"])

    def test_same_title_with_new_evidence_cannot_reuse_the_old_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            def candidate(text):
                (folder/"evidence.md").write_text(text)
                (folder/"sources.tsv").write_text(
                    SOURCE + "\ns1\t原件\tevidence.md\t" + el.digest(text.encode()) + "\n")
                rows, problems = el.harvest_from_records(folder, folder)
                self.assertFalse(problems)
                return rows[0]["fingerprint"]
            first = candidate("第一轮观察")
            self.assertEqual(first, candidate("第一轮观察"))
            self.assertNotEqual(first, candidate("第二轮观察"))

    def test_waiting_item_is_not_a_failure_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned(), changed(), submitted()])
            rows, problems = el.harvest_from_records(folder)
            self.assertEqual(problems, [])
            self.assertEqual(rows, [])

    def test_candidate_never_closes_the_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            rows, _ = el.harvest_from_records(folder)
            self.assertTrue(all(row["state"] == "CANDIDATE_ONLY" for row in rows))
            self.assertNotIn("CLOSED", {row["state"] for row in rows})


class ShareTests(unittest.TestCase):
    def test_three_controls_are_required(self):
        self.assertIn("MISSING_CONTROLS", el.share_controls([]))
        self.assertIn("MISSING_CONTROLS", el.share_controls(
            [{"kind": "prior", "product": "A", "expected": "HIT"}]))

    def test_second_product_must_differ(self):
        examples = [{"kind": "prior", "product": "A", "expected": "HIT"},
                    {"kind": "transfer", "product": "A", "expected": "HIT"},
                    {"kind": "negative", "product": "B", "expected": "SKIP"}]
        self.assertIn("SAME_PRODUCT", el.share_controls(examples))

    def test_unrelated_control_must_stay_silent(self):
        examples = [{"kind": "prior", "product": "A", "expected": "HIT"},
                    {"kind": "transfer", "product": "B", "expected": "HIT"},
                    {"kind": "negative", "product": "C", "expected": "HIT"}]
        self.assertIn("FALSE_TRIGGER", el.share_controls(examples))

    def test_expected_results_are_not_observations(self):
        examples = [{"kind": "prior", "product": "A", "expected": "HIT"},
                    {"kind": "transfer", "product": "B", "expected": "HIT"},
                    {"kind": "negative", "product": "C", "expected": "SKIP"}]
        self.assertEqual(el.share_controls(examples), [])
        report = el.shareability({"node": "ER-A", "fingerprint": "f"}, examples)
        self.assertEqual(report["state"], "BLOCKED")
        self.assertNotIn("PASS", report["gates"].values())
        self.assertEqual(report["decision"], "HUMAN_REQUIRED")

    def test_replay_both_products_and_negative_before_review(self):
        import manufacturing_review as proc
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            examples = []
            for n, kind in enumerate(("prior", "transfer", "negative")):
                order = root / (kind + ".md")
                order.write_text("请评估加工方案" if n < 2 else "整理表格格式")
                motion = root / (kind + ".tsv")
                if n < 2:
                    motion.write_text("\t".join(proc.HEADER) + "\n" +
                                      "r\tv\t退刀\t刀柄\tsolid\t0\t1\t0\t1\t" +
                                      str(n+2) + "\t0\t0\t2\t1\t实测\n")
                examples.append(dict(kind=kind, product=str(n), order=order.name,
                                     segments=motion.name if n < 2 else "-", method=el.PROFILE,
                                     expected="GEOMETRIC_CONFLICT" if n < 2 else "SKIP"))
            def result():
                return el.shareability({"node":"I", "fingerprint":"f"}, examples, workspace=root)
            self.assertEqual(result()["state"], "READY_FOR_HUMAN_DECISION")
            self.assertEqual(result()["decision"], "HUMAN_REQUIRED")
            examples[1]["segments"] = examples[0]["segments"]
            self.assertEqual(result()["state"], "BLOCKED")
            examples[1]["segments"] = "transfer.tsv"
            examples[1]["expected"] = "CLEAR_SECTION_ONLY"
            self.assertEqual(result()["gates"]["unseen_product"], "FAIL")
            examples[1]["expected"] = "GEOMETRIC_CONFLICT"
            order.write_text("请评估加工方案")
            self.assertEqual(result()["gates"]["unrelated_control"], "FAIL")
            examples[0]["order"] = "../out-of-scope.md"
            self.assertEqual(result()["state"], "BLOCKED")

    def test_without_controls_every_gate_is_unknown(self):
        report = el.shareability({"node": "ER-A", "fingerprint": "f"}, [])
        self.assertEqual(report["state"], "BLOCKED")
        self.assertEqual(set(report["gates"].values()), {"UNKNOWN"})


class ArchiveTests(unittest.TestCase):
    def test_issue_reaches_its_own_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            rows, problems = archive_index.build(folder)
            self.assertEqual(problems, [])
            self.assertTrue(rows)
            self.assertEqual({row["issue"] for row in rows}, {"ER-A"})
            self.assertEqual({row["category"] for row in rows}, {"EVIDENCE"})

    def test_unverified_event_files_cannot_seed_a_lesson(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            self.assertTrue(archive_index.build(folder, workspace=tmp)[1])
            rows, problems = el.harvest_from_records(folder, workspace=tmp)
            self.assertEqual(rows, [])
            self.assertTrue(problems)

    def test_map_cannot_follow_a_link_outside_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "work"
            folder.mkdir()
            ledger(folder, [found(), returned()])
            (folder / "alias").symlink_to(root, target_is_directory=True)
            (folder / "archive-map.tsv").write_text(
                "issue\tcategory\tref\tpath\tsha256\twhen\tnote\nER-A\tMODEL\tm1\talias/model.step\t-\t" +
                WHEN + "\t-\n")
            with self.assertRaisesRegex(ValueError, "outside"):
                archive_index.build(folder, workspace=folder)

    def test_communication_hash_is_the_indexed_message_not_the_entire_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            (folder / "docs").mkdir()
            (folder / "docs/a.md").write_bytes(b"a")
            (folder / "sources.tsv").write_text(SOURCE + "\ns1\t原件\tdocs/a.md\t" + el.digest(b"a") + "\n")
            archive = folder / "archive"
            comm = archive / "communications"
            comm.mkdir(parents=True)
            msg = "收到"
            sha = el.digest(msg.encode())
            (comm / "消息索引.tsv").write_text("\t".join(archive_index.MESSAGES.split())+"\n" +
                "M1\tthread\tturn\t" + WHEN + "\t" + WHEN + "\tmsg\t委托\tM.txt\t" + sha + "\n")
            transcript = comm / "M.txt"
            transcript.write_text("来源会话 thread\n\n" + "─"*46 + "\n【M1】 委托　" +
                WHEN + " 至 " + WHEN + "\n回合 turn　记录 msg\n\n" + msg + "\n")
            (folder / "archive-map.tsv").write_text(
                "issue\tcategory\tref\tpath\tsha256\twhen\tnote\nER-A\tCOMMUNICATION\tM1\t" +
                "archive/communications/M.txt\t" + sha + "\t" + WHEN + "\t-\n")
            self.assertEqual(archive_index.build(folder, tmp, archive)[1], [])
            transcript.write_text(transcript.read_text().replace("收到", "未收到"))
            self.assertTrue(archive_index.build(folder, tmp, archive)[1])

    def test_unknown_issue_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            (folder / "archive-map.tsv").write_text(
                "issue\tcategory\tref\tpath\tsha256\twhen\tnote\nER-Z\tMODEL\tm1\tdocs/a.md\t-\t" + WHEN +
                "\t-\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                archive_index.build(folder)

    def test_registered_row_is_kept_and_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            (folder / "archive-map.tsv").write_text(
                "issue\tcategory\tref\tpath\tsha256\twhen\tnote\nER-A\tFAILURE\tf1\tdocs/missing.md\t-\t" + WHEN +
                "\t一次失败\n", encoding="utf-8")
            rows, problems = archive_index.build(folder, workspace=tmp)
            self.assertTrue(any("missing" in problem for problem in problems))
            self.assertIn("FAILURE", {row["category"] for row in rows})

    def test_communication_is_reported_when_it_cannot_be_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ledger(folder, [found(), returned()])
            (folder / "archive-map.tsv").write_text(
                "issue\tcategory\tref\tpath\tsha256\twhen\tnote\nER-A\tCOMMUNICATION\tT99-M0001\tdocs/a.md\t-\t" + WHEN +
                "\t-\n", encoding="utf-8")
            rows, problems = archive_index.build(folder, workspace=tmp)
            self.assertTrue(any("not verified" in problem for problem in problems))
            self.assertIn("COMMUNICATION", {row["category"] for row in rows})

    def test_unknown_communication_is_refused_when_the_index_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            archive = Path(tmp) / "archive"
            (archive / "communications").mkdir(parents=True)
            (archive / "communications" / "消息索引.tsv").write_text(
                "记录号\t会话ID\t回合ID\t回合开始\t回合结束\t原消息ID\t角色或收件线\t文件\t导出正文SHA256\n" +
                "T00-M0001\tthread\tturn\t2026-01-01T00:00:00+08:00\t2026-01-01T00:01:00+08:00\t-\t委托\tT00-M.txt\t" +
                "b" * 64 + "\n", encoding="utf-8")
            ledger(folder, [found(), returned()])
            (folder / "archive-map.tsv").write_text(
                "issue\tcategory\tref\tpath\tsha256\twhen\tnote\nER-A\tCOMMUNICATION\tT99-M0001\tdocs/a.md\t-\t" + WHEN +
                "\t-\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                archive_index.build(folder, workspace=tmp, archive=archive)


if __name__ == "__main__":
    unittest.main()
