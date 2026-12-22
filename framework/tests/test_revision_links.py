"""Public, offline references. Fixture files contain arbitrary bytes, not CAD."""
import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0, str(TOOLS))
import revision_links as rl


class Links(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name)
        self.rev = 'B'
        for k in ('a.sldasm','pin.sldprt','drawing.slddrw','drawing.pdf','other.sldprt'):
            (self.p/k).write_text(k)
        self.files={'axle':'pin.sldprt','hub':'a.sldasm','sketch':'drawing.slddrw','copy':'drawing.pdf'}
        self.plan, self.refs = [], []
        for parent,rel,child,n in [('hub','instance','axle',2),('sketch','view','axle',1),('copy','derived','sketch',1)]:
            rec=[self.rev,'closed',parent,rel,child]
            a,b=(self.files[x] for x in (parent,child))
            h=rl.sha(self.p/b)
            self.plan.append(rec+[n,h])
            for i in range(n):
                self.refs.append(rec+[i,a,rl.sha(self.p/a),b,h])
        self.write()

    def write(self):
        for name,header,data in [(rl.PLAN,rl.PLAN_FIELDS,self.plan),(rl.REFS,rl.REF_FIELDS,self.refs)]:
            with (self.p/name).open('w') as f:
                w=csv.writer(f, delimiter='\t')
                w.writerow(header.split());w.writerows(data)

    def call(self,*args):
        return subprocess.run([sys.executable,'-IB',TOOLS/'engineering_workflow.py',*args],
                              capture_output=True,text=True,cwd=self.p)

    def test_same_filename_real_bytes_different(self):
        before=self.call('revision-check',self.p,'--revision','B')
        self.assertEqual(before.returncode,0,before.stderr)
        old=self.p/'old'/'pin.sldprt'
        old.parent.mkdir();old.write_text('old')
        self.refs[2][-2:]=['old/pin.sldprt',rl.sha(old)]
        self.write()
        req=self.p/'request';req.write_text('核对轴承座总装改版和图纸')
        result=self.call('start',self.p/'job',req,self.p/'a.sldasm')
        self.assertEqual(result.returncode,2,result.stderr)
        for key in ('MIXED_REVISION','closed/copy','closed/sketch','closed/hub'):
            self.assertIn(key,result.stderr)
        self.assertFalse((self.p/'job').exists())

    def test_single_replacement_without_evidence(self):
        (self.p/rl.PLAN).unlink()
        (self.p/rl.REFS).unlink()
        req = self.p/'request'
        req.write_text('更换件号后沿用原总装')
        run = self.call('start', self.p/'case', req, self.p/'pin.sldprt')
        self.assertEqual(run.returncode, 2)
        self.assertIn('NEED_ONE_CONTROLLED_MAP', run.stderr)

    def test_change_and_reuse(self):
        pin=rl.intake([self.p/'drawing.slddrw'])
        (self.p/rl.PIN).write_text(pin)
        rl.recheck(self.p)
        (self.p/'pin.sldprt').write_text('new')
        with self.assertRaisesRegex(ValueError,'CONTENT_CHANGED'):
            rl.recheck(self.p)
        self.refs.pop();self.write()
        with self.assertRaisesRegex(ValueError,'MAP_DRIFT'):
            rl.recheck(self.p)

    def test_config_not_interchangeable(self):
        self.refs[2][1]='open';self.write()
        with self.assertRaisesRegex(ValueError,'COUNT'):
            rl.audit(self.p)
        with self.assertRaisesRegex(ValueError,'WRONG_REVISION'):
            rl.audit(self.p,'A')

    def test_never_fill_missing_reference_from_plan(self):
        self.refs.pop(1);self.write()
        with self.assertRaisesRegex(ValueError,'COUNT'):
            rl.audit(self.p)
        self.refs.insert(0,self.refs[0]);self.write()
        with self.assertRaisesRegex(ValueError,'DUPLICATE'):
            rl.audit(self.p)

    def test_unrelated_and_incomplete(self):
        self.assertIsNone(rl.intake([self.p/'readme.md']))
        with self.assertRaisesRegex(ValueError,'UNBOUND_INPUT'):
            rl.intake([self.p/'other.sldprt'])
        (self.p/rl.REFS).unlink()
        with self.assertRaisesRegex(ValueError,'MISSING_OR_UNSAFE'):
            rl.intake([self.p/'a.sldasm'])

    def test_expected_source_resealed_observations(self):
        changed=self.p/'pin.sldprt';changed.write_text('another')
        for row in self.refs[:3]:
            row[-1]=rl.sha(changed)
        self.write()
        with self.assertRaisesRegex(ValueError,'MIXED_REVISION'):
            rl.audit(self.p)

    def test_independent_delivery_inventory(self):
        assets={'axle':{'工程图':'drawing.slddrw','直接引用':'pin.sldprt'}}
        bom={'axle':{'单台件数':'2','闭位引用':'pin.sldprt','开位引用':'pin.sldprt'}}
        (self.p/'CAD').mkdir()
        for f in self.files.values():
            (self.p/f).rename(self.p/'CAD'/f)
        for row in self.refs:
            for i in (-4,-2):row[i]='CAD/'+row[i]
        self.write()
        pins={f.relative_to(self.p).as_posix():{'SHA256':rl.sha(f)} for f in self.p.rglob('*') if f.is_file()}
        rl.audit(self.p,'B',assets=assets,bom=bom,pins=pins)
        self.plan.pop(1);self.refs.pop(2);self.write()
        with self.assertRaisesRegex(ValueError,'MISSING_VIEW'):
            rl.audit(self.p,'B',assets=assets,bom=bom)

if __name__=='__main__': unittest.main()
