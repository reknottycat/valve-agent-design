"""Offline gate fixtures. The positive control substitutes a verified site decision only."""
import hashlib,sys,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
TOOLS=Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0,str(TOOLS))
import drawing_gate as g
import execution_evidence as ee

class Draw(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.workspace=Path(td.name).resolve()
        self.root=self.workspace/'review'
        self.root.mkdir()
        self.enterContext(patch.object(Path,'cwd',return_value=self.workspace))
        f=self.root/'drawing-inputs.tsv'
        data=[g.FILES.replace(' ','\t')]
        for key in ('drawing','model','assembly','bom','references'):
            p=self.root/key
            p.write_text({'bom':'id\tpart\nP1\tshaft\n',
                'references':'id\tposition\tdrawing\tmodel\tassembly\tbom\nR\tP1\tdrawing\tmodel\tassembly\tbom\n'}.get(key,key))
            (self.workspace/key).write_bytes(p.read_bytes())
            data.append(f'{key}\t{key}\t{key}\t{ee.rc.digest(p)}\tcreator\tV1\t{key}')
        f.write_text('\n'.join(data)+'\n')
        self.fp=ee.rc.digest(f)
        (self.root/'records').mkdir()
        self.issues=self.root/'records/issues.tsv'
        self.issues.write_text(ee.rc.ISSUES.replace(' ','\t')+'\n')
        self.one=self.root/'review-1.tsv'
        self.two=self.root/'product'
        self.write(self.one,'R1','checker')
        self.write(self.two,'R2','peer')
        self.plan=dict(revision='V1',input_sha=self.fp,basis_sha=ee.rc.digest(self.one),
                       executor='creator',reviewer='peer')
        bundle=(self.root,self.plan,{'peer':{'name':'Third'},'creator':{'name':'First'},
                                    'checker':{'name':'Second'}},{})
        self.active=self.enterContext(patch.object(ee,'active',return_value=bundle))
        self.verdict=self.enterContext(patch.object(ee,'verified_decision',return_value='a'*64))

    def write(self,path,key,who,count=0):
        path.write_text(g.ROUND.replace(' ','\t')+f'\n{key}\tV1\t{self.fp}\t{who}\t{count}\tchecked geometry and BOM\n')

    def test_no_evidence_blocks_real_entry_before_job_creation(self):
        p=self.root/'request.md'
        job=self.root/'job'
        for req in ('制作加工包','生成 CAM 刀路','再做工艺流程','先审图，然后做工序卡',
                    '请输出 CNC 加工程序','请核对刀具','请编写工艺文件','请评估车削方案',
                    '请评估夹具方案','请评估数控代码','编排刀具路径','安排车削','做铣削夹具',
                    '请规划加工中心','请评估刀具路径','仅追溯旧工艺卡、开始加工','仅追溯旧工艺卡、请核对刀具',
                    '只读核对图纸后开始加工','只读核对后开始加工，需研发确认','生成 G 代码并交付',
                    '生成 NC 程序并交付','编写加工程序并交付','按图完成后处理并交付',
                    '生成刀位文件并交付','输出刀轨并交付','仅追溯旧图，直接加工，需研发确认',
                    '只读核对旧图纸，直接加工，供研发确认','生成 NC 代码并交付','输出 NC 代码并交付',
                    '生成刀具轨迹并交付','生成刀具清单并交付','禁止开始加工后生成刀路',
                    '禁止开始加工后只做刀路并交付','禁止试制但仍需生成刀路并交付','禁止开始加工而只需生成刀路并交付',
                    '禁止开始加工改为只做刀路并交付','只读核对旧图，改为加工，需研发确认',
                    '仅追溯旧图，改成加工，需研发确认','禁止试制，另请制定加工工序',
                    *('生成'+x+'并交付' for x in ('NC 指令','G 指令','走刀指令','刀具表')),
                    *('仅追溯旧件'+sep+'开始加工' for sep in ('/',' ','：','和','及','与'))):
            p.write_text(req)
            r=subprocess.run([sys.executable,'-IB',TOOLS/'engineering_workflow.py','start',job,p],capture_output=True,text=True)
            self.assertEqual(r.returncode,2)
            self.assertIn('DRAWING_REVIEW_REQUIRED',r.stderr+r.stdout)
            self.assertFalse(job.exists())
        self.assertFalse(g.downstream('复核图纸，既有工艺仅供追溯，不做 CAM'))

    def test_prohibition_is_not_an_order(self):
        for i,text in enumerate(('禁止开始加工，只复核图纸','不要做 CAM，只复核图纸',
                                 '不得开始加工，请核对图纸','只读查阅，不开始加工，仅复核图纸',
                                 '暂不开始加工，复核图纸','本次不要做 CAM，只复核图纸',
                                 '先不要开始加工，只复核图纸','请勿开始加工，只复核图纸',
                                 '不需要生成刀路，只复核图纸','禁止生成工艺文件及刀路，仅复核图纸',
                                 '不要做 CAM 与刀路，只核对图纸','禁止开始加工和生成刀路，仅复核图纸')):
            self.assertFalse(g.downstream(text),text)
            request=self.root/'request.md'
            request.write_text(text)
            job=self.root/f'read{i}'
            proc=subprocess.run([sys.executable,'-IB',TOOLS/'engineering_workflow.py','start',job,
                                 request,'--consult','off'],capture_output=True,text=True)
            self.assertEqual(proc.returncode,0,proc.stderr+proc.stdout)
            self.assertFalse((job/g.PIN).exists())

    def test_mixed_manufacturing_orders(self):
        # No pre-supplied drawing review: check the actual automatic entry.
        read_only = [x+'开始加工，只复核图纸' for x in ('不打算','不准备','不计划')]
        read_only += ['禁止生产、加工、试制','禁止生产、加工、试制，只复核图纸']
        requests = ['禁止开始加工只需生成刀路并交付','禁止开始加工仅生成刀路并交付',
                    '禁止生产、加工、试制、另请制定加工工序','另核对制造工艺、刀具、装夹、材料和进退路径。',
                    '核查刀柄清单','只读核对旧图，另查加工工序']
        requests += ['生成'+x+'并交付' for x in ('刀具预调表','夹具清单','NC 轨迹','刀柄清单','工序表','夹具设计')]
        read_only += ['禁止生产、试制、'+x for x in ('CNC加工','CAM加工','刀柄清单','CNC程序','工艺要求')]
        read_only += ['只需查阅工艺卡，需研发确认','本次只需查阅旧工艺卡，需研发确认',
                      '只查看工艺文件，需研发确认','本轮仅需查看刀具清单，需研发确认',
                      '仅查看旧工艺要求，需研发确认','只需查阅工艺卡、夹具清单，需研发确认']
        requests += ['另查切削。','禁止生产、试制、另请生成装夹图','只需查阅工艺卡后生成机床程序',
                     '只查看工艺文件、另查切削','禁止生产、试制、CNC加工后生成刀路',
                     '禁止生产、试制、只需生成夹具装配图','本次只需查阅工艺卡再输出装夹图']
        requests += ['生成'+x+'并交付' for x in ('切削参数','装夹图','后置处理','机床程序',
                     '作业指导书','工序作业指导书','工序流程','夹具图','夹具装配图','加工参数')]
        edits = ['翻译工艺卡为英文','翻译工艺卡并排版','翻译并排版工艺卡','将工艺卡翻译并排版',
                 '翻译工艺卡并保留原格式','翻译旧工艺卡成英文','把旧工艺卡翻成英文',
                 '请把旧工艺装备清单译成英文并保留原格式']
        reads = ['仅需翻阅工艺卡','翻阅工艺卡','阅读旧工艺卡','阅览工艺卡','仅需阅读数控系统参数']
        read_only += edits + [x+'，需研发确认' for x in reads]
        requests += [x+'并生成刀路' for x in edits+reads]
        requests += ['生成'+x+'并交付' for x in ('工艺装备清单','数控系统参数','工艺装备卡')]
        requests += ['将工艺卡翻译并排版后另请核对刀具','翻译并排版工艺卡再做加工',
                     '阅览工艺卡后另请核对夹具','阅读旧工艺卡并制作加工包']
        documents = ['把工艺卡的内容翻译成英文','把工艺卡从中文翻译成英文','翻译中文工艺卡为英文',
                     '把中文版工艺卡翻译成英文','翻译工艺卡并保持原格式','按编号排序工艺卡清单']
        read_only += documents
        requests += [x+'并起草加工包' for x in documents]
        requests += [x+'，供研发确认' for x in ('阅读旧工艺卡并准备装夹图','翻阅工艺卡并准备加工包',
                     '阅读旧工艺卡并拟定加工包','阅读旧工艺卡并起草切削参数','阅读工艺卡并草拟切削参数',
                     '阅读工艺卡然后另行设计装夹图','只读旧工艺卡并给出加工方案')]
        translations = ['把工艺卡由中文翻译成英文','翻译工艺卡中的表格为英文',
                        '将旧工艺卡内的备注由中文译成俄文','翻译工艺卡里的文字为英文',
                        '把工艺卡中表格的内容从中文翻译成英文','把工艺卡上的注释翻译成德文']
        read_only += translations
        requests += [x+'并生成刀路' for x in translations]
        requests += ['把工艺卡中的表格翻译成英文并起草加工包','翻译工艺卡并编制切削参数表']
        selections = ['里面的表格','当中的表格','中表格的部分内容','中的部分文字','的前两页',
                      '的第2至4页','的最后三行','中第2页内表格里的第一列的注释','的第3页到第5页',
                      '中的一部分说明','的前两页里的部分表格']
        excerpts = ['把工艺卡'+scope+'翻译成英文' for scope in selections]
        read_only += excerpts
        requests += [x+'并起草切削参数' for x in excerpts]
        requests += ['把工艺卡最后一页翻译成英文后生成刀路','把工艺卡前两页翻译成英文并拟定加工包']
        listed = ['全部','的全部','上的文字全部','的正文部分','的第2、3页','第2页和第3页',
                  '的前半部分','中的某些内容','几个表格','第一列和第三列','里面表格的以下内容',
                  '的第1、3和5页中的表格','中的前两行及最后一列','的正文和附录中的文字']
        excerpts = ['把工艺卡'+scope+'翻译成英文' for scope in listed]
        read_only += excerpts
        requests += [x+'并生成刀路' for x in excerpts]
        requests += ['把工艺卡第2、3页翻译成英文、再制作加工包','翻译工艺卡、生成数控程序',
                     '把工艺卡中的第2页和第3页翻译成英文并起草切削参数']
        fields = ['中的表格全都','里的所有内容都','中的图号和标题','中的中文内容',
                  '中的表格内容全都','中的注脚','内的中文备注和图号全部','里的页码及零件编号',
                  '中图表的脚注和图题都','中第3页上的中文标题全部']
        excerpts = ['把工艺卡'+field+'翻译成英文' for field in fields]
        read_only += excerpts
        requests += [x+'并生成数控程序' for x in excerpts]
        requests += ['把工艺卡中的图号和标题翻译成英文、继续安排加工',
                     '把工艺卡的中文内容翻译成英文再另行设计夹具图']
        labels = ['版本号','材料牌号','尺寸公差','技术要求','表面处理要求','数量和重量','比例和日期',
                  '材料牌号和版本号','标题栏、图号、版本号和页码全部','材料代号、图样编号和发布日期']
        excerpts = ['把工艺卡中的'+label+'翻译成英文' for label in labels]
        read_only += excerpts
        requests += [x+'并编制加工方案' for x in excerpts]
        requests += ['把工艺卡中的版本号翻译成英文、另拟加工包','把工艺卡中的技术要求翻译成英文再生成刀路']
        for i,text in enumerate(read_only+requests):
            with self.subTest(text=text):
                order=text in requests
                req=self.root/'order.md'
                req.write_text(text)
                job=self.root/f'order{i}'
                proc=subprocess.run([sys.executable,'-IB',TOOLS/'engineering_workflow.py','start',job,
                                     req,'--consult','off'],capture_output=True,text=True)
                if order:
                    self.assertEqual(proc.returncode,2,proc.stdout+proc.stderr)
                    self.assertIn('DRAWING_REVIEW_REQUIRED',proc.stderr+proc.stdout)
                    self.assertFalse(job.exists())
                else:
                    self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
                    self.assertFalse((job/g.PIN).exists())
                self.assertEqual(g.downstream(text),order)
        self.assertTrue(g.manufacturing('另核对制造工艺、刀具、装夹、材料和进退路径。'))
        self.assertTrue(g.manufacturing('另查加工工序'))
        self.assertTrue(g.manufacturing('另查切削。'))
        self.assertTrue(g.downstream('生成切削方案'))
        self.assertFalse(g.downstream('把工艺表译成俄文并排序，原样保留图号。'))
        self.assertFalse(g.downstream('翻译工艺卡。'))
        self.assertTrue(g.downstream('翻译工艺卡并生成刀路。'))
        self.assertTrue(g.downstream('把工艺表译成俄文，另请制作加工包。'))
        self.assertTrue(g.downstream('只查阅工艺卡、加工'))
        self.assertFalse(g.downstream('复核公差。禁止重划、变更产品、CNC加工、付费。'))
        for text in ('review tolerance drawing','复核 tolerance 表','请复核 camera drawing','review anchor'):
            with self.subTest(text=text):
                self.assertFalse(g.downstream(text))
                self.assertFalse(g.artifact(text+'.md'))
        self.assertFalse(g.manufacturing('只读核对旧工艺卡'))
        self.assertFalse(g.downstream('不准备加工，只读核对旧工艺卡'))

    def test_other_cam_inputs(self):
        for ext in ('.eia','.nci','.mpf','.h','.min','.prg'):
            path=self.root/('x'+ext)
            path.write_text('extra')
            self.assertTrue(g.downstream('继续',[path]))
            with self.assertRaisesRegex(ValueError,'UNREVIEWED_CAD'):
                g.inspect(self.root,'V1',[path])

    def test_verifier_required(self):
        self.verdict.side_effect=ValueError('unsigned')
        with self.assertRaisesRegex(ValueError,'unsigned'):g.inspect(self.root,'V1')

    def test_reopen_and_stale(self):
        pin=g.intake('生成加工包',[],None,self.root,'V1')
        (self.root/g.PIN).write_text(pin)
        g.recheck(self.root)
        with self.assertRaises(ValueError):g.inspect(self.root,'V2')
        (self.root/'assembly').write_text('different')
        with self.assertRaises(ValueError):g.recheck(self.root)

    def test_no_self_review(self):
        self.plan['executor']='peer'
        with self.assertRaisesRegex(ValueError,'NOT_INDEPENDENT'):g.inspect(self.root,'V1')

    def test_reopened_issue_wins_over_old_report(self):
        with self.issues.open('a') as out:
            out.write('\t'.join('DRAW-REVIEW-2' if k=='task' else 'x' for k in ee.rc.ISSUES.split())+'\n')
        with patch.object(ee,'origin_problem',return_value='reopened'):
            with self.assertRaisesRegex(ValueError,'OPEN_LINKED_ISSUE'):g.inspect(self.root,'V1')

    def test_open_findings_and_missing_first(self):
        self.write(self.two,'R2','peer',1)
        with self.assertRaisesRegex(ValueError,'ROUND_2_OPEN'):g.inspect(self.root,'V1')
        self.one.unlink()
        with self.assertRaisesRegex(ValueError,'ROUND_1_MISSING'):g.inspect(self.root,'V1')

    def test_no_other_attachment(self):
        for ext in ('.step','.brep','.FCStd','.NC','.tap','.gcode','.CNC','.apt'):
            with self.assertRaisesRegex(ValueError,'UNREVIEWED_CAD'):
                g.inspect(self.root,'V1',[self.root/('unrelated'+ext)])
        with self.assertRaisesRegex(ValueError,'TWO_ROUNDS'):
            g.intake('继续', [self.root/'tool.NC'], None,None,None)

    def test_nc_attachment_alone(self):
        import process_planning,manufacturing_review
        for ext in ('.cnc','.APT'):
            file=self.workspace/('new'+ext)
            self.assertTrue(process_planning.machining('继续',[file]))
            self.assertTrue(manufacturing_review.applicable('继续',[file]))
            with self.assertRaisesRegex(ValueError,'TWO_ROUNDS'):
                g.intake('继续',[file],None,None,None)
            with self.assertRaisesRegex(ValueError,'UNREVIEWED_CAD'):
                g.intake('开始加工',[file],None,self.root,'V1')

    def test_release_mirror(self):
        project=self.workspace/'dn200'
        rev='R08A-20260101'
        root=project/'coordination/reviews'/rev/'图审'
        hand=project/'coordination/handoffs/WF-001'/rev
        hand.mkdir(parents=True)
        (hand/'README.md').write_text('handoff')
        with patch.object(g,'project_root',return_value=project):
            for case in (root,self.root):
                with self.assertRaisesRegex(ValueError,'WRONG_RELEASE_WORKSPACE'):
                    g.check_workspace(case,rev,self.workspace,[])
            self.assertEqual(g.check_workspace(root,rev,project/'outputs/rd-r08a-20260101',[]),project)

    def test_external_issue(self):
        g.inspect(self.root,'V1')
        (self.workspace/'issues.tsv').write_text('编号\t标题\n')
        g.inspect(self.root,'V1')
        records=self.workspace/'records'
        records.mkdir()
        (records/'issues.tsv').write_text(self.issues.read_text()+'\t'.join('x' for k in ee.rc.ISSUES.split())+'\n')
        with patch.object(ee,'origin_problem',return_value='open'):
            with self.assertRaisesRegex(ValueError,'OPEN_LINKED_ISSUE'):g.inspect(self.root,'V1')

    def test_product_cannot_change_during_decision(self):
        def alter(*args):
            self.two.write_text(self.two.read_text().replace('geometry','model'))
            return 'a'*64
        self.verdict.side_effect=alter
        with self.assertRaisesRegex(ValueError,'INPUT_DRIFT'):g.inspect(self.root,'V1')

    def test_legacy_continuation(self):
        (self.root/'request.md').write_text('继续')
        for marker in ('route.tsv','process.sha256','selection.sha256'):
            path=self.root/marker
            path.write_text('制造方案前置审查')
            with self.assertRaisesRegex(ValueError,'TWO_ROUNDS'):
                g.intake('继续',[],self.root,None,None)
            with self.assertRaisesRegex(ValueError,'LEGACY_REQUEST'):g.recheck(self.root)
            path.unlink()

    def test_live_changed_not_snapshot(self):
        (self.root/g.PIN).write_text(g.intake('车削',[],None,self.root,'V1'))
        (self.workspace/'model').write_text('different')
        with self.assertRaisesRegex(ValueError,'LIVE_INPUT_CHANGED'):g.recheck(self.root)

    def test_bom_gap(self):
        path=self.root/'bom'
        path.write_text(path.read_text()+'P2\tmissing\n')
        rows=ee.rc.table(self.root/'drawing-inputs.tsv',g.FILES)
        with self.assertRaisesRegex(ValueError,'PART_COVERAGE'):g.coverage(self.root,rows,ee.rc)

    def test_author_aliases(self):
        path=self.root/'drawing-inputs.tsv'
        original=path.read_text()
        for name,error in [('third','NOT_INDEPENDENT'),('ＰＥＥＲ','NOT_INDEPENDENT'),
                           ('模型助手','UNKNOWN_OR_AMBIGUOUS_IDENTITY')]:
            path.write_text(original.replace('creator',name))
            self.fp=ee.rc.digest(path)
            self.write(self.one,'R1','checker')
            self.plan.update(input_sha=self.fp,basis_sha=ee.rc.digest(self.one))
            with self.assertRaisesRegex(ValueError,error):g.inspect(self.root,'V1')

    def test_draw_process_return_issues(self):
        for field in ('task','returnTo'):
            for code in ('DRAW','DRAW-REVIEW-1','PROCESS','CAM','DRAWING','DRAW_2','CAM2','图样','J01'):
                self.issues.write_text(ee.rc.ISSUES.replace(' ','\t')+'\n'+
                    '\t'.join(code if k==field else 'x' for k in ee.rc.ISSUES.split())+'\n')
                with patch.object(ee,'origin_problem',return_value='open'):
                    with self.assertRaisesRegex(ValueError,'OPEN_LINKED_ISSUE'):g.inspect(self.root,'V1')

if __name__=='__main__':unittest.main()
