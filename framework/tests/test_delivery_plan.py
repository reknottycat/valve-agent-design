from pathlib import Path
import csv, contextlib, io, sys, tempfile, unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'framework/tools'))
import delivery_plan as p
import delivery_goals as dg
import engineering_workflow as wf

class Reverse(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.goal=self.root/'goals.tsv'
        self.head=(ROOT/dg.TEMPLATE).read_text().strip().split('\t')
        self.make(self.goal,self.head,[['A','R1','设计复核','总工','报告','PDF','HTML','性能与原始点','用户','附件一表二','去人名','曲线及原始文件','单位对回','截图','试样变更','设计','无']])
        self.i=self.root/'items';self.s=self.root/'sources';self.f=self.root/'fields';self.w=self.root/'work'
        self.make(self.i,p.ITEM,[['R','A','说明','R1','.pdf']])
        self.source('企业模板')
        self.make(self.f,p.FIELD,[['x','R','T','页2 图3','曲线的观测点'],['y','R','T','页2 图3','拐点的判定']])
        self.a=['x','实测','起点','采样','Hz','原始序列','台架','换件']
        self.b=['y','计算','x','复算','Hz','计算表','设计','工况变化']
    def make(self,path,cols,rows):
        with path.open('w',newline='',encoding='utf-8') as f:csv.writer(f,delimiter='\t').writerows([cols]+[list(r.values()) if isinstance(r,dict) else r for r in rows])
    def source(self,kind):
        self.make(self.s,p.SOURCE,[['T',kind,'A 版表二','1'*64,'结构','参数']])
    def compile(self,*rows):
        self.make(self.w,p.STEP,rows)
        return p.compile_plan(ROOT,self.goal,self.i,self.s,self.f,self.w,self.root/'out')
    def test_backwards(self):
        self.assertEqual(self.compile(self.b,self.a),0)
        with (self.root/'out/反推任务.tsv').open(encoding='utf-8-sig') as f:
            self.assertEqual([x['字段号'] for x in csv.DictReader(f,delimiter='\t')],['x','y'])
    def test_lost_curve(self):
        with self.assertRaisesRegex(ValueError,'FIELD_COVERAGE'):self.compile(self.b)
    def test_external_drawing_is_not_a_report_form(self):
        self.source('设计输入')
        with self.assertRaisesRegex(ValueError,'INPUT_NOT_TEMPLATE'):self.compile(self.a,self.b)
    def test_unknown_and_circular(self):
        self.a[2]='x0'
        with self.assertRaisesRegex(ValueError,'PREDECESSOR'):self.compile(self.a,self.b)
        self.a[2]='y'
        with self.assertRaisesRegex(ValueError,'CYCLE'):self.compile(self.a,self.b)
    def test_fixture_design_needs_reviews_even_with_template(self):
        request=self.root/'request.md'
        for msg in ('设计夹具。只提供外形图。没有交付模板。','设计夹具。请按附件模板。','设计夹具。','设计夹具。请自行查找交付模板。'):
            request.write_text(msg)
            with self.assertRaisesRegex(ValueError,'DRAWING_REVIEW_REQUIRED'):
                wf.intake(self.root/'blocked',request,[],None,'fixture','')
            self.assertFalse((self.root/'blocked').exists())

    def test_ordinary_entry(self):
        request=self.root/'request.md'
        for index,(msg,label) in enumerate([('设计阀体。只提供外形图。没有交付模板。','只查缺项'),
                ('我只有一张外形图，交付清单没有模板，你去网上查标准模板。','只查缺项'),('设计阀体。请按附件模板。','拆已给样本'),('设计阀体。','只确认缺少')]):
            request.write_text(msg,encoding='utf-8')
            run=self.root/str(index)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(wf.intake(run,request,[],None,'fixture',''),0)
            self.assertIn(label,(run/'delivery-intake.tsv').read_text())
            self.assertIn('delivery-intake.tsv',(run/'start.sha256').read_text())
    def test_public_cannot_replace_supplied(self):
        self.source('公开样本')
        with self.assertRaisesRegex(ValueError,'PLAN_SOURCE_ROLE'):self.compile(self.a,self.b)
    def test_held_ancestors(self):
        self.a[1]='范围确认'
        self.assertEqual(self.compile(self.a,self.b),2)
        self.assertEqual([r['计划状态'] for r in p.read(self.root/'out/反推任务.tsv')],['待确认目标','待前置确认'])
    def test_mixed(self):
        request=self.root/'request.md';request.write_text('设计阀体。请自行查找交付模板。')
        row=p.read(self.goal)[0]
        self.make(self.goal,self.head,[row,dict(row,文档ID='B',模板来源='待补',来源定位='缺少装配样本',缺口与恢复条件='按委托补装配样本')])
        run=self.root/'mixed'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wf.intake(run,request,[],None,'fixture','',goals=self.goal),0)
        t=(run/'delivery-intake.tsv').read_text()
        self.assertIn('A\t用户\t逐页拆',t)
        self.assertIn('B\t待补\t只查缺项',t)

if __name__=='__main__':unittest.main()
