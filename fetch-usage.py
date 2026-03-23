"""Build usage-data.json with live quotas from Anthropic API + local stats."""
import json, os, sys, time, subprocess, re
from datetime import datetime, timezone
from collections import defaultdict

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "usage-data.json")
STATS = os.path.expanduser("~/.claude/stats-cache.json")
META_DIR = os.path.expanduser("~/.claude/usage-data/session-meta")
PROJECTS_DIR = os.path.join(os.path.expanduser("~/.claude"), "projects")
today = datetime.now().strftime("%Y-%m-%d")


def get_oauth_token():
    """Extract OAuth token via claude --debug-file."""
    import tempfile, shutil
    claude_cmd = shutil.which("claude") or shutil.which("claude.cmd") or "claude"
    dbg = os.path.join(tempfile.gettempdir(), "claude-token-probe.log")
    try:
        subprocess.run(
            [claude_cmd, "--print", "--debug-file", dbg, "-p", "ok"],
            capture_output=True, text=True, timeout=25, shell=True
        )
        if os.path.exists(dbg):
            with open(dbg, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    m = re.search(r"sk-ant-oat01-[A-Za-z0-9_-]+", line)
                    if m:
                        return m.group(0)
    except Exception:
        pass
    finally:
        try:
            os.remove(dbg)
        except Exception:
            pass
    return None


def fetch_quotas(token):
    """Make a minimal API call and read ratelimit headers."""
    try:
        r = subprocess.run(
            ["curl", "-s", "-D", "-", "-o", os.devnull if os.name != "nt" else "NUL",
             "https://api.anthropic.com/v1/messages",
             "-H", f"Authorization: Bearer {token}",
             "-H", "anthropic-version: 2023-06-01",
             "-H", "anthropic-beta: oauth-2025-04-20",
             "-H", "content-type: application/json",
             "-d", '{"model":"claude-haiku-4-5-20251001","max_tokens":1,"messages":[{"role":"user","content":"hi"}]}'],
            capture_output=True, text=True, timeout=15
        )
        headers = r.stdout
        quotas = []
        now = time.time()

        # Parse 5h (session) quota
        m_5h_util = re.search(r'unified-5h-utilization:\s*([\d.]+)', headers)
        m_5h_reset = re.search(r'unified-5h-reset:\s*(\d+)', headers)
        if m_5h_util:
            pct = round(float(m_5h_util.group(1)) * 100)
            reset_ts = int(m_5h_reset.group(1)) if m_5h_reset else 0
            reset_str = datetime.fromtimestamp(reset_ts).strftime("%Hh%M") if reset_ts else ""
            quotas.append({"label": "Session (5h)", "percent": pct, "resets": reset_str})

        # Parse 7d (week) quota
        m_7d_util = re.search(r'unified-7d-utilization:\s*([\d.]+)', headers)
        m_7d_reset = re.search(r'unified-7d-reset:\s*(\d+)', headers)
        if m_7d_util:
            pct = round(float(m_7d_util.group(1)) * 100)
            reset_ts = int(m_7d_reset.group(1)) if m_7d_reset else 0
            reset_str = datetime.fromtimestamp(reset_ts).strftime("%a %d/%m %Hh") if reset_ts else ""
            quotas.append({"label": "Semaine (7j)", "percent": pct, "resets": reset_str})

        return quotas
    except Exception as e:
        return [{"label": "Erreur", "percent": 0, "resets": str(e)}]


def scan_jsonl_sessions():
    daily = defaultdict(lambda: {"msgs": 0, "sessions": 0, "tools": 0})
    cutoff = time.time() - 60 * 86400
    seen = set()
    if not os.path.isdir(PROJECTS_DIR):
        return {}
    for proj in os.listdir(PROJECTS_DIR):
        proj_dir = os.path.join(PROJECTS_DIR, proj)
        if not os.path.isdir(proj_dir):
            continue
        for fname in os.listdir(proj_dir):
            if not fname.endswith(".jsonl"):
                continue
            fpath = os.path.join(proj_dir, fname)
            try:
                mtime = os.path.getmtime(fpath)
                if mtime < cutoff:
                    continue
                sid = fname[:-6]
                if sid in seen:
                    continue
                seen.add(sid)
                date_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d")
                mc = tc = 0
                with open(fpath, "r", encoding="utf-8", errors="ignore") as sf:
                    for line in sf:
                        try:
                            d = json.loads(line)
                            if d.get("type") in ("user", "assistant"):
                                mc += 1
                                c = d.get("message", {}).get("content", [])
                                if isinstance(c, list):
                                    tc += sum(1 for x in c if isinstance(x, dict) and x.get("type") == "tool_use")
                        except Exception:
                            continue
                daily[date_str]["msgs"] += mc
                daily[date_str]["sessions"] += 1
                daily[date_str]["tools"] += tc
            except Exception:
                continue
    return daily


def load_session_meta():
    daily = defaultdict(lambda: {"input_tokens": 0, "output_tokens": 0, "duration": 0})
    total_in = total_out = 0
    if not os.path.isdir(META_DIR):
        return daily, 0, 0
    cutoff = time.time() - 90 * 86400
    for fname in os.listdir(META_DIR):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(META_DIR, fname)
        try:
            if os.path.getmtime(fpath) < cutoff:
                continue
            with open(fpath, "r", encoding="utf-8") as f:
                m = json.load(f)
            st = m.get("start_time", "")
            if not st:
                continue
            ds = st[:10]
            daily[ds]["input_tokens"] += m.get("input_tokens", 0)
            daily[ds]["output_tokens"] += m.get("output_tokens", 0)
            daily[ds]["duration"] += m.get("duration_minutes", 0)
            total_in += m.get("input_tokens", 0)
            total_out += m.get("output_tokens", 0)
        except Exception:
            continue
    return daily, total_in, total_out


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "full"

    # Phase 1: Fast local stats
    jsonl_daily = scan_jsonl_sessions()
    meta_daily, total_in, total_out = load_session_meta()
    cached = {}
    if os.path.exists(STATS):
        with open(STATS, "r", encoding="utf-8") as f:
            cached = json.load(f)

    all_dates = set()
    for d in cached.get("dailyActivity", []):
        all_dates.add(d["date"])
    all_dates.update(jsonl_daily.keys())
    all_dates.update(meta_daily.keys())

    daily_arr = []
    for ds in sorted(all_dates):
        jd = jsonl_daily.get(ds, {})
        md = meta_daily.get(ds, {})
        cd = next((d for d in cached.get("dailyActivity", []) if d["date"] == ds), {})
        daily_arr.append({
            "date": ds,
            "messageCount": jd.get("msgs") or cd.get("messageCount", 0),
            "sessionCount": jd.get("sessions") or cd.get("sessionCount", 0),
            "toolCallCount": jd.get("tools") or cd.get("toolCallCount", 0),
            "inputTokens": md.get("input_tokens", 0),
            "outputTokens": md.get("output_tokens", 0),
            "durationMinutes": md.get("duration", 0),
        })

    result = {
        "quotas": [],
        "totalSessions": cached.get("totalSessions", 0),
        "totalMessages": cached.get("totalMessages", 0),
        "firstSessionDate": cached.get("firstSessionDate"),
        "modelUsage": cached.get("modelUsage", {}),
        "dailyActivity": daily_arr,
        "hourCounts": cached.get("hourCounts", []),
        "totalInputTokens": total_in,
        "totalOutputTokens": total_out,
    }

    # Write fast data immediately
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)

    if mode == "fast":
        print(json.dumps({"phase": "fast", "days": len(daily_arr)}))
        return

    # Phase 2: Get live quotas from API
    token = get_oauth_token()
    if token:
        quotas = fetch_quotas(token)
        result["quotas"] = quotas
        result["quotasFetchedAt"] = datetime.now().isoformat()
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
        print(json.dumps({"phase": "full", "quotas": quotas, "days": len(daily_arr)}))
    else:
        print(json.dumps({"phase": "full", "error": "no token", "days": len(daily_arr)}))


if __name__ == "__main__":
    main()
