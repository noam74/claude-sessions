"""
Mark the current Claude Code session as favorite.
Usage: python fav.py [session_id]
If no session_id given, auto-detects the most recently active session.
"""

import json
import os
import sys
import glob

FAVORITES_FILE = os.path.expanduser("~/.claude/favorites.json")
PROJECTS_DIR = os.path.expanduser("~/.claude/projects")


def load_favorites():
    if os.path.exists(FAVORITES_FILE):
        with open(FAVORITES_FILE, "r", encoding="utf-8") as f:
            favs = json.load(f)
            return list(dict.fromkeys(favs))  # deduplicate
    return []


def save_favorites(favs):
    with open(FAVORITES_FILE, "w", encoding="utf-8") as f:
        json.dump(favs, f, ensure_ascii=False, indent=2)


def find_current_session():
    """Find the most recently modified session file."""
    all_files = glob.glob(os.path.join(PROJECTS_DIR, "**", "*.jsonl"), recursive=True)
    if not all_files:
        return None
    latest = max(all_files, key=os.path.getmtime)
    return os.path.basename(latest).replace(".jsonl", "")


def get_session_preview(session_id):
    """Get the first user message for display."""
    for jsonl_file in glob.glob(os.path.join(PROJECTS_DIR, "**", f"{session_id}.jsonl"), recursive=True):
        with open(jsonl_file, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    d = json.loads(line.strip())
                    if d.get("type") == "user":
                        msg = d.get("message", {})
                        content = msg.get("content", "")
                        if isinstance(content, str) and len(content.strip()) > 3:
                            return content[:100]
                        elif isinstance(content, list):
                            for c in content:
                                if isinstance(c, dict) and c.get("type") == "text" and len(c["text"].strip()) > 3:
                                    return c["text"][:100]
                except (json.JSONDecodeError, KeyError):
                    continue
    return "(no preview)"


def main():
    if len(sys.argv) > 1:
        session_id = sys.argv[1]
    else:
        session_id = find_current_session()
        if not session_id:
            print("[!] No session found.")
            sys.exit(1)

    favs = load_favorites()
    preview = get_session_preview(session_id)

    if session_id in favs:
        favs.remove(session_id)
        print(f"[-] Removed from favorites: {session_id[:12]}...")
    else:
        favs.append(session_id)
        print(f"[+] Added to favorites: {session_id[:12]}...")

    print(f"    {preview}")
    save_favorites(favs)
    print(f"    Total favorites: {len(favs)}")


if __name__ == "__main__":
    main()
