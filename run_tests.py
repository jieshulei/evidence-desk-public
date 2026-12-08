"""Run tests using a workspace-owned temporary directory on restricted Windows."""
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
scratch = (ROOT / 'tmp' / 'tests').resolve()
if not scratch.is_relative_to(ROOT):
    raise RuntimeError('Temporary directory escaped project')
scratch.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(scratch)
suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
summary = {'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
           'successful': result.wasSuccessful(), 'scope': 'Core retrieval, reference verification and workbench persistence; model calls mocked where noted.'}
test_dir = ROOT / 'data' / '_test'
test_dir.mkdir(parents=True, exist_ok=True)
(test_dir / 'test_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
raise SystemExit(0 if result.wasSuccessful() else 1)
