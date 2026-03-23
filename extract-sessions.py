"""
Claude Code Session Explorer - Data Extractor
Scans ~/.claude/ to build a JSON index of all sessions.
"""

import json
import os
import glob
import sys
from datetime import datetime, timezone
from collections import defaultdict

CLAUDE_DIR = os.path.expanduser("~/.claude")
PROJECTS_DIR = os.path.join(CLAUDE_DIR, "projects")
HISTORY_FILE = os.path.join(CLAUDE_DIR, "history.jsonl")
FAVORITES_FILE = os.path.join(CLAUDE_DIR, "favorites.json")
OUTPUT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sessions-data.json")

# Messages to skip when looking for the first meaningful user message
SKIP_PREFIXES = ("/resume", "/mcp", "/help", "/clear", "/exit", "/quit", "/compact",
                 "/cost", "/doctor", "/init", "/login", "/logout", "/status",
                 "/memory", "/permissions", "/config", "/model", "/bug", "/review",
                 "<local-command-caveat>", "C:/Program Files")


def is_meaningful_msg(text):
    """Return True if the message is a real user prompt, not a CLI command."""
    if not text or len(text.strip()) < 3:
        return False
    t = text.strip()
    for prefix in SKIP_PREFIXES:
        if t.lower().startswith(prefix.lower()):
            return False
    # Single slash command with no real content
    if t.startswith("/") and len(t.split()) <= 2 and len(t) < 30:
        return False
    return True


def parse_history():
    """Parse history.jsonl for session metadata (timestamps, prompts, project)."""
    sessions = defaultdict(lambda: {
        "timestamps": [],
        "prompts": [],
        "project": ""
    })

    if not os.path.exists(HISTORY_FILE):
        return sessions

    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        for line in f:
            try:
                d = json.loads(line.strip())
                sid = d.get("sessionId", "")
                if not sid:
                    continue
                ts = d.get("timestamp", 0)
                display = d.get("display", "").strip()
                project = d.get("project", "")

                sessions[sid]["timestamps"].append(ts)
                sessions[sid]["project"] = project

                if is_meaningful_msg(display):
                    sessions[sid]["prompts"].append(display)
            except (json.JSONDecodeError, KeyError):
                continue

    return sessions


def scan_session_files():
    """Scan project directories for session .jsonl files."""
    session_files = {}

    if not os.path.exists(PROJECTS_DIR):
        return session_files

    for proj_dir in glob.glob(os.path.join(PROJECTS_DIR, "*")):
        if not os.path.isdir(proj_dir):
            continue

        proj_name = os.path.basename(proj_dir)

        for jsonl_file in glob.glob(os.path.join(proj_dir, "*.jsonl")):
            session_id = os.path.basename(jsonl_file).replace(".jsonl", "")
            file_size = os.path.getsize(jsonl_file)

            first_user_msg = ""
            custom_title = ""
            slug = ""
            cwd = ""
            git_branch = ""
            version = ""
            timestamp_iso = ""
            msg_count = 0
            user_msg_count = 0
            assistant_msg_count = 0
            tool_uses = []

            try:
                with open(jsonl_file, "r", encoding="utf-8") as fh:
                    for line in fh:
                        try:
                            d = json.loads(line.strip())
                            msg_type = d.get("type", "")

                            if msg_type == "custom-title":
                                custom_title = d.get("customTitle", "")

                            if msg_type == "queue-operation" and not timestamp_iso:
                                timestamp_iso = d.get("timestamp", "")

                            if msg_type == "user":
                                user_msg_count += 1
                                msg_count += 1
                                if not slug:
                                    slug = d.get("slug", "")
                                if not cwd:
                                    cwd = d.get("cwd", "")
                                if not git_branch:
                                    git_branch = d.get("gitBranch", "")
                                if not version:
                                    version = d.get("version", "")

                                msg = d.get("message", {})
                                content = msg.get("content", "")
                                extracted = ""
                                if isinstance(content, str):
                                    extracted = content[:300]
                                elif isinstance(content, list):
                                    for c in content:
                                        if isinstance(c, dict) and c.get("type") == "text":
                                            extracted = c["text"][:300]
                                            break

                                if not first_user_msg and is_meaningful_msg(extracted):
                                    first_user_msg = extracted

                            elif msg_type == "assistant":
                                assistant_msg_count += 1
                                msg_count += 1
                                msg = d.get("message", {})
                                content = msg.get("content", [])
                                if isinstance(content, list):
                                    for c in content:
                                        if isinstance(c, dict) and c.get("type") == "tool_use":
                                            tool_name = c.get("name", "")
                                            if tool_name and tool_name not in tool_uses:
                                                tool_uses.append(tool_name)

                        except (json.JSONDecodeError, KeyError):
                            continue
            except Exception:
                continue

            session_files[session_id] = {
                "project_dir": proj_name,
                "file_size": file_size,
                "first_user_msg": first_user_msg,
                "custom_title": custom_title,
                "slug": slug,
                "cwd": cwd,
                "git_branch": git_branch,
                "version": version,
                "timestamp_iso": timestamp_iso,
                "msg_count": msg_count,
                "user_msg_count": user_msg_count,
                "assistant_msg_count": assistant_msg_count,
                "tool_uses": tool_uses[:20],
            }

    return session_files


def merge_data(history_sessions, file_sessions):
    """Merge history and file data into final session list."""
    all_session_ids = set(list(history_sessions.keys()) + list(file_sessions.keys()))
    results = []

    for sid in all_session_ids:
        h = history_sessions.get(sid, {})
        f = file_sessions.get(sid, {})

        timestamps = h.get("timestamps", [])
        ts_start = min(timestamps) if timestamps else 0
        ts_end = max(timestamps) if timestamps else 0

        if not ts_start and f.get("timestamp_iso"):
            try:
                dt = datetime.fromisoformat(f["timestamp_iso"].replace("Z", "+00:00"))
                ts_start = int(dt.timestamp() * 1000)
            except (ValueError, TypeError):
                pass

        project_raw = h.get("project", "") or f.get("cwd", "")
        project_dir = f.get("project_dir", "")

        custom_title = f.get("custom_title", "")
        prompts = h.get("prompts", [])
        first_msg = f.get("first_user_msg", "")
        if not first_msg and prompts:
            first_msg = prompts[0][:300]

        # If still no meaningful message, flag as resume/command-only
        is_resume_only = not first_msg and not custom_title

        display_prompts = []
        for p in prompts[:10]:
            if p and p != first_msg and len(p) > 5:
                display_prompts.append(p[:200])

        project_label = project_raw.replace("\\", "/")
        if project_label.startswith("C:/ProjetsNeoteem/"):
            project_label = project_label[len("C:/ProjetsNeoteem/"):]
        elif project_label.startswith("C:/ProjetsNeoteem"):
            project_label = "ProjetsNeoteem (racine)"
        elif project_label.startswith("C:/Users/nicolas.sage_neoteem/Desktop/"):
            project_label = "Desktop/" + project_label[len("C:/Users/nicolas.sage_neoteem/Desktop/"):]
        elif project_label.startswith("C:/Users/nicolas.sage_neoteem/"):
            project_label = "~/" + project_label[len("C:/Users/nicolas.sage_neoteem/"):]
        elif project_label.startswith("C:/Projets/"):
            project_label = "Projets/" + project_label[len("C:/Projets/"):]

        results.append({
            "id": sid,
            "project": project_raw.replace("\\", "/"),
            "project_label": project_label,
            "project_dir": project_dir,
            "slug": f.get("slug", ""),
            "title": custom_title,
            "first_msg": first_msg if first_msg else "(session /resume)",
            "is_resume": is_resume_only,
            "prompts": display_prompts,
            "ts_start": ts_start,
            "ts_end": ts_end,
            "duration_min": round((ts_end - ts_start) / 60000, 1) if ts_end > ts_start else 0,
            "msg_count": f.get("msg_count", len(prompts)),
            "user_msg_count": f.get("user_msg_count", len(prompts)),
            "assistant_msg_count": f.get("assistant_msg_count", 0),
            "git_branch": f.get("git_branch", ""),
            "version": f.get("version", ""),
            "file_size": f.get("file_size", 0),
            "tool_uses": f.get("tool_uses", []),
        })

    results.sort(key=lambda x: x["ts_start"], reverse=True)
    return results


def build_stats(sessions):
    """Build aggregated stats."""
    projects = defaultdict(lambda: {"count": 0, "total_duration": 0, "total_msgs": 0})
    daily = defaultdict(int)
    weekly = defaultdict(int)
    monthly = defaultdict(int)

    for s in sessions:
        proj = s["project_label"] or "unknown"
        projects[proj]["count"] += 1
        projects[proj]["total_duration"] += s["duration_min"]
        projects[proj]["total_msgs"] += s["msg_count"]

        if s["ts_start"]:
            dt = datetime.fromtimestamp(s["ts_start"] / 1000)
            daily[dt.strftime("%Y-%m-%d")] += 1
            weekly[dt.strftime("%Y-W%W")] += 1
            monthly[dt.strftime("%Y-%m")] += 1

    return {
        "total_sessions": len(sessions),
        "projects": dict(projects),
        "daily": dict(sorted(daily.items())),
        "weekly": dict(sorted(weekly.items())),
        "monthly": dict(sorted(monthly.items())),
    }


def main():
    print("Scanning history.jsonl...")
    history = parse_history()
    print(f"  Found {len(history)} sessions in history")

    print("Scanning session files...")
    files = scan_session_files()
    print(f"  Found {len(files)} session files")

    print("Merging data...")
    sessions = merge_data(history, files)
    print(f"  Total: {len(sessions)} unique sessions")

    stats = build_stats(sessions)

    # Load favorites
    favorites = []
    if os.path.exists(FAVORITES_FILE):
        with open(FAVORITES_FILE, "r", encoding="utf-8") as f:
            favorites = json.load(f)
        print(f"  Favorites: {len(favorites)}")

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "favorites": favorites,
        "sessions": sessions,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=None)

    size_mb = os.path.getsize(OUTPUT_FILE) / (1024 * 1024)
    print(f"Output: {OUTPUT_FILE} ({size_mb:.1f} MB)")
    print("Done!")


if __name__ == "__main__":
    main()
