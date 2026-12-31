import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
SKILLS = ROOT / "skills"
PROGRESS = SKILLS / "task-harness/scripts/progress.py"
REDUCE = SKILLS / "mcp-trim/scripts/reduce.py"
SCORE = SKILLS / "agent-evals/scripts/score.py"
PYTHON = sys.executable


class Verification(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.state = self.work / "state"

    def invoke(self, *args, code=0, cwd=None, data=None):
        run = subprocess.run([PYTHON, *args], cwd=cwd or self.work, timeout=12, input=data,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stderr + run.stdout[:300])
        return run.stdout

    def task(self, *args, **options):
        return self.invoke(PROGRESS, self.state, *args, **options)

    def test_skill_manifests(self):
        validator = Path.home() / ".codex/skills/.system/skill-creator/scripts/quick_validate.py"
        for helper in (PROGRESS, REDUCE, SCORE):
            with self.subTest(helper=helper.name):
                self.invoke(validator, helper.parents[1])

    def test_repair_resume_regression(self):
        self.task("init", "Normalize labels", "Keep case", "Strip edges", "Regression")
        module = self.work / "labels.py"
        module.write_text("def clean(text): return text\n")
        command = ["check", "1", "--", PYTHON, "-B", "-c",
                   "from labels import clean\nassert clean(' Hi ') == 'Hi'"]
        result = json.loads(self.task(*command, code=1))
        self.assertEqual(result["done"], 0)
        self.assertIn("AssertionError", Path(result["last"]["log"]).read_text())
        self.task("note", "Keep internal spaces")
        module.write_text("def clean(text): return text.strip()\n")
        self.task(*command)
        resumed = json.loads(self.task("show"))
        self.assertEqual(resumed["note"], "Keep internal spaces")
        self.assertEqual(resumed["next"], {"step": 2, "accept": "Regression"})
        result = self.task("check", "2", "--", PYTHON, "-B", "-c",
                           "from labels import clean\nassert clean(' A  B ') == 'A  B'")
        self.assertIsNone(json.loads(result)["next"])
        self.assertEqual(len((self.state / "checks.jsonl").read_text().splitlines()), 3)
        self.assertEqual(json.loads(self.task("reopen", "1"))["done"], 0)

    def test_no_skip_or_wrong_root(self):
        self.task("init", "Goal", "limits", "one", "two")
        self.task("init", "new", "limits", "one", code=1)
        self.task("check", "2", "--", "true", code=2)
        self.task("show", cwd=self.state, code=2)
        self.assertEqual(json.loads(self.task("show"))["done"], 0)

    def test_timeout_and_missing_command(self):
        self.task("init", "Goal", "limits", "one")
        result = self.task("check", "--timeout", "1", "1", "--", PYTHON,
                           "-c", "import time; time.sleep(10)", code=1)
        self.assertEqual(json.loads(result)["last"]["result"], "timeout")
        result = self.task("check", "1", "--", "./nonexistent", code=1)
        self.assertEqual(json.loads(result)["last"]["result"], "launch_error")
        self.assertEqual(json.loads(self.task("show"))["done"], 0)

    def test_bounded_summary(self):
        self.task("init", "goal", "limits", *[str(index) * 80 for index in range(100)])
        result = self.task("check", "1", "--", PYTHON, "-c", "print('x'*100000)")
        self.assertLess(len(result.encode()), 600)
        self.assertGreater(Path(json.loads(result)["last"]["log"]).stat().st_size, 99999)

    def reduce(self, data, *args, code=0):
        return self.invoke(REDUCE, "-", "--id", "id", "--fields", "id", *args,
                           code=code, data=data)

    def test_mcp_volume_privacy_and_deduplication(self):
        rows = [dict(id=index, active=index % 2 == 0, private="SECRET" * 20)
                for index in range(10000)]
        data = "\n".join(map(json.dumps, rows + rows[:2]))
        output = self.reduce(data, "--where", "active", "true", "--limit", "3", "--bytes", "256")
        self.assertLessEqual(len(output.encode()), 256)
        self.assertEqual(json.loads(output), dict(rows=10002, unique=10000, duplicates=2,
                         matched=5000, omitted=4997, sample=[{"id": 0}, {"id": 2}, {"id": 4}]))

    def test_conflicting_pages_and_invalid_data(self):
        for data in ['{"id":1}\n{"id":1,"alt":1}', '{"id":1,"id":2}', '{}', 'null', 'bad']:
            with self.subTest(data=data):
                self.assertFalse(self.reduce(data, code=2))

    def test_typed_filter_utf8_and_empty(self):
        self.assertEqual(json.loads(self.reduce(""))["rows"], 0)
        data = '{"id":"甲","value":1}\n{"id":"乙","value":true}'
        output = self.reduce(data, "--where", "value", "true")
        self.assertEqual(json.loads(output)["sample"], [{"id": "乙"}])
        output = self.reduce(json.dumps({"id": "甲" * 1000}), "--bytes", "128")
        self.assertEqual(json.loads(output)["omitted"], 1)
        self.assertLessEqual(len(output.encode()), 128)

    def test_real_codex_mcp_inventory(self):
        response = subprocess.run(["codex", "mcp", "list", "--json"], check=True,
                                  capture_output=True, timeout=30)
        servers = json.loads(response.stdout)
        data = "\n".join(json.dumps(dict(id=item["name"], enabled=item["enabled"]))
                         for item in servers)
        result = json.loads(self.reduce(data, "--where", "enabled", "true", "--limit", "0"))
        self.assertEqual(result["matched"], sum(item["enabled"] for item in servers))
        self.assertEqual(result["sample"], [])

    def grade(self, observations, code=0, trials=2):
        expected = self.work / "expected"
        actual = self.work / "observed"
        expected.write_text('{"case":"one","expected":1}\n{"case":"two","expected":2}\n')
        actual.write_text("\n".join(map(json.dumps, observations)))
        return self.invoke(SCORE, expected, actual, "--k", str(trials), code=code)

    def test_pass_metrics_and_strict_types(self):
        rows = [dict(case=name, trial=trial, actual=value)
                for name, value in [("one", 1), ("two", 2)] for trial in [1, 2]]
        self.assertEqual(json.loads(self.grade(rows))["pass^k"], 1)
        rows[0]["actual"] = True
        result = json.loads(self.grade(rows, code=1))
        self.assertEqual((result["pass@k"], result["pass^k"]), (1, 0.5))
        self.assertEqual(result["failed"], 1)

    def test_missing_and_infrastructure(self):
        result = json.loads(self.grade([dict(case="two", trial=1, error="timeout")], code=2))
        self.assertEqual((result["missing"], result["errors"]), (3, 1))
        self.assertNotIn("pass@k", result)

    def test_invalid_trials(self):
        valid = dict(case="one", trial=1, actual=1)
        for rows in [[valid, valid], [dict(valid, trial=0)], [dict(valid, trial=True)],
                     [dict(valid, case="extra")], [dict(valid, error="error")]]:
            with self.subTest(rows=rows):
                self.assertFalse(self.grade(rows, code=2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
