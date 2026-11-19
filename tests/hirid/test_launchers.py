"""Run the actual batch launchers from a simulated Slurm spool with a recording Python."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]


class Launchers(unittest.TestCase):
    def exercise(self, launcher, mode):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            checkout = root / 'checkout with spaces'
            code = checkout / 'src' / 'hirid'
            code.mkdir(parents=True)
            (code / 'recover.py').touch()
            (code / 'audit.py').touch()
            (code / 'convert_frozen.py').touch()
            (code / 'infer_frozen.py').touch()
            recording = root / 'calls.jsonl'
            interpreter = root / 'recording python'
            interpreter.write_text('#!/usr/bin/env python3\nimport json,os,sys\n'
                'with open(os.environ["HIRID_TEST_CALLS"],"a") as f:\n'
                '    f.write(json.dumps(sys.argv[1:])+"\\n")\n')
            interpreter.chmod(0o755)
            spool = root / 'spool' / 'job123'
            spool.mkdir(parents=True)
            source = REPO / 'src' / 'hirid' / launcher
            script = spool / 'slurm_script'
            shutil.copyfile(source, script)
            env = dict(os.environ)
            env.pop('HIRID_CODE_ROOT', None)
            env.update(SLURM_JOB_ID='123', SLURM_SUBMIT_DIR=str(checkout),
                HIRID_PYTHON=str(interpreter), HIRID_ROOT=str(root / 'data'),
                HIRID_TEST_CALLS=str(recording))
            if mode == 'direct':
                script = code / launcher
                shutil.copyfile(source, script)
                # Interactive Jupyter jobs may carry an unrelated inherited submit dir.
                env['SLURM_SUBMIT_DIR'] = str(root / 'ondemand')
            elif mode == 'override':
                env['SLURM_SUBMIT_DIR'] = str(root / 'ondemand')
                env['HIRID_CODE_ROOT'] = str(checkout)
            elif mode == 'missing':
                env['SLURM_SUBMIT_DIR'] = str(root / 'missing')
            result = subprocess.run(['bash', str(script)], env=env, cwd=spool,
                capture_output=True, text=True)
            if mode == 'missing':
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('HiRID code not found', result.stderr)
                self.assertFalse(recording.exists())
                return
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = [json.loads(line) for line in recording.read_text().splitlines()]
            script_calls = [c for c in calls if c[0].endswith('.py')]
            expected = 'recover.py' if launcher == 'run_cpu.sh' else 'convert_frozen.py'
            self.assertEqual(Path(script_calls[0][0]).resolve(), (code / expected).resolve())
            for call in calls:
                if call[0].endswith('.py'):
                    self.assertEqual(Path(call[0]).parent.resolve(), code.resolve())
            if launcher == 'run_cpu.sh':
                suite = next(c for c in calls if c[:2] == ['-m', 'unittest'])
                self.assertEqual(Path(suite[suite.index('-s') + 1]).resolve(),
                    (checkout / 'tests' / 'hirid').resolve())

    def test_spooled_scripts_use_submission_checkout(self):
        for launcher in ('run_cpu.sh', 'run_frozen.sh'):
            with self.subTest(launcher=launcher): self.exercise(launcher, 'spooled')

    def test_direct_scripts_ignore_unrelated_inherited_submit_directory(self):
        for launcher in ('run_cpu.sh', 'run_frozen.sh'):
            with self.subTest(launcher=launcher): self.exercise(launcher, 'direct')

    def test_explicit_code_root_supports_submission_from_another_directory(self):
        for launcher in ('run_cpu.sh', 'run_frozen.sh'):
            with self.subTest(launcher=launcher): self.exercise(launcher, 'override')

    def test_missing_checkout_fails_before_python_runs(self):
        for launcher in ('run_cpu.sh', 'run_frozen.sh'):
            with self.subTest(launcher=launcher): self.exercise(launcher, 'missing')


if __name__ == '__main__': unittest.main()
