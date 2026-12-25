"""Public WF-001 regressions. No product approval, network traffic or user ledger writes."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"framework/tools"))
import delivery_goals as dg
import engineering_workflow as wf

DEMO = ROOT/"research/wf-001/entry"
HEADER = (ROOT/dg.TEMPLATE).read_text().rstrip().split("\t")


def goal(**overrides):
    row = dict(zip(HEADER, ["DR-1", "B", "结构复核", "内部审图人", "图纸", "DWG", "PDF",
        "支座剖面和安装基准", "合同", "原委托第二条", "移除范本图签与作者信息", "同版原图与实开记录",
        "核对版次、反算孔距", "目录和截图", "基准变更重出并复测", "结构组", "无"], strict=True))
    return {**row, **overrides}


def write(path, *rows):
    path.write_text("\t".join(HEADER)+"\n"+"".join("\t".join(row[k] for k in HEADER)+"\n" for row in rows))
    return path


class Goals(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.path = self.home/dg.NAME
        self.run = self.home/"run"
        self.case = self.run/"case"
        self.request = self.home/"request.md"
        self.log = StringIO()
        for ctx in (redirect_stdout(self.log), patch.dict(os.environ, {})):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)
        for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
            os.environ.pop(variable, None)

    def data(self, *rows):
        return dg.load(write(self.path, *rows), ROOT)

    def start(self, text, goals=None):
        self.request.write_text(text)
        self.assertEqual(wf.intake(self.run, self.request, [], None, "public-demo", "", goals=goals), 0)

    def copy(self, stage):
        for name in wf.DRAFTS[stage]:
            shutil.copyfile(DEMO/"records"/name, self.case/name)

    def test_product_intake_before_first_and_editorial_control(self):
        for i, order in enumerate(("研发便携采集器。", "调研新型吊具。", "设计减速机轴承座。")):
            self.run = self.home/str(i)
            self.start(order+"\n关闭额外咨询。")
            self.assertEqual((self.run/"case"/dg.NAME).read_bytes(), (ROOT/dg.TEMPLATE).read_bytes())
            self.assertIn("完整公开样本", (self.run/"instructions.md").read_text())
            self.assertIn("delivery-bundle", (self.run/"instructions.md").read_text())
            self.assertIn("DELIVERY_GOALS BEFORE_FIRST", self.log.getvalue())
        self.run = self.home/"admin"
        self.start("只修改设计报告标点。")
        self.assertFalse((self.run/"case").exists())

    def test_supplement_cannot_drop_change_or_replace_locked_scope(self):
        before = self.data(goal(), goal(文档ID="DR-2", 模板来源="待补", 缺口与恢复条件="缺完整样张，核原件后重建"))
        for after in (self.data(goal()), self.data(goal(模板来源="受控"), before["DR-2"]),
                      self.data(goal(), dict(before["DR-2"], 版本="C"))):
            with self.assertRaisesRegex(ValueError, "DELIVERY_(SCOPE_CHANGED|REOPEN)"):
                dg.compare(before, after)
        dg.compare(before, self.data(goal(), goal(文档ID="DR-2", 模板来源="公开重建",
                      来源定位="https://example.org/sample.pdf 第3页")))
        dg.inspect(self.data(goal(版本="C"), before["DR-2"]), before)
        self.assertIn("DELIVERY_REOPEN DR-1", self.log.getvalue())
        self.assertNotIn("DELIVERY_REOPEN DR-2", self.log.getvalue())

    def test_invalid_rows(self):
        for item in [dict(中性格式="不适用"), dict(模板来源="待补"), dict(模板来源="公开重建"),
                     dict(验收条件=""), dict(责任人="-"), dict(去身份化要求="待定")]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.data(goal(**item))
        for rows in ([], [goal(), goal()]):
            with self.assertRaises(ValueError):
                self.data(*rows)

    def test_complete_html_report_is_allowed_but_needs_offline_review(self):
        nav = goal(文档ID="NAV", 交付类别="导航", 正式格式="HTML", 中性格式="不适用（本地索引）")
        with self.assertRaisesRegex(ValueError, "NAVIGATION_ONLY"):
            self.data(nav)
        for kind in ("实物", "图纸", "模型", "记录", "清单"):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "HTML_NOT_DELIVERY"):
                self.data(nav, goal(交付类别=kind, 正式格式="HTML"))
        report = goal(交付类别="报告", 正式格式="HTML+PDF", 必交内容或实物="设计说明书正文和计算过程")
        dg.inspect(self.data(nav, report))
        self.assertIn("HTML_BODY_REVIEW_REQUIRED DR-1", self.log.getvalue())
        self.assertIn("HOLD NO_TRANSFER", self.log.getvalue())
        for item in (dict(必交内容或实物="目录页"), dict(正式格式="看板"), dict(中性格式="链接")):
            with self.assertRaisesRegex(ValueError, "NAVIGATION_NOT"):
                self.data(dict(report, **item))

    def test_input_lock_and_supplement_timing(self):
        self.start("设计新支座。关闭额外咨询。", write(self.path, goal()))
        write(self.case/dg.SUPPLEMENT, goal())
        with self.assertRaisesRegex(ValueError, "EARLY_DELIVERY_SOURCES"):
            dg.stage(self.run, ROOT, "first")
        write(self.case/dg.NAME, goal(版本="C"))
        with self.assertRaisesRegex(ValueError, "DELIVERY_INPUT_DRIFT"):
            wf.check_case(self.run)

    def test_continuation_requires_baseline_and_detects_deleted_rows(self):
        proj = self.home/"proj"
        shutil.copytree(ROOT/"framework/templates", proj/"framework/templates")
        old = proj/"inputs/rd-r05p-20261222/受控目标.tsv"
        new = proj/"inputs/rd-r05q-20261223/受控目标.tsv"
        old.parent.mkdir(parents=True); new.parent.mkdir(parents=True)
        write(old, goal(), goal(文档ID="DR-2"))
        write(new, goal())
        rows = dg.load(new, proj)
        with self.assertRaisesRegex(ValueError, "DELIVERY_BASELINE_REQUIRED"):
            dg.inspect(rows)
        self.assertIn("DELIVERY_BASELINE_REQUIRED", self.log.getvalue())
        with self.assertRaisesRegex(ValueError, "DELIVERY_BASELINE_MISMATCH"):
            dg.inspect(rows, rows)
        before = dg.load(old, proj)
        dg.inspect(rows, before)
        self.assertIn("DELIVERY_SCOPE_CHANGED DR-2", self.log.getvalue())
        self.assertIn("DELIVERY_REOPEN DR-2", self.log.getvalue())
        first = proj/"inputs/rd-r05a-20261221/受控目标.tsv"
        first.parent.mkdir(parents=True)
        write(first, goal())
        dg.inspect(dg.load(first, proj))
        self.assertEqual(len(list((proj/"inputs").glob("rd-r*/受控目标.tsv"))), 3)

    def test_intake_continuation_blocks_deleted_target_and_records_baseline(self):
        repo = self.isolate()
        with patch.object(wf, "ROOT", repo):
            prior = self.home/"prior"; (prior/"case").mkdir(parents=True)
            write(prior/"case"/dg.NAME, goal(), goal(文档ID="DR-2"))
            folder = self.home/"next"; folder.mkdir()
            new = dg.load(write(self.home/"new-goals.tsv", goal()), ROOT)
            with self.assertRaisesRegex(ValueError, "DELIVERY_SCOPE_CHANGED DR-2"):
                dg.intake(wf, folder, "设计转子。复核新版本。", prior, [], new)
            self.assertTrue((folder/"delivery-baseline.tsv").is_file())
            self.assertIn("DELIVERY_REOPEN DR-2", self.log.getvalue())
            folder2 = self.home/"next2"; folder2.mkdir()
            ok = dg.load(write(self.home/"same-goals.tsv", goal(), goal(文档ID="DR-2")), ROOT)
            dg.intake(wf, folder2, "设计转子。复核新版本。", prior, [], ok)
            self.assertTrue((folder2/"delivery-baseline.tsv").is_file())

    def test_real_three_stage_replay_keeps_unresolved_gaps_and_detects_drift(self):
        self.start((DEMO/"change.md").read_text()+"\n设计新支架。没有交付模板。关闭额外咨询。")
        self.copy(0)
        with self.assertRaises(ValueError):
            wf.advance(self.run, False, None)
        self.assertFalse((self.run/"first.pin").exists())
        write(self.case/dg.NAME, goal(模板来源="待补", 缺口与恢复条件="缺样本，取得封面与全套图样后复核"))
        for i in range(3):
            if i:
                self.copy(i)
            self.assertEqual(wf.advance(self.run, False, None), 0)
            self.assertIn(dg.NAME, (self.case/(wf.STAGES[i]+".sha256")).read_text())
        with patch.object(wf, "ROOT", self.isolate()):
            self.assertEqual(wf.advance(self.run, True, None), 2)  # Original assumption audit is still open.
        self.assertIn("TEMPLATE_SEARCH USER_DISABLED", self.log.getvalue())
        self.assertIn("GAPS DR-1", self.log.getvalue())
        self.assertFalse(list(self.run.glob("lookup-*")))
        write(self.case/dg.NAME, goal())
        with self.assertRaisesRegex(ValueError, "STALE_OR_MISSING"):
            wf.advance(self.run, True, None)

    def isolate(self):
        repo = self.home/"isolated"
        for part in [".agents", "framework/tools", "framework/review", "framework/templates"]:
            shutil.copytree(ROOT/part, repo/part, ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run(["git", "init", "-q", repo], check=True)
        return repo

    def test_software_acceptance_request_without_product_keywords(self):
        for task in ("给无线温湿度记录器做软件升级验收报告", "Prepare an acceptance report for a lab upgrade"):
            self.assertEqual(wf.route(task)[0], "RESEARCH")
        self.assertEqual(wf.route("翻译已有验收报告")[0], "SKIP")
        with patch.object(wf, "ROOT", self.isolate()), patch.object(wf, "research"):
            self.start("给无线温湿度记录器做软件升级验收报告")
            self.assertIn("ASK_USER_FOR_TEMPLATE", self.log.getvalue())
            self.assertTrue((self.case/dg.NAME).exists())

    def test_first_ask_for_customer_requirements_and_continue_research(self):
        with patch.object(wf, "ROOT", self.isolate()), patch.object(wf, "research") as research:
            self.request.write_text((DEMO/"change.md").read_text()+"\n设计新支架。如果没有交付样本，请先问。")
            attachment = self.home/"note.md"
            attachment.write_text("没有交付模板。")
            self.assertEqual(wf.intake(self.run, self.request, [attachment], None, "new", ""), 0)
            self.assertIn("ASK_USER_FOR_TEMPLATE", self.log.getvalue())
            self.assertIn("收件人规范", self.log.getvalue())
            self.assertIn("验收用途", self.log.getvalue())
            self.copy(0)
            write(self.case/dg.NAME, goal(模板来源="待补", 来源定位="交付模板由你自行寻找",
                                          缺口与恢复条件="待用户提供样本及用途"))
            wf.advance(self.run, False, None)
            self.assertIn("TEMPLATE_SEARCH WAIT_USER", self.log.getvalue())
            self.assertFalse(list(self.run.glob("lookup-*")))
            research.assert_called_once()

    def test_reuse_supplied_sample_or_verified_handoff(self):
        with patch.object(wf, "ROOT", self.isolate()):
            self.start("设计新支架。", write(self.path, goal()))
            self.assertNotIn("ASK_USER_FOR_TEMPLATE", self.log.getvalue())
            self.assertIn("TEMPLATE_REUSE", self.log.getvalue())
            self.request.write_text("设计转子。没有交付样本。")
            self.assertEqual(wf.intake(self.home/"old", self.request, [], None, "rotor", ""), 0)
            self.request.write_text("设计转子。复核新版本。")
            self.assertEqual(wf.intake(self.home/"new", self.request, [], None, None, "重核", self.home/"old"), 0)
            self.assertNotIn("ASK_USER_FOR_TEMPLATE", self.log.getvalue())
            mark = (self.home/"new"/dg.AUTHORITY).read_text()
            self.assertTrue(mark.startswith("NO_TEMPLATE\t"))
            self.assertEqual(mark, (self.home/"old"/dg.AUTHORITY).read_text())
            (self.home/"old"/dg.AUTHORITY).write_text("DELEGATED\t-\t-\n")
            with self.assertRaisesRegex(ValueError, "PRIOR_INPUT_DRIFT"):
                wf.intake(self.home/"again", self.request, [], None, None, "重核", self.home/"old")

    def test_no_authority_from_question_silence_or_ambiguous_instruction(self):
        for phrase in ("没有交付模板？", "如果没有模板就查", "他没有模板", "资料没找到", "全权委托", "你自己找工具"):
            self.assertTrue(dg.direction(wf, phrase, None, []).startswith("UNCONFIRMED"), phrase)
        for phrase in ("我没有交付样本", "没有模板，你自己找", "请自行查找完整交付模板", "交付模板全权委托你"):
            self.assertIn(dg.direction(wf, phrase, None, []).split("\t")[0], dg.PERMITTED, phrase)
        self.assertTrue(dg.direction(wf,"交付模板全权委托你。先别找模板。",None,[]).startswith("WAIT"))
        self.assertTrue(dg.direction(wf,"请按附件模板",None,[]).startswith("SUPPLIED"))

    def test_missing_template_reserves_only_generic_words_after_seal(self):
        repo = self.isolate()
        with patch.object(wf, "ROOT", repo), patch.object(wf, "research"):
            self.start((DEMO/"change.md").read_text()+"\n设计新支架。保密代号 SECRET_X。交付样本由你自行寻找。")
            self.assertNotIn("ASK_USER_FOR_TEMPLATE", self.log.getvalue())
            self.copy(0)
            self.assertFalse(list(self.run.glob("lookup-*")))
            write(self.case/dg.NAME, goal(模板来源="待补", 缺口与恢复条件="缺样本，需查 SECRET_X 同类样张"))
            wf.advance(self.run, False, None)
            self.assertIn("AGENT_SEARCH_REQUIRED", self.log.getvalue())
            self.assertIn("NO_RESULT_YET", self.log.getvalue())
            self.assertEqual([f.read_text().strip() for f in self.run.glob("lookup-*")],
                             ["complete public example engineering drawing"])
            self.copy(1)
            with (self.case/"later.md").open("a") as out:
                out.write("\nDR-1 https://example.org/full.pdf 第2页 合成样张，仅测试绑定。\n")
            wf.advance(self.run, False, None)
            self.copy(2)
            write(self.case/dg.SUPPLEMENT, goal(模板来源="公开重建", 来源定位="https://example.org/other.pdf 第2页"))
            with self.assertRaisesRegex(ValueError, "UNBOUND_DELIVERY_SOURCE"):
                wf.advance(self.run, False, None)
            write(self.case/dg.SUPPLEMENT, goal(模板来源="公开重建", 来源定位="https://example.org/full.pdf 第2页"))
            wf.advance(self.run, False, None)
            self.assertIn(dg.SUPPLEMENT, (self.case/"update.sha256").read_text())
            self.assertEqual(len(list(self.run.glob("lookup-*"))), 1)


if __name__ == "__main__":
    unittest.main()
