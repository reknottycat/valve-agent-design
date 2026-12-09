"""Optional actual-byte integration test; never silently substitutes synthetic data."""
from collections import Counter
import json
import os
from pathlib import Path
import sys
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from standards_adapter import AdapterError, StandardsAdapter


@unittest.skipUnless(os.environ.get('STANDARDS_KB_SNAPSHOT'), 'Set STANDARDS_KB_SNAPSHOT to independently retrieved pinned snapshot')
class PinnedRecordTests(unittest.TestCase):
    def test_original_record_and_evidence_preserved(self):
        root = Path(os.environ['STANDARDS_KB_SNAPSHOT'])
        original = json.loads((root / 'kb/data/ГОСТ_1536-76.json').read_bytes())
        expected = next(e for e in original['entries'] if e['id'] == 'D-GOST1536-PN063')
        # Exercise the production default, which pins all four record layers and
        # their reviewed guard code, not the retired single-data-file manifest.
        adapter = StandardsAdapter(root)
        response = adapter.query(record_id='D-GOST1536-PN063')
        self.assertEqual(response['count'], 1)
        record = response['results'][0]['record']
        self.assertEqual(record, expected)
        self.assertEqual(record['evidence']['grade'], 'E1')
        self.assertEqual(record['evidence']['status'], 'UNVERIFIED_CLAUSE')
        self.assertNotIn('As', record['row_keys']['200'])
        self.assertFalse(response['engineering_release'])
        self.assertFalse(response['results'][0]['engineering_release'])
        response_all = adapter.query()
        self.assertEqual(response_all['commit'], '19d586bb53cb452325d815313a895a1dfafa868b')
        self.assertEqual(response_all['count'], 95)
        layers = Counter(row['provenance']['path'].split('/')[1]
                         for row in response_all['results'])
        self.assertEqual(layers, {'data': 13, 'derived': 2, 'formulas': 23, 'parameters': 57})
        self.assertFalse(response_all['engineering_release'])

    def test_legacy_single_record_manifest_is_not_a_current_lock(self):
        root = Path(os.environ['STANDARDS_KB_SNAPSHOT'])
        with self.assertRaisesRegex(AdapterError, 'Production lock SHA256 mismatch'):
            StandardsAdapter(root, BASE / 'pinned-gost1536.manifest.json')
