"""Auto-update Claude Sessions from GitHub before launch."""
import subprocess
import os
import sys

REPO_URL = "https://github.com/nicolas-sage38/claude-sessions.git"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(BASE_DIR)  # Desktop/Outils (git root)


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd or REPO_ROOT, capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def update():
    # Check if git repo exists
    if not os.path.isdir(os.path.join(REPO_ROOT, ".git")):
        print("[update] Not a git repo, skipping update")
        return False

    # Fetch latest
    code, out, err = run(["git", "fetch", "origin", "master"])
    if code != 0:
        print(f"[update] fetch failed: {err}")
        return False

    # Check if behind
    code, local_hash, _ = run(["git", "rev-parse", "HEAD"])
    code, remote_hash, _ = run(["git", "rev-parse", "origin/master"])

    if local_hash == remote_hash:
        print("[update] Already up to date")
        return False

    # Check for local modifications in claude-sessions/
    code, diff_out, _ = run(["git", "diff", "--name-only", "--", "claude-sessions/"])
    if diff_out:
        print(f"[update] Local changes detected, skipping auto-update:\n{diff_out}")
        return False

    # Pull fast-forward only
    code, out, err = run(["git", "merge", "--ff-only", "origin/master"])
    if code != 0:
        print(f"[update] merge failed: {err}")
        return False

    # Read version
    version_file = os.path.join(BASE_DIR, "VERSION")
    version = "?"
    if os.path.isfile(version_file):
        with open(version_file) as f:
            version = f.read().strip()

    print(f"[update] Updated to v{version}")
    return True


if __name__ == "__main__":
    try:
        updated = update()
    except Exception as e:
        print(f"[update] Error: {e}")
    sys.exit(0)
