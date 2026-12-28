"""Synthetic publication workflow, independent of domain-specific labels."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inspect_changes import trace
from candidate import digest
from evidence_roles import check_roles


def demo():
    records = {'guide':'Two editions use a common style guide.',
               'term':'The print edition has a glossary.',
               'binding':'Bind in cloth.', 'todo':'Review both editions.',
               'unread':'Record omitted by the proposed model.'}
    entities = {'print':'edition','web':'edition','style':'rule','glossary':'rule',
                'cloth':'rule','copydesk':'role'}
    predicates = {
        'uses':dict(subject_type='edition',object_type='rule',
                    meaning='Edition uses this rule',counterexample='Coincidental similarity'),
        'check':dict(subject_type='edition',object_type='role',
                    meaning='Review assigned to this desk',counterexample='Approval granted')}
    def fact(s,o,r,parents=(),task=False):
        return dict(subject=s,object=o,predicate='check' if task else 'uses',
                    kind='review' if task else 'fact',scope='copy editing only',
                    status='HOLD' if task else 'CANDIDATE',evidence=[r],upstream=list(parents))
    claims = {'p':fact('print','style','guide'), 'w':fact('web','style','guide'),
              't':fact('print','glossary','term',['p']), 'b':fact('print','cloth','binding'),
              'rp':fact('print','copydesk','todo',['t'],True),
              'rw':fact('web','copydesk','todo',['w'],True)}
    return records, dict(entities=entities,predicates=predicates,claims=claims)


class NewChecks(unittest.TestCase):
    def setUp(self):
        self.records, self.graph = demo()
        self.pin = digest(self.records)
        self.c = self.graph['claims']

    def report(self, changes=('guide', 'term', 'binding', 'unread'), subjects=('print','web')):
        return trace(self.graph,self.records,self.pin,list(subjects),list(changes))

    def test_paired_scope_and_multiple_hops(self):
        r = self.report()
        self.assertIs(r['engineering_release'],False)
        guide = r['changes']['guide']
        self.assertEqual(guide['state'], 'ATTRIBUTE_REQUIRED')
        self.assertEqual(guide['candidate_subjects'], ['print','web'])
        self.assertEqual(guide['paths'], {})
        self.assertEqual(r['changes']['term']['paths'], {'print':['t','rp']})

    def test_empty_vs_missing(self):
        r = self.report()['changes']
        self.assertEqual(r['binding']['state'],'NO_DECLARED_PATH')
        self.assertEqual(r['unread']['state'],'UNOBSERVED')
        self.assertEqual(self.report(['todo'])['changes']['todo']['state'],'UNOBSERVED')

    def test_quoting_a_source_is_not_a_dependency(self):
        self.c['rw']['evidence'].append('term')
        self.assertEqual(set(self.report()['changes']['term']['paths']),{'print'})

    def test_duplicate_task(self):
        self.c['another']=self.c['rp'].copy()
        with self.assertRaisesRegex(ValueError,'coverage'):
            self.report()

    def test_missing_task(self):
        del self.c['rp']
        with self.assertRaisesRegex(ValueError,'coverage'):
            self.report()

    def test_no_upstream(self):
        self.c['rp']['upstream']=[]
        with self.assertRaisesRegex(ValueError,'dependencies'):
            self.report()

    def test_disallow_task_promotion(self):
        self.c['rp']['status']='CANDIDATE'
        with self.assertRaisesRegex(ValueError,'HOLD'):
            self.report()

    def test_incomplete_invocation(self):
        for changes,subjects in (([],['print','web']),(['term','term'],['print','web']),
                                 (['guide'],['print','print']),(['unlisted'],['print','web'])):
            with self.subTest(changes=changes,subjects=subjects), self.assertRaises(ValueError):
                self.report(changes,subjects)

    def test_omitted_edge_is_invisible_to_structure(self):
        self.c['rp']['upstream']=['p']
        r = self.report()
        self.assertEqual(r['changes']['term']['state'],'NO_DECLARED_PATH')
        self.assertFalse(r['engineering_release'])

    def test_unrelated_edge_can_create_false_positive(self):
        self.c['rw']['upstream'].append('b')
        r = self.report()
        self.assertEqual(set(r['changes']['binding']['paths']),{'web'})
        self.assertFalse(r['engineering_release'])


class SourceChecks(unittest.TestCase):
    def setUp(self):
        self.inventory = {'rule':'policy','supplement':'policy','list':'manifest'}
        self.needed = ['policy','manifest']

    def test_multiple_rules_do_not_prove_incompleteness(self):
        result = check_roles(['rule','supplement'],self.inventory,self.needed)
        self.assertEqual(result['status'],'HOLD')
        self.assertEqual(result['missing_roles'],['manifest'])

    def test_prevent_unregistered_reference(self):
        result = check_roles(['rule','list','fake'],self.inventory,self.needed)
        self.assertEqual(result['unregistered'],['fake'])
        self.assertEqual(result['status'],'HOLD')

    def test_presence_is_not_entailment(self):
        result = check_roles(['supplement','list'],self.inventory,self.needed)
        self.assertEqual(result['status'],'ROLES_PRESENT')
        self.assertFalse(result['engineering_release'])

    def test_config_error(self):
        with self.assertRaises(ValueError):
            check_roles([],self.inventory,['nonexistent'])


if __name__ == '__main__':
    unittest.main()
