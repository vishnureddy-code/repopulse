# RepoPulse

**See which parts of a Git repository change most.** RepoPulse turns local Git history into a single offline HTML report, with an activity chart, a filterable list of frequently changed files, a recent-commit summary, and a comparison that shows which files are gaining or losing activity.

**[Open the live browser demo](https://repopulse-fictional-demo.vercel.app/)** to explore a report from a fictional Git project. For offline use, download [demo.html](demo.html) and open it in a browser. The offline demo includes the new **All / Rising / Cooling** controls and respects reduced-motion settings. Generating your own report requires no account, hosted service, or additional Python packages.

## Quick start

Install Python 3.10+ and Git. Use a complete local clone (not a shallow clone). Run from this repository:

    python repopulse.py /path/to/local/repo --output overview.html

Then open **overview.html** in your browser. To see the actual file paths and short commit IDs in a report you will keep locally:

    python repopulse.py /path/to/local/repo --include-paths --output local-overview.html

Output files are never overwritten. Choose another output name or remove the old file yourself. Use `--commits` to change the default 60-commit window (up to 200), and `--top` to change the number of ranked files (up to 100).

### Check activity without generating HTML

    python repopulse.py /path/to/local/repo --summary --commits 20 --top 5

This prints the most-touched files and the biggest activity shifts in the terminal. It writes no files and hides paths by default. Add `--include-paths` for a local review with real filenames. The terminal summary never prints commit IDs and cannot be combined with `--output`. To try it with fictional history, run `python make_demo.py demo-repo` first and use `demo-repo` as the repository path.

### Use the data in local scripts

    python make_demo.py demo-repo  # if not already created
    python repopulse.py demo-repo --json --top 5

`--json` writes a versioned JSON summary (schema version 1) to standard output only; redirect it to a file if needed (the shell controls overwriting). An empty history is a valid report with zero counts and an empty timeline. The schema provides `commits_scanned`, `files_touched`, `activity` (28 daily counts and peak), `ranked_files` (file labels and commit counts), and `activity_shifts` (equal group size, omitted commits, and earlier/recent counts with signed changes). The `paths_included` flag identifies whether real filenames are shown. Labels are consistent within a report, but masked labels are not stable across separate reports. Neither summary mode includes commit IDs. Each mode respects `--top`. Do not combine `--json` with `--summary` or `--output`.

For automation, use a complete local checkout; shallow history is rejected because Git treats a shallow boundary as a root and can falsely count every file in the snapshot as changed. RepoPulse never fetches history itself. A successful JSON report exits with status 0; a history or file error exits with status 1 and writes an error to stderr (argument errors return 2). The data reports observations, not a CI quality or risk threshold.

## Reproduce the demo

    python make_demo.py demo-repo
    python repopulse.py demo-repo --include-paths --output fresh-demo.html
    python -m unittest discover -s tests -v

## What the report measures

- Each file counts once per analyzed commit. Rankings reflect change frequency, not code quality, complexity, or risk.
- The report follows local HEAD and skips merge commits. Renames are counted as removal and addition, so a file can have more than one path over time.
- The chart covers 28 days ending at the newest date in the sample. Files are ranked using the entire selected commit sample.
- **Where activity shifted** compares equal groups of commits, not equal periods of time. With 12 commits it compares the first 6 returned from HEAD against the next 6. In an odd-sized sample it leaves out the final commit from this comparison only. Positive change means more commits touched a file in the recent group. The section shows up to `--top` nonzero changes ranked by absolute difference, with ties ordered by raw path.
- The generator reads commit dates and changed paths, not source contents. It never fetches missing objects, sends telemetry, or changes the input repository. It does not include author names, commit messages, or remote URLs.
- Paths and short commit IDs are hidden by default. Even the default report contains activity counts and dates, so review it before sharing.

## Status

0.5.0 preview. See [CHANGELOG.md](CHANGELOG.md) for what changed.
