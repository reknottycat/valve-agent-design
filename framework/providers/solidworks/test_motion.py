from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from motion import drive_distance, sample_distance_stages


class RebuildTest(TestCase):
    def setUp(self):
        self.doc = SimpleNamespace(GetType=lambda: 2, IsOpenedReadOnly=True,
                                   ForceRebuild3=Mock(return_value=True),
                                   Extension=SimpleNamespace(NeedsRebuild2=0))
        self.component = SimpleNamespace(GetConstrainedStatus=lambda: 3, IsFixed=False,
                                         Transform2=SimpleNamespace(ArrayData=tuple(range(16))))
        self.dimension = SimpleNamespace(SystemValue=0.0)

    def take(self):
        return drive_distance(doc=self.doc, dimension=self.dimension,
                              component=self.component, setting_m=0.004)

    def test_once_per_step_and_no_implicit_retry(self):
        self.assertTrue(self.take().motion.constrained)
        self.doc.ForceRebuild3.assert_called_once_with(False)
        self.component.GetConstrainedStatus = 2
        next_read = self.take()
        self.assertEqual(next_read.constraint_code, 2)
        self.assertFalse(next_read.motion.constrained)
        self.assertEqual(len(next_read.motion.transform), 13)
        self.assertEqual(self.doc.ForceRebuild3.call_count, 2)

    def test_stale_or_failed_rebuild_never_a_success(self):
        self.doc.Extension.NeedsRebuild2 = 1
        self.assertFalse(self.take().motion.constrained)
        self.doc.Extension.NeedsRebuild2 = 0
        self.doc.ForceRebuild3.return_value = False
        self.assertFalse(self.take().motion.constrained)

    def test_reject_writable_and_fixed_before_changing_the_mate(self):
        self.doc.IsOpenedReadOnly = False
        with self.assertRaises(ValueError):
            self.take()
        self.doc.IsOpenedReadOnly = True
        self.component.IsFixed = True
        with self.assertRaises(ValueError):
            self.take()
        self.assertEqual(self.dimension.SystemValue, 0.0)
        self.doc.ForceRebuild3.assert_not_called()

    def stages(self, ref=None):
        return sample_distance_stages(doc=self.doc, dimension=self.dimension,
                                      component=self.component, setting_m=0.005,
                                      reference=ref)

    def test_single_edit_two_observations_do_not_mask_transient_free_motion(self):
        history = []
        ref = SimpleNamespace(IsFixed=True, GetConstrainedStatus=3,
                              Transform2=SimpleNamespace(ArrayData=list(range(16))))
        def edit():
            history.append('edit')
            self.component.GetConstrainedStatus = 2
            return True

        def full(top_only):
            history.append('full')
            self.component.GetConstrainedStatus = 3
            ref.Transform2.ArrayData[11] += 0.002
            return True

        self.doc.EditRebuild3 = edit
        self.doc.ForceRebuild3.side_effect = full
        result = self.stages(ref)
        self.assertEqual(history, ['edit', 'full'])
        self.assertFalse(result.edited.motion.constrained)
        self.assertTrue(result.rebuilt.motion.constrained)
        self.assertFalse(result.both_constrained)
        self.assertNotEqual(result.edited.reference.transform, result.rebuilt.reference.transform)

    def test_rebuild_error_or_floating_reference_blocks_both(self):
        self.doc.EditRebuild3 = True
        self.doc.ForceRebuild3.return_value = False
        self.assertFalse(self.stages().both_constrained)
        with self.assertRaises(ValueError):
            self.stages(SimpleNamespace(IsFixed=False))
        self.doc.ForceRebuild3.assert_called_once_with(False)
