import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
from dataclasses import replace
import tempfile
import unittest
from unittest.mock import patch

import isolated_review as client
from session import Hold, Resources, boundaries, exclusive, read_manifest, safe_to_close, supervise


S = Resources(201, 700, 1, 20600, 29000, 600, 400, 80, 1900, 241, 250)
A, B = r'C:\isolated\a.SLDDRW', r'C:\isolated\a.SLDPRT'
CLEAN = [dict(path=A, active=True, unsaved_changes=False),
         dict(path=B, active=False, unsaved_changes=False)]


class GuardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.log = io.StringIO()

    def go(self, steps, snapshots=None, name='job-a'):
        it = iter(snapshots) if snapshots else None
        supervise(S.pid, name, commands=steps.split(),
                  probe=lambda _: next(it) if it else S, root=self.root, out=self.log)

    def test_no_contact_without_budget(self):
        for key, val, err in (('threads', 3350, 'HIGH_THREADS'),
                              ('commit_free_mb', 9100, 'LOW_COMMIT_FREE_MB'),
                              ('available_mb', 5200, 'LOW_AVAILABLE_MB'),
                              ('gdi', 9000, 'HIGH_GDI'), ('handles', 16710, 'HIGH_HANDLES'),
                              ('resident_mb', None, 'MISSING_RESIDENT_MB')):
            with self.subTest(key=key), self.assertRaisesRegex(Hold, err):
                self.go('BEFORE ACTIVE CLEAN DONE', [replace(S, **{key: val})])
        self.assertNotIn('READY', self.log.getvalue())

    def test_unknown_gui_is_logged_never_inferred(self):
        self.go('BEFORE CLEAN DONE', [replace(S, gdi=None, user=None)]*4)
        self.assertIn('\tNA\tNA\t', self.log.getvalue())
        self.assertIn('LOST_GDI', boundaries(replace(S, gdi=None), S))

    def test_busy_and_released_on_failure(self):
        with exclusive(self.root/'solidworks.lock'):
            with self.assertRaisesRegex(Hold, 'BUSY'):
                self.go('BEFORE')
        with self.assertRaisesRegex(Hold, 'CLIENT_ABORT'):
            self.go('BEFORE ABORT')
        self.go('BEFORE ACTIVE CLEAN DONE')
        self.assertEqual(self.log.getvalue().count('FINISHED'), 1)

    def test_budget_mid_check_retains_lock_and_drains_only(self):
        with self.assertRaisesRegex(Hold, 'RESOURCE_PAUSE'):
            self.go('BEFORE ACTIVE ACTIVE CLEAN DONE',
                    [S, S, replace(S, commit_free_mb=8500), S, S])
        self.assertIn('DRAIN_ONLY', self.log.getvalue())
        self.assertNotIn('FINISHED', self.log.getvalue())

    def test_new_output_folder_does_not_clear_budget(self):
        self.go('BEFORE CLEAN DONE')
        with self.assertRaisesRegex(Hold, 'RETAINED_THREADS'):
            self.go('BEFORE', [replace(S, threads=310)], 'elsewhere')
        self.go('BEFORE CLEAN DONE', [replace(S, birth=800, threads=310)]*4, 'new-instance')

    def test_corrupt_baseline_cannot_become_a_new_start(self):
        self.go('BEFORE CLEAN DONE')
        next((self.root/'baselines').iterdir()).write_text('0')
        with self.assertRaisesRegex(Hold, 'INVALID_BASELINE'):
            self.go('BEFORE')

    def test_no_completed_receipt_on_drop_or_cross_instance(self):
        for text in ('BEFORE', 'BEFORE CLEAN', 'DONE', 'BEFORE BEFORE', 'BEFORE DONE',
                     'CLEAN', 'BEFORE ACTIVE DONE', 'BEFORE ACTIVE STOP'):
            with self.assertRaises(Hold):
                self.go(text)
        with self.assertRaisesRegex(Hold, 'INSTANCE_CHANGED'):
            self.go('BEFORE ACTIVE', [S, S, replace(S, birth=701)])
        self.assertNotIn('FINISHED', self.log.getvalue())

    def test_reserve_one_more_check_not_a_failed_close(self):
        last = replace(S, threads=245)
        self.go('BEFORE CLEAN DONE', [S, S, last, last])
        with self.assertRaisesRegex(Hold, 'NEXT_THREAD_MARGIN'):
            self.go('BEFORE', [last, last], 'second')
        self.go('BEFORE CLEAN DONE')

    def test_fifth_request_refused(self):
        with self.assertRaisesRegex(Hold, 'BATCH_SIZE'):
            self.go('BEFORE CLEAN '*5+'DONE')

    def test_file_identity(self):
        f = self.root/'a.SLDPRT'
        f.write_bytes(b'initial')
        ok = read_manifest(1, io.StringIO(hashlib.sha256(b'initial').hexdigest()+'\t'+str(f)+'\n'))
        ok()
        f.write_bytes(b'changed')
        with self.assertRaisesRegex(Hold, 'COPY_MISMATCH'):
            ok()

    def test_same_title_and_changed_files_are_not_ours(self):
        self.assertTrue(safe_to_close(CLEAN, A, references=[B]))
        cases = [[], CLEAN[:1], CLEAN+CLEAN, CLEAN+[{}], [dict(CLEAN[0], path=r'D:\a.SLDDRW'), CLEAN[1]],
                 [CLEAN[0], dict(path=B)], [CLEAN[0], dict(CLEAN[1], unsaved_changes=True)],
                 [dict(CLEAN[0], active=False), CLEAN[1]], [dict(CLEAN[0], unsaved_changes=0), CLEAN[1]]]
        for bad in cases:
            self.assertFalse(safe_to_close(bad, A, references=[B]))
        for bad in [None, CLEAN, True]:
            self.assertFalse(safe_to_close(CLEAN, A, preexisting=bad, references=[B]))

    def test_reader_handshake_uses_notification(self):
        data = []
        with patch.object(client, 'send', lambda _, b: data.append(json.loads(b))), \
             patch.object(client, 'reader', return_value='{"id":1,"result":{}}'):
            client.rpc(None)
        self.assertNotIn('id', data[1])

    def test_name_injection_and_duplicate_targets(self):
        d = PureWindowsPath('C:/sandbox')
        for n in ('a.SLDDRW', 'a.SLDPRT'):
            (self.root/n).write_text(n)
        valid = 'a.SLDDRW=a.SLDPRT'
        client.plan([valid], d, self.root)
        for bad in ([valid, valid], ['a.SLDDRW=../a.SLDPRT'], ['a.SLDDRW=b.SLDASM'],
                    ['a.SLDDRW=a.SLDPRT\ttest'], []):
            with self.assertRaises(Hold):
                client.plan(bad, d, self.root)

    def test_diagnostic_failure_does_not_discard_edits_or_hold_known_clean_doc(self):
        for dirty in (True, False):
            actions = []
            state = iter([[], CLEAN, [CLEAN[0], dict(CLEAN[1], unsaved_changes=dirty)], []])
            def tool(name, **kwargs):
                actions.append(name)
                if name == 'list_open_documents':
                    return {'documents': next(state)}
                if name == 'open_document':
                    return {'path': A, 'active': True}
                if name == 'list_drawing_views':
                    raise Hold('DIAGNOSTIC_FAILURE')
                self.assertEqual('close_document', name)
                self.assertEqual({'document': A}, kwargs)
                return dict(was_modified=False, action='closed_clean', closed=True, path=A)
            with self.assertRaises(Hold):
                client.review(tool, lambda *a, **kw: None, lambda *a: None, A, B)
            self.assertEqual(actions.count('close_document'), int(not dirty))

    def test_busy_desktop_unchanged(self):
        def tool(name):
            self.assertEqual(name, 'list_open_documents')
            return {'documents': CLEAN}
        with self.assertRaisesRegex(Hold, 'OCCUPIED'):
            client.review(tool, lambda *_: None, lambda *_: None, A, B)
