"""RepoPulse: turn local Git history into an offline review of change activity."""
import argparse
from collections import Counter
from datetime import date, timedelta
from html import escape
import json
import os
from pathlib import Path
import re
import subprocess
import unicodedata


def git(repo, *args):
    # No shell, pager, lazy fetching, or inherited Git environment overrides.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", LC_ALL="C")
    p = subprocess.run(
        ["git", "--no-pager", "--no-replace-objects", "-c", "core.fsmonitor=false",
         "-C", str(repo), *args],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=10, env=env, check=False,
    )
    return p

def checked(result, message):
    if result.returncode:
        raise ValueError(message)
    return result.stdout

def display(raw):
    text = raw.decode("utf-8", errors="replace")
    return "".join(
        {"\t": "␉", "\n": "␊", "\r": "␍"}.get(c, "�") if unicodedata.category(c).startswith("C") else c
        for c in text
    )

def scan(repo, count):
    checked(git(repo, "rev-parse", "--git-dir"), "Choose a folder inside a local Git repository.")
    # A shallow boundary looks like a root to diff-tree --root. Refuse to
    # invent a change for every file in that snapshot, even if HEAD is valid.
    shallow = checked(git(repo, "rev-parse", "--is-shallow-repository"),
                      "Git could not determine whether this history is complete.").strip()
    if shallow != b"false":
        raise ValueError("Shallow Git history is not supported: use a complete local clone. "
                         "RepoPulse will not fetch missing history.")
    if git(repo, "rev-parse", "--verify", "--quiet", "HEAD").returncode:
        return []
    raw = checked(git(repo, "log", "--no-merges", "-n", str(count),
                      "--format=%H%x09%cs", "HEAD", "--"), "Git could not read this history.")
    commits = []
    for entry in raw.decode("ascii").splitlines():
        sha, timestamp = entry.split("\t", maxsplit=1)
        if not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", sha):
            raise ValueError("Git returned an unexpected commit ID.")
        changed = checked(git(repo, "diff-tree", "--root", "-r", "--no-commit-id",
                              "--no-renames", "--no-ext-diff", "--no-textconv",
                              "--name-only", "-z", sha, "--"),
                          "Could not read a commit locally. Check for missing Git objects.")
        paths = set(changed.rstrip(b"\0").split(b"\0")) if changed else set()
        commits.append((sha, date.fromisoformat(timestamp), paths))
    return commits

def summarize(commits, top):
    files = Counter()
    days = Counter()
    for _, timestamp, paths in commits:
        files.update(paths)
        days[timestamp] += 1
    ranked = sorted(files.items(), key=lambda item: (-item[1], item[0]))[:top]
    if not days:
        return ranked, len(files), []
    latest = max(days)
    timeline = [(d, days[d]) for d in (latest-timedelta(days=i) for i in range(27, -1, -1))]
    return ranked, len(files), timeline

def compare_windows(commits, top):
    """Compare equal-sized adjacent slices in Git's returned order."""
    width = len(commits) // 2
    newer, earlier = Counter(), Counter()
    for _, _, paths in commits[:width]:
        newer.update(paths)
    for _, _, paths in commits[width:2 * width]:
        earlier.update(paths)
    changes = [(path, earlier[path], newer[path]) for path in earlier.keys() | newer.keys()
               if earlier[path] != newer[path]]
    changes.sort(key=lambda row: (-abs(row[2] - row[1]), row[0]))
    return width, changes[:top]


def file_labels(commits, include_paths):
    if include_paths:
        return display
    labels = {path: i for i, path in enumerate(
        sorted({path for _, _, paths in commits for path in paths}), 1
    )}
    return lambda path: f"File {labels[path]}"


def terminal_summary(commits, top, include_paths):
    ranked, unique, timeline = summarize(commits, top)
    names = file_labels(commits, include_paths)
    lines = [f"Commits scanned: {len(commits)} | Files touched: {unique}"]
    if not commits:
        return "\n".join([*lines, "No non-merge commits in this sample."])
    lines.append(f"28-day activity peak: {max(n for _, n in timeline)} (ending {timeline[-1][0]})")
    if ranked:
        lines.extend(["", "Frequently changed files (commits touching each file):"])
        lines.extend(f"  {n:>3}  {names(path)}" for path, n in ranked)
    else:
        lines.append("No changed files in this sample.")
    width, changes = compare_windows(commits, top)
    if width:
        lines.extend(["", f"Activity shifts (first {width} commits vs. next {width}; earlier -> recent):"])
        if len(commits) % 2:
            lines.append("  The final commit is omitted from this comparison.")
        if changes:
            lines.extend(f"  {before} -> {after} ({after - before:+d})  {names(path)}"
                         for path, before, after in changes)
        else:
            lines.append("  No file changed frequency between these groups.")
    else:
        lines.append("At least two non-merge commits are needed to compare activity.")
    lines.extend(["", "Paths included; review before sharing." if include_paths
                  else "File paths hidden; review counts and dates before sharing."])
    return "\n".join(lines)


def structured_summary(commits, top, include_paths):
    """Versioned activity data for scripts; never includes commit IDs."""
    ranked, unique, timeline = summarize(commits, top)
    width, changes = compare_windows(commits, top)
    names = file_labels(commits, include_paths)
    return {
        "schema_version": 1,
        "paths_included": include_paths,
        "commits_scanned": len(commits),
        "files_touched": unique,
        "activity": {
            "window_days": 28,
            "ending_date": timeline[-1][0].isoformat() if timeline else None,
            "peak_daily_count": max((n for _, n in timeline), default=0),
            "days": [{"date": day.isoformat(), "commits": n} for day, n in timeline],
        },
        "ranked_files": [{"file": names(path), "commits": n} for path, n in ranked],
        "activity_shifts": {
            "commits_per_group": width,
            "omitted_commits": len(commits) - 2 * width,
            "files": [{"file": names(path), "earlier": before, "recent": after,
                       "change": after - before} for path, before, after in changes],
        },
    }


def comparison_html(commits, top, names):
    width, changes = compare_windows(commits, top)
    if not width:
        return '<p class="muted">At least two non-merge commits are needed to compare activity.</p>'
    noun = "commit" if width == 1 else "commits"
    leftover = " The final commit in the sample is left out of this comparison." if len(commits) % 2 else ""
    note = (f'<p class="muted">The first {width} {noun} from HEAD versus the next {width}, in the '
            f'order Git returns them. These are commit groups, not time periods.{leftover}</p>')
    if not changes:
        return note + '<p class="muted">No file changed frequency between these groups.</p>'
    rows = "".join(f'<tr data-direction="{"rising" if after > before else "cooling"}">'
                   f'<td><code>{names(path)}</code></td><td>{before}</td>'
                   f'<td>{after}</td><td>{after - before:+d}</td></tr>'
                   for path, before, after in changes)
    controls = ('<div id="trend-controls" hidden><div class="segments" role="group" aria-label="Filter activity changes">'
                '<button type="button" data-trend="all" aria-controls="activity-changes" aria-pressed="true">All</button>'
                '<button type="button" data-trend="rising" aria-controls="activity-changes" aria-pressed="false">Rising</button>'
                '<button type="button" data-trend="cooling" aria-controls="activity-changes" aria-pressed="false">Cooling</button>'
                '</div><p id="trend-status" class="caption" role="status"></p></div>')
    return note + controls + ('<table class="comparison" id="activity-changes">'
                   '<caption>Largest changes in commits touching each file</caption>'
                   '<thead><tr><th scope="col">File</th><th scope="col">Earlier</th>'
                   '<th scope="col">Recent</th><th scope="col">Change</th></tr></thead>'
                   f'<tbody>{rows}</tbody></table>')


STYLE = """
:root{color-scheme:dark;--bg:#111513;--panel:#1c221f;--line:#38433c;--ink:#f4f8ee;--muted:#b8c8bc;--accent:#a5faa1;font:16px system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink)}main{width:min(1060px,calc(100% - 32px));margin:38px auto 72px}header{padding:16px 0 22px}h1{font-size:clamp(2.7rem,8vw,5.2rem);line-height:1;letter-spacing:-.07em;margin:12px 0}h2{margin-top:0;font-size:1.2rem}
p{line-height:1.55}.label,.caption{font:600 .75rem ui-monospace,monospace;letter-spacing:.055em}.label{color:var(--accent)}.caption,.muted{color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.panel{min-width:0;background:var(--panel);border:1px solid var(--line);border-radius:15px;padding:18px;margin-bottom:12px}
.score strong{display:block;font-size:1.55rem}.graph{display:grid;grid-template-columns:repeat(28,minmax(0,1fr));gap:3px;height:92px;margin-top:16px;align-items:end}.bar{background:var(--accent);height:var(--height);min-height:2px;border-radius:4px 4px 0 0}.axis{display:flex;justify-content:space-between}.row{display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap}
.filter{padding:8px;border-radius:8px;background:var(--bg);color:var(--ink);border:1px solid var(--line);font:inherit}table{width:100%;border-collapse:collapse;font-size:.9rem}th{text-align:left;color:var(--muted)}td,th{border-bottom:1px solid var(--line);padding:.55rem .25rem}td:first-child{overflow-wrap:anywhere}td:last-child,th:last-child{text-align:right}code{font-family:ui-monospace,monospace}.comparison td:not(:first-child),.comparison th:not(:first-child){text-align:right;white-space:nowrap}.comparison caption{text-align:left;color:var(--muted);margin-bottom:.4rem}summary{cursor:pointer}footer{margin-top:20px}
:root [hidden]{display:none!important}
.filter{width:min(100%,17rem);max-width:100%;min-height:44px;transition:width 180ms ease,border-color 180ms ease}
.filter:focus{width:min(100%,26rem);border-color:var(--accent)}
#filter-ui label{display:block;margin-bottom:.4rem}
.segments{--position:0;isolation:isolate;position:relative;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:.25rem;width:min(100%,22rem);border:1px solid var(--line);border-radius:14px;background:var(--bg)}
.segments::before{content:"";position:absolute;z-index:-1;inset-block:.25rem;inset-inline-start:.25rem;width:calc((100% - .5rem)/3);border-radius:10px;background:var(--accent);transform:translateX(calc(var(--position)*100%));transition:transform 180ms cubic-bezier(.2,.75,.3,1)}
.segments button{border:0;background:transparent;color:var(--ink);cursor:pointer;min-height:44px;min-width:0;padding:.35rem .15rem;font:600 .875rem system-ui,sans-serif;border-radius:10px}
.segments button[aria-pressed="true"]{color:var(--bg);font-weight:750}
.segments button:focus-visible{outline-offset:-3px;outline-color:var(--ink)}
.segments button[aria-pressed="true"]:focus-visible{outline-color:var(--bg)}
@media(prefers-reduced-motion:reduce){.filter,.segments::before{transition:none}}
@media(forced-colors:active){.segments::before{display:none}.segments button[aria-pressed="true"]{outline:2px solid Highlight;outline-offset:-4px;color:Highlight}}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
@media(max-width:480px){.grid{gap:6px}.score{padding:10px}.score .caption{font-size:.63rem}.panel{padding:12px}.graph{gap:2px}}
"""
SCRIPT = """
const query=document.getElementById('paths');
const rows=[...document.querySelectorAll('#files tbody tr')];
const status=document.getElementById('matches');
if(query){
  document.getElementById('filter-ui').hidden=false;
  query.addEventListener('input',()=>{
    const term=query.value.trim().toLowerCase();
    let count=0;
    for(const row of rows){
      row.hidden=!row.cells[0].textContent.toLowerCase().includes(term);
      if(!row.hidden)count++;
    }
    status.textContent=count+(count===1?' file shown':' files shown');
  });
}
const trends=document.getElementById('trend-controls');
if(trends){
  const options=[...trends.querySelectorAll('button[data-trend]')];
  const changes=[...document.querySelectorAll('#activity-changes tbody tr')];
  const announcement=document.getElementById('trend-status');
  function showTrend(selected){
    const choice=selected.dataset.trend;
    selected.parentElement.style.setProperty('--position',options.indexOf(selected));
    for(const option of options)option.setAttribute('aria-pressed',String(option===selected));
    let count=0;
    for(const row of changes){
      row.hidden=choice!=='all'&&row.dataset.direction!==choice;
      if(!row.hidden)count++;
    }
    announcement.textContent=count?count+(count===1?' change shown':' changes shown'):'No '+choice+' changes in this sample.';
  }
  for(const option of options)option.addEventListener('click',()=>showTrend(option));
  trends.hidden=false;
  showTrend(options[0]);
}
"""

def render(commits, top, include_paths):
    ranked, unique, timeline = summarize(commits, top)
    peak = max((n for _, n in timeline), default=1) or 1
    graph = "".join(
        f'<div class="bar" style="--height:{n*100//peak}%" title="{day}: {n}"></div>'
        for day, n in timeline
    )
    dates = f'<div class="axis caption"><span>{timeline[0][0]}</span><span>{timeline[-1][0]}</span></div>' if timeline else ""
    graph_details = "".join(f"<li>{day}: {n} commit{'s' if n != 1 else ''}</li>" for day, n in timeline if n)
    labels = file_labels(commits, include_paths)
    names = lambda raw: escape(labels(raw))
    table = "".join(f"<tr><td><code>{names(path)}</code></td><td>{n}</td></tr>" for path, n in ranked)
    recent = "".join(f"<tr><td><code>{sha[:12] if include_paths else f'Commit {i}'}</code> · {day}</td><td>{len(paths)}</td></tr>" for i, (sha, day, paths) in enumerate(commits[:10], 1))
    path_note = "Paths are included by request. Review before sharing." if include_paths else "Paths are hidden by default. Use --include-paths for your own local review."
    if not timeline:
        graph = '<p class="muted">There are no non-merge commits to show yet.</p>'
        dates = ""
    else:
        graph = '<div class="graph" aria-hidden="true">'+graph+'</div>'
    daily = f'<details><summary>Daily activity in text</summary><ul>{graph_details}</ul></details>' if timeline else ""
    path_table = f'<table id="files"><thead><tr><th scope="col">File</th><th scope="col">Commits touching it</th></tr></thead><tbody>{table}</tbody></table>' if table else '<p class="muted">No changed files in this sample.</p>'
    recent_table = f'<table><thead><tr><th scope="col">Commit · date</th><th scope="col">Files touched</th></tr></thead><tbody>{recent}</tbody></table>' if recent else '<p class="muted">No commits in this sample.</p>'
    filter_ui = '<div id="filter-ui" hidden><label for="paths">Filter shown files</label> <input class="filter" id="paths" type="search"><p id="matches" role="status" class="caption"></p></div>' if table else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>RepoPulse · Local Git activity</title><style>{STYLE}</style></head>
<body><main><header><div class="label">OFFLINE / GIT ACTIVITY REPORT</div><h1>RepoPulse</h1>
<p>See where a repository changes most, without sending your history anywhere.</p></header>
<div class="grid"><section class="panel score"><strong>{len(commits)}</strong><span class="caption">COMMITS SCANNED</span></section>
<section class="panel score"><strong>{unique}</strong><span class="caption">FILES TOUCHED</span></section>
<section class="panel score"><strong>{peak if timeline else 0}</strong><span class="caption">PEAK DAILY COUNT</span></section></div>
<section class="panel"><h2>Activity snapshot</h2><p class="muted">28 days ending at the newest date in the sample.</p>{graph}{dates}{daily}</section>
<section class="panel"><h2>Frequently changed files</h2><p class="muted">{path_note}</p>{filter_ui}{path_table}</section>
<section class="panel"><h2>Where activity shifted</h2>{comparison_html(commits, top, names)}</section>
<section class="panel"><h2>Recent commits</h2>{recent_table}</section>
<footer class="caption">HEAD history · Non-merge commits · A file counts once per commit · No author names, messages, remotes, or source contents.</footer>
</main><script>{SCRIPT}</script></body></html>"""

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repository", type=Path, help="local repository or a folder inside it")
    output = p.add_mutually_exclusive_group()
    output.add_argument("-o", "--output", type=Path, help="write HTML (default: repopulse.html)")
    output.add_argument("--summary", action="store_true", help="print a text summary without writing a report")
    output.add_argument("--json", action="store_true", help="print a versioned JSON summary without writing a report")
    p.add_argument("-n", "--commits", type=int, choices=range(1, 201), metavar="1–200", default=60)
    p.add_argument("--top", type=int, choices=range(1, 101), metavar="1–100", default=24)
    p.add_argument("--include-paths", action="store_true", help="show file paths; review before sharing")
    args = p.parse_args()
    try:
        commits = scan(args.repository.resolve(), args.commits)
        if args.json:
            print(json.dumps(structured_summary(commits, args.top, args.include_paths), ensure_ascii=True, indent=2))
            return
        if args.summary:
            print(terminal_summary(commits, args.top, args.include_paths))
            return
        destination = args.output if args.output is not None else Path("repopulse.html")
        html = render(commits, args.top, args.include_paths)
        with destination.open("x", encoding="utf-8") as report:
            report.write(html)
    except FileExistsError:
        p.exit(1, "Output already exists. Choose another filename with --output.\n")
    except (ValueError, OSError, subprocess.TimeoutExpired) as err:
        p.exit(1, f"RepoPulse: {err}\n")
    print(f"Report saved: {destination}")

if __name__ == "__main__":
    main()
