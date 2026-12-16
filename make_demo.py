"""Create a small fictional repository for trying RepoPulse."""
import os
from pathlib import Path
import subprocess
import sys


def make_demo(target):
    target.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

    def git(*args, extra=None):
        subprocess.run(["git", "-C", str(target), "-c", "commit.gpgsign=false", *args],
                       check=True, capture_output=True, env={**env, **(extra or {})})

    git("init", "--quiet", "--template=")
    git("config", "user.name", "Demo Contributor")
    git("config", "user.email", "demo@example.invalid")
    revisions = [
        (1, "README.md", "Cloudberry Notes: sample application"),
        (3, "src/notes.py", "# Fictional offline notes app"),
        (5, "src/notes.py", "# Add a notebook index"),
        (5, "tests/test_notes.py", "# Check empty notebook"),
        (8, "src/storage.py", "# Store data locally"),
        (12, "src/notes.py", "# Add finding a note"),
        (14, "tests/test_notes.py", "# Check filenames with spaces"),
        (14, "src/storage.py", "# Keep write operations atomic"),
        (15, "docs/quick-start.md", "Open a new notebook, then add a note."),
        (18, "src/notes.py", "# Show recent updates"),
        (18, "tests/test_notes.py", "# Check recent order"),
        (22, "src/storage.py", "# Make empty startup predictable"),
    ]
    for day, filename, content in revisions:
        path = target / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(content + "\n")
        git("add", "--", filename)
        timestamp = f"2026-12-{day:02d}T12:00:00+00:00"
        git("commit", "--quiet", "-m", f"Demo update {filename}",
            extra={"GIT_AUTHOR_DATE": timestamp, "GIT_COMMITTER_DATE": timestamp})


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python make_demo.py NEW_DIRECTORY")
    make_demo(Path(sys.argv[1]))
