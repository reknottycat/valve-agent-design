"""Targeted field-change probes. No product vocabulary in the engine."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from candidate import digest
from field_impact import compare_fields
from handoff import apply_delta
from inspect_changes import trace


def sample():
    evidence = {'sheet':'both values', 'desk':'joint and single checks'}
    entities = {'unit':'device','low':'quantity','mid':'quantity','high':'quantity',
                'upper':'quantity','cap':'quantity','rule':'quantity','flag':'operation',
                'joint':'job','left':'job'}
    predicates = {}
    def slot(s,p,o,parents=(),kind='input'):
        predicates[p]=dict(subject_type=entities[s],object_type=entities[o],
                           meaning='meaning of '+p,counterexample='exception '+p)
        return dict(subject=s,predicate=p,object=o,scope='sample',kind=kind,
                    status='HOLD' if kind=='review' else 'CANDIDATE',
                    evidence=['desk' if kind=='review' else 'sheet'],upstream=list(parents))
    claims = {'x':slot('unit','left value','low'),
              'y':slot('unit','right value','mid'),
              'z':slot('unit','spare','cap'),
              'calc':slot('unit','joint value','rule',['x','y'],'derived'),
              'r1':slot('joint','check','flag',['calc'],'review'),
              'r2':slot('left','check','flag',['x'],'review')}
    return evidence, dict(entities=entities,predicates=predicates,claims=claims)


class Fields(unittest.TestCase):
    def setUp(self):
        self.records,self.old=sample()
        self.new=deepcopy(self.old)
        self.c=self.new['claims']
        self.r=dict(self.records)
        self.jobs=['joint','left']

    def report(self):
        return compare_fields(self.records,self.old,digest(self.records),
                              self.r,self.new,digest(self.r),self.jobs)

    def test_record_only_does_not_choose_a_convenient_cause(self):
        row=trace(self.old,self.records,digest(self.records),self.jobs,['sheet'])['changes']['sheet']
        self.assertEqual(row['state'],'ATTRIBUTE_REQUIRED')
        self.assertEqual(row['candidate_subjects'],self.jobs)
        self.assertEqual(row['paths'],{})

    def test_right_only_even_with_refreshed_output_and_record_digest(self):
        self.r['sheet']='right changed'
        self.c['y']['object']='upper'
        self.c['calc']['object']='high'
        self.c['r1']['scope']='recalculated'
        r=self.report()
        self.assertEqual(r['reasons'],{'joint':['y']})
        self.assertEqual(r['field_changes']['y']['paths']['after']['joint'],['y','calc','r1'])
        self.assertEqual(r['field_changes']['y']['before']['value'],'mid')
        self.assertEqual(r['field_changes']['y']['after']['value'],'upper')
        self.assertFalse(r['pending'])
        self.assertIs(r['engineering_release'],False)

    def test_keep_both_independent_causes_of_one_job(self):
        self.c['x']['object']='high'
        self.c['y']['object']='upper'
        self.assertEqual(self.report()['reasons'],{'joint':['x','y'],'left':['x']})

    def test_unused_column_is_not_an_unobserved_record(self):
        self.c['z']['object']='upper'
        r=self.report()
        self.assertEqual(r['review_subjects'],[])
        self.assertIn('z',r['field_changes'])
        self.assertFalse(r['pending'])

    def test_same_result_still_depends_on_the_changed_condition(self):
        self.old['claims']['y']['predicate'] = self.c['y']['predicate'] = 'mode'
        for g in (self.old, self.new):
            g['predicates']['mode'] = g['predicates'].pop('right value')
        self.c['y']['object'] = 'upper'
        self.c['x']['scope'] = 'different limit applicability'
        report = self.report()
        self.assertEqual(report['reasons'], {'joint':['y']})
        self.assertEqual(report['pending_only_subjects'], ['left'])
        self.assertEqual(report['pending'][0]['candidates'], ['joint', 'left'])

    def test_legacy_value_change_cannot_mask_scope_change(self):
        self.c['y'].update(object='upper', scope='only for short duty')
        self.c['z']['scope'] = 'only for short duty'
        report = self.report()
        self.assertEqual(report['reasons'], {'joint':['y']})
        self.assertTrue(report['requires_review'])
        self.assertEqual([i['claim'] for i in report['pending']], ['y', 'z'])
        self.assertEqual(report['pending'][0]['before_scope'], 'sample')
        self.assertEqual(report['pending'][0]['after_scope'], 'only for short duty')
        self.assertEqual({g['value_changed']:g['claims'] for g in report['scope_groups']},
                         {True:['y'], False:['z']})

    def test_reachable_result_can_still_have_conflicting_evidence(self):
        self.c['y']['object'] = 'high'
        self.c['calc'].update(status='CONFLICT', evidence=['desk'])
        report = self.report()
        self.assertEqual(report['reasons'], {'joint':['y']})
        self.assertEqual({i['reason'] for i in report['pending']},
                         {'SOURCE_BINDING_CHANGED', 'STATUS_CHANGED'})

    def test_derived_citation_is_not_a_change_root(self):
        self.c['calc']['evidence'] = ['desk']
        row = trace(self.new,self.r,digest(self.r),self.jobs,['desk'])['changes']['desk']
        self.assertEqual(row['candidate_subjects'], ['joint'])
        self.assertEqual(row['state'], 'ATTRIBUTE_REQUIRED')
        self.assertFalse(row['paths'])

    def test_delta_replaces_entries_and_leaves_initial_graph_intact(self):
        delta = dict(entities={'mid':None}, predicates={},
                     claims={'y':dict(self.c['y'], object='upper')})
        self.new = apply_delta(self.old, delta)
        self.assertEqual(self.report()['reasons'], {'joint':['y']})
        self.assertNotIn('mid', self.new['entities'])
        self.new['claims']['y']['upstream'].append('x')
        self.assertEqual(self.old, sample()[1])
        self.assertFalse(delta['claims']['y']['upstream'])

    def test_reject_bad_delta_and_dangling_dependencies(self):
        empty = dict(entities={}, predicates={}, claims={})
        for patch in ({}, dict(empty, other={}), dict(empty, entities=[]),
                      dict(empty, claims={'missing':None})):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                apply_delta(self.old, patch)
        for edit in ({'y':None}, {'y':{'object':'upper'}}):
            self.new = apply_delta(self.old, dict(empty, claims=edit))
            with self.assertRaises(ValueError):
                self.report()

    def test_updated_evidence_without_a_new_extraction(self):
        self.r['sheet']='changed'
        r=self.report()
        self.assertEqual(r['reasons'],{})
        self.assertEqual(r['pending'][0]['reason'],'SOURCE_WITHOUT_FIELD_DIFF')
        self.assertTrue(r['requires_review'])

    def test_definition_scope_and_unsupported_derived_change(self):
        self.new['predicates']['left value']['meaning']='a new meaning'
        self.c['y']['scope']='new condition'
        self.c['calc']['object']='high'
        r=self.report()
        self.assertEqual(r['reasons'],{})
        self.assertEqual({x['reason'] for x in r['pending']},
                         {'IDENTITY_OR_DEFINITION','SCOPE_REVIEW','OUTPUT_WITHOUT_CHANGED_INPUT'})

    def test_order_only(self):
        self.c['calc']['upstream'].reverse()
        self.assertFalse(self.report()['field_changes'])
        self.assertFalse(self.report()['pending'])

    def test_withdrawal_keeps_the_old_path(self):
        self.c['y']['status']='WITHDRAWN'
        self.c['calc']['upstream']=['x']
        r=self.report()
        self.assertEqual(r['field_changes']['y']['event'],'WITHDRAWN')
        paths=r['field_changes']['y']['paths']
        self.assertEqual(paths['before']['joint'],['y','calc','r1'])
        self.assertEqual(paths['after'],{})
        self.assertEqual(r['pending'][0]['reason'],'DEPENDENCIES_CHANGED')

    def test_renumbering_cannot_invent_a_match(self):
        self.c['zz']=self.c.pop('z')
        r=self.report()
        self.assertEqual(r['field_changes'],{})
        self.assertEqual(len(r['pending']),2)

    def test_nonatomic_and_invalid_pins_rejected(self):
        with self.assertRaisesRegex(ValueError,'frozen version'):
            compare_fields(self.records,self.old,digest(self.records),self.r,self.new,'bad',self.jobs)
        self.c['z']['upstream']=['x']
        with self.assertRaisesRegex(ValueError,'non-atomic'):
            self.report()

    def test_no_hybrid_path(self):
        self.c['y']['object']='high'
        self.c['calc']['upstream']=['x']
        self.c['r2']['upstream']=['calc']
        r=self.report()
        self.assertEqual(r['reasons'],{'joint':['y']})
        self.assertNotIn('left',r['field_changes']['y']['paths']['before'])

    def test_compare_cli_and_ambiguous_exit(self):
        with TemporaryDirectory() as d:
            self.c['y']['object']='high'
            for fn,v in [('old',self.old),('new',self.new),('data',self.records)]:
                (Path(d)/fn).write_text(json.dumps(v))
            cmd=[sys.executable,'-IB',str(ROOT/'inspect_changes.py'),'data','old',
                 '--pin',digest(self.records),'--subjects',*self.jobs]
            ambiguous=subprocess.run(cmd+['--changed','sheet'],cwd=d,capture_output=True)
            self.assertEqual(ambiguous.returncode,2)
            self.assertTrue(json.loads(ambiguous.stdout)['requires_review'])
            b=subprocess.check_output(cmd+['--compare','data','new','--new-pin',digest(self.r)],cwd=d)
            self.assertEqual(json.loads(b)['reasons'],{'joint':['y']})
            delta = dict(entities={},predicates={},claims={'y':self.c['y']})
            (Path(d)/'patch').write_text(json.dumps(delta))
            args = cmd+['--delta','data','patch']
            self.assertEqual(subprocess.check_output(args+['--new-pin',digest(self.r)],cwd=d), b)
            self.assertEqual(subprocess.run(args,cwd=d,capture_output=True).returncode, 2)


class LocationChecks(unittest.TestCase):
    def setUp(self):
        self.data, self.graph = sample()
        self.next = deepcopy(self.graph)
        self.a, self.b = [g['claims'] for g in (self.graph,self.next)]
        self.a['x']['citation'] = {'sheet':'page 1 row 4'}
        self.b['x']['citation'] = {'sheet':'page 1 row 8'}

    def report(self):
        pin = digest(self.data)
        return compare_fields(self.data,self.graph,pin,self.data,self.next,pin,['joint','left'])

    def test_citation_is_separate_from_value_and_condition(self):
        r = self.report()
        self.assertFalse(r['pending'] or r['reasons'])
        self.assertEqual(r['citation_changes']['x']['after'],self.b['x']['citation'])
        self.b['x']['scope'] = 'only for dry operation'
        r = self.report()
        self.assertEqual(r['pending'][0]['candidates'],['joint','left'])
        self.assertTrue(r['requires_review'])

    def test_shared_scope_edits_cannot_clear_a_real_condition(self):
        for k in ['x','y','z']:
            self.a[k]['scope'] = k + ' upper limit 40'
            self.b[k]['scope'] = k + ' upper limit 60'
        r = self.report()
        self.assertEqual(len(r['pending']),3)
        self.assertEqual(len(r['scope_groups']),1)
        group, = r['scope_groups']
        self.assertEqual(group['claims'],['x','y','z'])
        self.assertEqual(group['candidates'],['joint','left'])
        self.assertTrue(r['requires_review'])
        self.assertFalse(r['reasons'])

    def test_citation_cannot_hide_an_actual_input_change(self):
        self.b['x']['object'] = 'high'
        self.assertEqual(self.report()['reasons'],{'joint':['x'],'left':['x']})

    def test_changed_limit_and_qualifier(self):
        self.b['x'].update(object='high', scope='intermittent')
        report = self.report()
        self.assertEqual(report['reasons']['left'],['x'])
        self.assertEqual(report['pending'][0]['reason'],'SCOPE_REVIEW')

    def test_explicit_derived_condition_survives_value_change(self):
        self.b['y']['object'] = 'upper'
        self.b['calc'].update(scope='short duty', citation={'sheet':'page 5'})
        report = self.report()
        self.assertEqual(report['pending'][0]['reason'], 'SCOPE_REVIEW')
        self.assertEqual(report['pending'][0]['claim'], 'calc')
        self.assertEqual(report['reasons'], {'joint':['y']})

    def test_unbound_locator_rejected(self):
        for bad in [{'desk':'p.1'}, {'sheet':''}, 'p.1']:
            self.b['x']['citation'] = bad
            with self.assertRaisesRegex(ValueError,'unbound citation'):
                self.report()


if __name__=='__main__':
    unittest.main()
