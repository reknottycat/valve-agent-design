"""Offline manufacturing change controls. No desktop, paid model, or product claim."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import csv

TOOLS = Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0, str(TOOLS))
import functional_links as f
import engineering_workflow as wf
import next_action as na


class Links(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.job = self.base/'wf'
        self.plan = self.base/f.PLAN
        self.request = self.base/'request.md'
        self.request.write_text('调整减速机内圈的加工余量，沿用原装配。')
        self.before = self.base/'old.tsv'
        self.after = self.base/'new.tsv'
        self.group = self.base/'pairs.tsv'
        self.before.write_text('工序键\t件\t前序\t依赖\t值\na\t轴\t起点\t全部\t1\nb\t轴\ta\t全部\t2\nc\t圈\t起点\t全部\t3\nd\t盖\t起点\t全部\t4\ne\t壳\tb / d\t二选一\t5\n')
        self.after.write_text(self.before.read_text().replace('全部\t1','全部\t8'))
        self.group.write_text('组合\t工序\t改变后核什么\t依据\n配合\tb c\t极差\t实测\n止推\tc d\t端面\t总图\n')
        self.freeze()

    def freeze(self, choices='e=d'):
        h = f.refs.sha
        self.plan.write_text(f.HEADER.replace(' ','\t')+'\n'+'\t'.join(['B','service',
            'old.tsv',h(self.before),'new.tsv',h(self.after),'pairs.tsv',h(self.group),'auto',choices])+'\n')

    def cli(self,*args):
        return subprocess.run([sys.executable,'-IB',TOOLS/'engineering_workflow.py',*args],
                              cwd=self.base,capture_output=True,text=True)

    def test_normal_start_and_recheck(self):
        p = self.cli('start',self.job,self.request,self.after)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('FUNCTIONAL_CHECK',p.stdout)
        wf.check_case(self.job)
        wf._recorded_inputs(self.job,False)
        ledger, states = {}, {}
        self.assertEqual(len(f.pending(self.job,ledger,states)),2)
        todo = na.plan_next({'issues':states},ledger)
        self.assertTrue(todo and all(t['_dispatch']=='NO' for t in todo))
        self.assertEqual(f.recheck(self.job),['a/SEQUENCE','a/配合'])
        self.assertIn('b c',(self.job/f.IMPACT).read_text())
        self.assertNotIn('止推',(self.job/f.IMPACT).read_text())
        self.group.write_text(self.group.read_text().split('配合')[0])
        for fn in (wf.check_case, wf._recorded_inputs):
            with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):
                fn(self.job)
        self.assertEqual(self.cli('join',self.job).returncode,2)

    def test_unrelated(self):
        self.request.write_text('只修改文档标题错别字')
        self.assertIn('SKIP',self.cli('start',self.job,self.request).stdout)
        self.assertFalse((self.job/f.PIN).exists())

    def test_no_map_no_scope(self):
        self.plan.unlink()
        self.assertIn('NEED_CONTROLLED_PLAN', self.cli('start',self.job,self.request,self.after).stderr)
        self.freeze()
        with self.assertRaisesRegex(ValueError,'UNBOUND'):
            f.impact(self.base,pins={})
        with self.assertRaisesRegex(ValueError,'BOM_SCOPE'):
            f.impact(self.base,bom={'轴':1})

    def test_choice(self):
        self.freeze('e=b')
        self.assertIn('a b e',f.impact(self.base)[0])
        self.freeze('e=pending')
        self.assertIn('a/CHOICE',f.gaps(f.impact(self.base)[0]))
        self.freeze('e=b e=d')
        with self.assertRaisesRegex(ValueError,'AMBIGUOUS_CHOICE'):
            f.impact(self.base)

    def native(self):
        p=self.base
        for part in ('轴','圈','盖','壳'):
            for ext in ('sldprt','slddrw','pdf'):
                (p/(part+'.'+ext)).write_text(part+ext)
        (p/'机.sldasm').write_text('test')
        plan,raw,register=[],[],[]
        h=lambda name:f.refs.sha(p/name)
        for part in ('轴','圈','盖','壳'):
            piece,dr,pdf=(part+'.'+ext for ext in ('sldprt','slddrw','pdf'))
            for par,rel,child,u,v in [('总','instance',part,'机.sldasm',piece),
                                     (dr,'view',part,dr,piece),(pdf,'derived',dr,pdf,dr)]:
                key=['B','service',par,rel,child]
                plan.append(key+[1,h(v)])
                raw.append(key+[part+rel,u,h(u),v,h(v)])
            register.append(['B','service',part,h(piece) if part!='轴' else h('圈.sldprt'),
                             h(piece),dr,h(dr),pdf,h(pdf),'resolved'])
        for name,head,body in [(f.refs.PLAN,f.refs.PLAN_FIELDS,plan),
                               (f.refs.REFS,f.refs.REF_FIELDS,raw),(f.DRAW,f.DRAW_FIELDS,register)]:
            with (p/name).open('w') as out:
                w=csv.writer(out,delimiter='\t')
                w.writerow(head.split())
                w.writerows(body)
        self.before.write_bytes(self.after.read_bytes())
        self.freeze()
        lines=self.plan.read_text().splitlines()
        self.plan.write_text(lines[0]+'\tdrawings_sha256\n'+lines[1]+'\t'+h(f.DRAW)+'\n')

    def test_unchanged_cards_changed_model(self):
        self.native()
        # With a native part, the machining request must now pass drawing review first.
        blocked=self.cli('start',self.job,self.request,self.base/'轴.sldprt')
        self.assertEqual(blocked.returncode,2)
        self.assertIn('DRAWING_REVIEW_REQUIRED',blocked.stderr)
        self.assertFalse(self.job.exists())
        self.request.write_text('调整减速机内圈的设计尺寸，沿用原装配。')
        start=self.cli('start',self.job,self.request,self.base/'轴.sldprt')
        self.assertEqual(start.returncode,0,start.stderr)
        linked=f.rows((self.job/f.IMPACT).read_bytes(),f.OUT)
        self.assertEqual({r['change'] for r in linked},{'a','b'})
        self.assertNotIn('DRAW',{r['group'] for r in linked})
        self.assertEqual({r['drawings'] for r in linked if r['group']=='配合'},{'圈.slddrw 轴.slddrw'})
        self.assertNotIn('盖.pdf',(self.job/f.IMPACT).read_text())
        wf.check_case(self.job)
        (self.base/'圈.pdf').write_text('changed')
        with self.assertRaisesRegex(ValueError,'CONTENT_CHANGED'):
            wf.check_case(self.job)

    def test_missing_drawing_register_row(self):
        self.native()
        r=self.base/f.DRAW
        old=f.refs.sha(r)
        lines=r.read_text().splitlines()
        self.assertIn('\t盖\t',lines[3])
        del lines[3]
        r.write_text('\n'.join(lines)+'\n')
        self.plan.write_text(self.plan.read_text().replace(old,f.refs.sha(r)))
        with self.assertRaisesRegex(ValueError,'DRAWING_COVERAGE 盖'):
            f.impact(self.base)

    def test_rebase_set_only(self):
        with self.before.open('a') as out:
            out.write('g\t轴\te / d\t全部\t6\n')
        self.freeze()
        with self.assertRaisesRegex(ValueError,'REBASE_REQUIRED'):
            f.impact(self.base)

    def test_rebase_part_only(self):
        self.before.write_text(self.before.read_text().replace('c\t圈','c\t轴'))
        self.freeze()
        with self.assertRaisesRegex(ValueError,'REBASE_REQUIRED'):
            f.impact(self.base)

    def test_missing_peer_drawing_keeps_other_scope(self):
        self.native()
        r=self.base/f.DRAW
        h=f.refs.sha(r)
        row=r.read_text().splitlines()
        row[2]='\t'.join(row[2].split('\t')[:5]+['missing']*5)
        r.write_text('\n'.join(row)+'\n')
        self.plan.write_text(self.plan.read_text().replace(h,f.refs.sha(r)))
        for name in (f.refs.PLAN, f.refs.REFS):
            path=self.base/name
            path.write_text(''.join(line for line in path.read_text().splitlines(True) if '圈.slddrw' not in line))
        data=f.impact(self.base)[0]
        self.assertIn('a/DRAW', f.gaps(data))
        self.assertIn('轴.pdf',data)
        self.assertNotIn('盖.pdf',data)

    def test_controlled_export_and_reference_entry(self):
        self.native()
        self.assertIn('FUNCTIONAL_CHECK',self.cli('start',self.job,self.request,self.base/'圈.pdf').stdout)
        p=self.cli('revision-check',self.base,'--revision','B')
        self.assertEqual(p.returncode,2)
        self.assertIn('a/配合',p.stderr)
        self.assertIn('圈.pdf',p.stdout)

    def test_unanchored_review(self):
        ev=self.base/'report.tsv'
        ev.write_text('这份记录没有工序、配对和来源')
        with (self.base/f.REVIEW).open('w') as out:
            w=csv.writer(out,delimiter='\t')
            w.writerow(f.RESULT.split())
            w.writerow([f.refs.sha(self.plan),'B','service','a','配合','b c','reviewed',ev.name,
                        f.refs.sha(ev),'试算过程'])
        with self.assertRaisesRegex(ValueError,'NO_EVIDENCE_ANCHOR'):
            f.impact(self.base)

    def test_native_register_omission(self):
        self.native()
        r=self.base/f.DRAW
        h=f.refs.sha(r)
        r.write_text(r.read_text().replace('圈.slddrw','假.slddrw'))
        self.plan.write_text(self.plan.read_text().replace(h,f.refs.sha(r)))
        with self.assertRaisesRegex(ValueError,'DRAWING_MISMATCH'):
            f.impact(self.base)

    def test_choice_only_on_peer(self):
        # Keep e dependent on b/d, never c. Only the peer link can reach e.
        self.after.write_text(self.before.read_text().replace('c\t圈\t起点\t全部\t3','c\t圈\t起点\t全部\t9'))
        self.group.write_text(self.group.read_text().replace('b c','b c e'))
        self.freeze('e=pending')
        data=f.impact(self.base)[0]
        rows=f.rows(data.encode(),f.OUT)
        self.assertEqual(next(r for r in rows if r['group']=='SEQUENCE')['hits'],'c')
        self.assertEqual([r['peers'] for r in rows if r['group']=='CHOICE'],['e'])
        self.assertIn('c/CHOICE',f.gaps(data))
        self.freeze('e=d')
        self.assertNotIn('c/CHOICE',f.gaps(f.impact(self.base)[0]))

    def test_sequence_and_peer_overlap(self):
        before=self.before.read_text().replace('e\t壳\tb / d\t二选一\t5','e\t壳\tb / c\t二选一\t5')
        before=before+'g\t轴\te / d\t全部\t6\n'
        after=before.replace('c\t圈\t起点\t全部\t3','c\t圈\t起点\t全部\t9')
        self.before.write_text(before)
        self.after.write_text(after)
        self.group.write_text('组合\t工序\t改变后核什么\t依据\n配合\tc e\t极差\t实测\n\n止推\te g\t端面\t总图\n')
        self.freeze('e=c')
        data=f.impact(self.base)[0]
        rows=f.rows(data.encode(),f.OUT)
        peer=next(r for r in rows if (r['change'],r['group'])==('c','配合'))
        hits={r['group']:r['hits'] for r in rows if r['change']=='c'}
        self.assertEqual(hits['SEQUENCE'],'c e g')
        self.assertEqual(hits['止推'],'e g')
        self.assertEqual(peer['hits'],'c e')
        self.assertEqual(peer['peers'],'none')
        self.assertNotIn('c/CHOICE',f.gaps(data))
        self.freeze('e=b')
        rows=f.rows(f.impact(self.base)[0].encode(),f.OUT)
        other=next(r for r in rows if (r['change'],r['group'])==('c','配合'))
        self.assertEqual(other['hits'],'c')
        self.assertEqual(next(r['hits'] for r in rows if r['group']=='SEQUENCE'),'c')
        self.assertNotIn('止推',{r['group'] for r in rows})
        self.assertNotIn('e',other['hits'].split())
        self.freeze('e=pending')
        self.assertIn('c/CHOICE',f.gaps(f.impact(self.base)[0]))
        self.before.write_text(before.replace('g\t轴\te / d\t全部\t6\n',''))
        self.after.write_text(after.replace('g\t轴\te / d\t全部\t6\n',''))
        self.group.write_text('组合\t工序\t改变后核什么\t依据\n配合\tc e\t极差\t实测\n')
        self.freeze('e=c')
        self.assertIn('\tc\t配合\tc e\t',f.impact(self.base)[0])
        self.before.write_text(before)
        self.after.write_text(after)
        self.freeze('e=c')
        self.group.write_text(self.group.read_text().replace('c e','c z'))
        self.freeze('e=c')
        with self.assertRaisesRegex(ValueError,'BAD_GROUP'):
            f.impact(self.base)

    def test_station_order_and_ambiguity(self):
        plan={1:(2.,0.), 2:(0.,2.)}
        actual={'left':(0.,2.),'right':(2.,0.)}
        self.assertEqual(f.station_pairs(plan,actual,0)[1][0],'right')
        for bad in [{'left':(0.,2.),'right':(0.,2.)},{'left':(0.,2.),'right':(2.,1.)}]:
            with self.assertRaisesRegex(ValueError,'MISSING_STATION'):
                f.station_pairs(plan,bad,.001)

    def test_corruption(self):
        with self.assertRaisesRegex(ValueError,'WRONG_REVISION'):
            f.impact(self.base,'C')
        self.after.write_text(self.after.read_text().replace('轴\t起点','轴\tb'))
        self.freeze()
        with self.assertRaisesRegex(ValueError,'CYCLE'):
            f.impact(self.base)

    def test_review_evidence(self):
        self.assertEqual(self.cli('functional-check',self.base,'--revision','B').returncode,2)
        receipt=self.base/f.REVIEW
        ev=self.base/'trace.txt'
        ev.write_text(''.join('\t'.join([f.refs.sha(self.plan),'a',label,m,'试算过程'])+'\n'
                              for label,m in [('SEQUENCE','a b'),('配合','b c')]))
        with receipt.open('w') as out:
            w=csv.writer(out,delimiter='\t')
            w.writerow(f.RESULT.split())
            for label,m in [('SEQUENCE','a b'),('配合','b c')]:
                w.writerow([f.refs.sha(self.plan),'B','service','a',label,m,'reviewed',ev.name,
                            f.refs.sha(ev),'试算过程'])
        self.assertEqual(self.cli('functional-check',self.base,'--revision','B').returncode,0)
        self.freeze('e=b')
        with self.assertRaisesRegex(ValueError,'STALE_OR_EXTRA_RESULT'):
            f.impact(self.base)
        self.freeze()
        receipt.write_text(receipt.read_text().replace('b c','b'))
        with self.assertRaisesRegex(ValueError,'MEMBER_COVERAGE'):
            f.impact(self.base)
        receipt.write_text(receipt.read_text().replace('配合\tb\t','配合\tb c\t'))
        ev.write_text('stale')
        with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):
            f.impact(self.base)


if __name__ == '__main__':
    unittest.main()
