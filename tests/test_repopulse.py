from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import subprocess
import json
import sys

from make_demo import make_demo
from repopulse import compare_windows, git, render, scan, summarize, terminal_summary, structured_summary


class RepoPulseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.repo = self.path / "demo"

    def test_reads_root_and_limits_scan(self):
        make_demo(self.repo)
        rows = scan(self.repo, 200)
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[-1][2], {b"README.md"})
        self.assertEqual(len(scan(self.repo, 3)), 3)

    def test_summary_has_deterministic_counts(self):
        make_demo(self.repo)
        top, unique, timeline = summarize(scan(self.repo, 50), 2)
        self.assertEqual(top[0], (b"src/notes.py", 4))
        self.assertEqual(unique, 5)
        self.assertEqual(len(timeline), 28)
        self.assertEqual(timeline[-1][0], date(2026, 12, 22))
        self.assertEqual(max(n for _, n in timeline), 2)

    def test_empty_repository(self):
        self.repo.mkdir()
        self.assertEqual(git(self.repo, "init", "--template=").returncode, 0)
        self.assertEqual(scan(self.repo, 10), [])
        self.assertIn("no non-merge commits", render([], 10, False))

    def test_shallow_history_does_not_invent_root_changes(self):
        make_demo(self.repo)
        shallow = self.path / "shallow"
        subprocess.run(["git", "clone", "--quiet", "--depth=1",
                        self.repo.as_uri(), str(shallow)], check=True, capture_output=True)
        self.assertEqual(git(shallow, "rev-parse", "--is-shallow-repository").stdout.strip(), b"true")
        with self.assertRaisesRegex(ValueError, "Shallow Git history"):
            scan(shallow, 60)
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / "repopulse.py"),
                   str(shallow), "--json"]
        result = subprocess.run(command, cwd=self.path, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("RepoPulse will not fetch", result.stderr)
        self.assertTrue((shallow / ".git" / "shallow").exists())
        result = subprocess.run(command[:-1] + ["--output", "invalid.html"],
                                cwd=self.path, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.path / "invalid.html").exists())

    def test_wrong_folder(self):
        with self.assertRaisesRegex(ValueError, "local Git repository"):
            scan(self.path, 10)

    def test_paths_and_commit_hashes_hidden_by_default(self):
        data = [("a"*40, date(2026, 12, 1), {b"private-folder/invoice.txt"})]
        page = render(data, 10, False)
        self.assertNotIn("private-folder", page)
        self.assertNotIn("a"*12, page)
        self.assertIn("File 1", page)

    def test_html_escapes_markup_and_marks_newlines(self):
        data = [("a"*40, date(2026, 12, 1), {b"<img src=x>\ntrack.py"})]
        page = render(data, 10, True)
        self.assertNotIn("<img src=x>", page)
        self.assertIn("&lt;img src=x&gt;␊track.py", page)

    def test_control_characters_are_not_rendered_verbatim(self):
        data = [("a"*40, date(2026, 12, 1), {b"filename\x1b[31m"})]
        self.assertNotIn("\x1b", render(data, 10, True))

    def test_comparison_uses_equal_groups_ignores_unpaired_commit(self):
        rows = [(str(i), date(2026, 12, 22), paths) for i, paths in enumerate([
            {b"new", b"steady"}, {b"new"}, {b"old", b"steady"}, {b"old"}, {b"unpaired"}
        ])]
        self.assertEqual(compare_windows(rows, 3),
                         (2, [(b"new", 0, 2), (b"old", 2, 0)]))
        self.assertEqual(compare_windows(rows, 1), (2, [(b"new", 0, 2)]))
        self.assertIn("final commit in the sample is left out", render(rows, 10, False))

    def test_comparison_handles_sparse_and_unchanged_groups(self):
        row = ("a"*40, date(2026, 12, 22), {b"x"})
        self.assertIn("At least two", render([row], 10, False))
        self.assertIn("No file changed frequency", render([row, row], 10, False))

    def test_comparison_uses_same_masked_labels_and_escapes_paths(self):
        rows = [("a"*40, date(2026, 12, 22), {b"<test>.txt"}),
                ("b"*40, date(2026, 12, 21), {b"old.txt"})]
        private = render(rows, 10, False)
        self.assertEqual(private.count("<code>File 1</code>"), 2)
        self.assertNotIn("old.txt", private)
        self.assertNotIn("<test>", private)
        self.assertIn("&lt;test&gt;.txt</code></td><td>0</td><td>1</td><td>+1", render(rows, 10, True))

    def test_trend_controls_are_progressively_enhanced(self):
        rows = [("a"*40, date(2026, 12, 22), {b"up"}),
                ("b"*40, date(2026, 12, 21), {b"down"})]
        page = render(rows, 10, False)
        self.assertIn('id="trend-controls" hidden', page)
        self.assertIn('data-trend="all" aria-controls="activity-changes" aria-pressed="true"', page)
        self.assertIn('data-direction="rising"', page)
        self.assertIn('data-direction="cooling"', page)
        self.assertIn('prefers-reduced-motion:reduce', page)
        self.assertNotIn('id="trend-controls"', render([rows[0]], 10, False))

    def test_cli_creates_masked_report_and_never_overwrites(self):
        make_demo(self.repo)
        out = self.path / "report.html"
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / "repopulse.py"),
                   str(self.repo), "--output", str(out)]
        subprocess.run(command, capture_output=True, check=True)
        html = out.read_text(encoding="utf-8")
        self.assertIn("Where activity shifted", html)
        self.assertNotIn("src/notes.py", html)
        retry = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(retry.returncode, 0)
        self.assertIn("Output already exists", retry.stderr)
        self.assertEqual(out.read_text(encoding="utf-8"), html)

    def test_summary_cli_writes_no_report_and_shows_paths_only_on_request(self):
        make_demo(self.repo)
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / "repopulse.py"),
                   str(self.repo), "--summary", "--top", "2"]
        masked = subprocess.run(command, cwd=self.path, check=True, capture_output=True, text=True).stdout
        self.assertIn("Commits scanned: 12 | Files touched: 5", masked)
        self.assertIn("first 6 commits vs. next 6", masked)
        self.assertIn("File ", masked)
        self.assertNotIn("src/notes.py", masked)
        self.assertNotIn(scan(self.repo, 1)[0][0][:12], masked)
        shown = subprocess.run(command + ["--include-paths"], cwd=self.path,
                               check=True, capture_output=True, text=True).stdout
        self.assertIn("3 -> 1 (-2)  src/notes.py", shown)
        self.assertNotIn(scan(self.repo, 1)[0][0][:12], shown)
        self.assertEqual(list(self.path.iterdir()), [self.repo])

    def test_summary_cli_rejects_output_path(self):
        make_demo(self.repo)
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / "repopulse.py"),
                   str(self.repo), "--summary", "--output", "report.html"]
        result = subprocess.run(command, cwd=self.path, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.path / "report.html").exists())

    def test_summary_handles_empty_and_single_commit_samples(self):
        self.assertIn("No non-merge commits", terminal_summary([], 1, False))
        one = [("a"*40, date(2026, 12, 22), set())]
        summary = terminal_summary(one, 1, False)
        self.assertIn("No changed files", summary)
        self.assertIn("At least two", summary)

    def test_summary_escapes_control_characters_and_reports_odd_window(self):
        rows = [("a"*40, date(2026, 12, 22), {b"weird\nname\x1b.py"}),
                ("b"*40, date(2026, 12, 21), set()),
                ("c"*40, date(2026, 12, 20), {b"unpaired"})]
        summary = terminal_summary(rows, 1, True)
        self.assertIn("weird␊name�.py", summary)
        self.assertNotIn("\x1b", summary)
        self.assertIn("The final commit is omitted", summary)


    def test_structured_summary_fictional_counts_and_masking(self):
        make_demo(self.repo)
        data = scan(self.repo, 60)
        report = structured_summary(data, 2, False)
        self.assertEqual(report["schema_version"], 1)
        self.assertFalse(report["paths_included"])
        self.assertEqual(report["commits_scanned"], 12)
        self.assertEqual(report["files_touched"], 5)
        self.assertEqual(report["activity"]["peak_daily_count"], 2)
        self.assertEqual(len(report["activity"]["days"]), 28)
        self.assertEqual(report["activity"]["ending_date"], "2026-12-22")
        self.assertEqual(sum(day["commits"] for day in report["activity"]["days"]), 12)
        self.assertEqual(len(report["ranked_files"]), 2)
        self.assertEqual(report["ranked_files"][0]["commits"], 4)
        self.assertEqual(report["activity_shifts"]["commits_per_group"], 6)
        labels = report["ranked_files"][0]["file"]
        cooling = next(row for row in report["activity_shifts"]["files"] if row["file"] == labels)
        self.assertEqual((cooling["earlier"], cooling["recent"], cooling["change"]), (3, 1, -2))
        serialized = json.dumps(report)
        self.assertNotIn("src/notes.py", serialized)
        for sha, _, _ in data:
            self.assertNotIn(sha[:12], serialized)

    def test_structured_summary_empty_and_odd_samples(self):
        empty = structured_summary([], 3, False)
        self.assertEqual(empty["activity"]["days"], [])
        self.assertIsNone(empty["activity"]["ending_date"])
        self.assertEqual(empty["activity"]["peak_daily_count"], 0)
        self.assertEqual(empty["activity_shifts"]["omitted_commits"], 0)
        rows = [("a"*40, date(2026, 12, 22), {b"odd\npath\x1b.py"}),
                ("b"*40, date(2026, 12, 20), set()),
                ("c"*40, date(2026, 12, 19), {b"unpaired"})]
        report = structured_summary(rows, 3, True)
        self.assertEqual(report["activity_shifts"]["omitted_commits"], 1)
        self.assertTrue(report["paths_included"])
        self.assertEqual(report["activity_shifts"]["files"], [
            {"file": "odd␊path�.py", "earlier": 0, "recent": 1, "change": 1}])

    def test_json_cli_is_parseable_and_writes_no_file(self):
        make_demo(self.repo)
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / "repopulse.py"),
                   str(self.repo), "--json", "--top", "1"]
        result = subprocess.run(command, cwd=self.path, check=True, capture_output=True, text=True)
        self.assertEqual(result.stderr, "")
        self.assertEqual(len(json.loads(result.stdout)["ranked_files"]), 1)
        shown = subprocess.run(command + ["--include-paths"], cwd=self.path,
                               check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(shown.stdout)["ranked_files"][0]["file"], "src/notes.py")
        self.assertEqual(list(self.path.iterdir()), [self.repo])
        for conflict in (["--summary"], ["--output", "report.html"]):
            failed = subprocess.run(command + conflict, cwd=self.path, capture_output=True, text=True)
            self.assertEqual(failed.returncode, 2)
            self.assertEqual(failed.stdout, "")
        self.assertEqual(list(self.path.iterdir()), [self.repo])


if __name__ == "__main__":
    unittest.main()
