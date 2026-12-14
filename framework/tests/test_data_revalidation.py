"""Data integrity regressions; synthetic fixtures never become project evidence."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import data_revalidation as data
from valve_readiness import audit


class DataReloadGuards(unittest.TestCase):
    def test_production_lock_and_in_repo_inputs_match(self):
        locked = data.load_lock()
        files, result = data.capture(data.ROOT, locked['repository_files'])
        self.assertEqual(result['verified'], result['expected'])
        self.assertEqual(len(locked['geometry_sources']), 17)
        self.assertEqual(len(locked['r1_sources']), 4)
        self.assertIn(locked['paths']['study_contract'], files)

    def test_rehashing_a_different_manifest_cannot_bless_it(self):
        replacement = json.dumps(dict(data.load_lock(), model_id='522-35.4179-02')).encode()
        with mock.patch.object(data, 'read_relative', return_value=replacement):
            with self.assertRaisesRegex(data.DataError, 'PRODUCTION_DATA_LOCK'):
                data.load_lock()

    def test_missing_sources_block_reload_without_external_actions(self):
        with mock.patch('subprocess.run', side_effect=AssertionError('external action')):
            report = audit({'requested_action': 'reload_data'})
        self.assertFalse(report['preflight_pass'])
        self.assertFalse(report['data_integrity_pass'])
        self.assertIn('INCOMPLETE_OR_CHANGED:geometry_inputs', report['errors'])
        self.assertIn('INCOMPLETE_OR_CHANGED:r1_inputs', report['errors'])
        self.assertFalse(report['solver_started'])
        self.assertFalse(report['manufacturing_authorized'])
        self.assertIsNone(report['actual_dp_Pa'])
        self.assertEqual(report['formal_proof']['status'], 'NOT_RUN')

    def test_corrupt_file_never_reaches_authenticated_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'builder.py'
            path.write_bytes(b'raise RuntimeError("this must never run")')
            files, report = data.capture(tmp, {'builder.py': '0' * 64, 'absent': '1' * 64})
            self.assertEqual(files, {})
            self.assertEqual(report['counts'], {'MISSING': 1, 'WRONG_BYTES': 1})

    def test_reader_rejects_escape_symlinks_and_special_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('../file', '/etc/passwd', 'x/../file', 'x\\y', './x', 'x//y'):
                with self.subTest(name=name), self.assertRaises(data.DataError):
                    data.read_relative(root, name)
            (root / 'escape').symlink_to(root.parent, target_is_directory=True)
            with self.assertRaises(data.DataError):
                data.read_relative(root, 'escape/file')
            if hasattr(os, 'mkfifo'):
                os.mkfifo(root / 'pipe')
                with self.assertRaises(data.DataError):
                    data.read_relative(root, 'pipe')

    def test_strict_json_and_literal_only_driver_read(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}'):
            with self.subTest(raw=raw), self.assertRaises(data.DataError):
                data.parse_json(raw)
        with self.assertRaises((ValueError, data.DataError)):
            data._literal_assignments(b'Q_M3H = __import__("os").system("false")', {'Q_M3H'})
        with self.assertRaises(data.DataError):
            data._literal_assignments(b'Q_M3H = 100\nQ_M3H = 200', {'Q_M3H'})

    def test_minus_two_and_psu_scale_are_not_accepted_properties(self):
        for t, s in ((-2, 35), (20, .035), (20, 1000), (float('nan'), 35)):
            with self.subTest(t=t, s=s), self.assertRaises(data.DataError):
                data.property_arithmetic(t, s)

    def test_overlay_cannot_replace_wrong_snapshot_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp); snap, overlay = base / 'snapshot', base / 'restored'
            good = b'synthetic source bytes'
            manifest = {'standards': [{'source_id': 'SYNTHETIC', 'files': [
                {'filename': 'source.txt', 'sha256': hashlib.sha256(good).hexdigest(),
                 'bytes': len(good), 'kind': 'text'}]}]}
            mp = snap / 'runs/fetch_manifest.json'; mp.parent.mkdir(parents=True)
            mp.write_text(json.dumps(manifest))
            locked = {'standards_fetch_manifest': {'path': 'runs/fetch_manifest.json', 'sha256': data.digest(mp.read_bytes())}}
            op = overlay / 'SYNTHETIC/source.txt'; op.parent.mkdir(parents=True); op.write_bytes(good)
            report = data.audit_standard_assets(snap, overlay, locked)
            self.assertEqual(report['counts'], {'VERIFIED': 1})
            self.assertFalse(report['clause_review_repeated'])
            wrong = snap / 'runs/SYNTHETIC/source.txt'; wrong.parent.mkdir(); wrong.write_bytes(b'wrong')
            report = data.audit_standard_assets(snap, overlay, locked)
            self.assertEqual(report['counts'], {'WRONG_BYTES': 1})


@unittest.skipUnless(os.environ.get('VALVE_GEOMETRY_ROOT') and os.environ.get('VALVE_R1_ROOT')
                     and os.environ.get('STANDARDS_KB_SNAPSHOT'), 'Exact private originals required for live integration')
class ActualFrozenData(unittest.TestCase):
    def roots(self):
        return dict(geometry_root=os.environ['VALVE_GEOMETRY_ROOT'], r1_root=os.environ['VALVE_R1_ROOT'],
                    standards_root=os.environ['STANDARDS_KB_SNAPSHOT'],
                    standards_assets_root=os.environ.get('STANDARDS_ASSETS_ROOT'))

    def test_live_originals_produce_conditional_arithmetic_only(self):
        roots = self.roots()
        before = {name: sorted((str(p.relative_to(Path(root))), data.digest(p.read_bytes()))
                              for p in Path(root).rglob('*') if p.is_file())
                  for name, root in roots.items() if root}
        report = data.audit_data(**roots)
        self.assertTrue(report['core_inputs_verified'], report['errors'])
        self.assertEqual(report['data_integrity_pass'], report['source_assets_complete'])
        self.assertEqual(report['preflight_pass'], report['source_assets_complete'])
        self.assertEqual(report['exit_status'], 0 if report['source_assets_complete'] else 1)
        self.assertEqual(report['geometry_inputs']['verified'], 17)
        self.assertEqual(report['r1_inputs']['verified'], 4)
        self.assertEqual(report['property_replay']['values_verified'], 27)
        self.assertEqual(report['standards']['record_count'], 95)
        self.assertEqual(report['standards']['acceptance_findings'], {'HOLD': 9})
        self.assertEqual(report['formula_contract']['status'], 'SOURCE_CONTEXT_BOUND_CONDITIONAL_ARITHMETIC')
        self.assertAlmostEqual(report['formula_contract']['reference']['limit_equivalent_dp_Pa'], 2403.82381594967)
        self.assertIsNone(report['actual_dp_Pa'])
        self.assertIsNone(report['actual_K'])
        self.assertTrue(report['operator_paused'])
        self.assertFalse(report['physical_validated'])
        self.assertEqual(before, {name: sorted((str(p.relative_to(Path(root))), data.digest(p.read_bytes()))
                                             for p in Path(root).rglob('*') if p.is_file())
                                 for name, root in roots.items() if root})

    def test_changed_original_blocks_even_if_all_other_data_matches(self):
        roots = self.roots()
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(roots['geometry_root'], Path(tmp) / 'FDG1')
            changed = Path(tmp) / 'FDG1/source/C2_parameters.json'
            changed.write_bytes(changed.read_bytes() + b'\n')
            roots['geometry_root'] = str(Path(tmp) / 'FDG1')
            report = data.audit_data(**roots)
            self.assertFalse(report['data_integrity_pass'])
            self.assertEqual(report['geometry_inputs']['counts']['WRONG_BYTES'], 1)
            self.assertFalse(report['solver_started'])


if __name__ == '__main__':
    unittest.main()
