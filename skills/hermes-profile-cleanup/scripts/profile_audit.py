#!/usr/bin/env python3
"""Read-only audit of one Hermes profile: what a cleanup should look at.

Reports, without changing anything:
  1. memory   - MEMORY.md / USER.md size vs the limits in config.yaml, and near-duplicate entries
  2. cron     - jobs already completed, paused jobs, enabled jobs whose next run is ~a year away (a dated
                one-shot schedule that already fired), one-shots in the past
  3. scripts  - files in <profile>/scripts that no cron job, skill or other script mentions
  4. process  - orphan processes (parent = 1) started from the profile folder that run for more than a day
  5. disk     - biggest top-level folders of the profile

Usage:
  profile_audit.py [--profile NAME] [--home PATH]
    --home     Hermes home (default: $HERMES_HOME or ~/.hermes)
    --profile  profile name under <home>/profiles/ (default: the home itself, i.e. the default profile)
"""
import datetime
import difflib
import json
import os
import re
import sys
import time


def arg(name, default=None):
    a = sys.argv[1:]
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


HOME = arg("--home", os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes"))
PROFILE = arg("--profile")
ROOT = os.path.join(HOME, "profiles", PROFILE) if PROFILE else HOME
SEP = "\n§\n"


def read(p):
    try:
        return open(p, errors="ignore").read()
    except OSError:
        return ""


def limits():
    cfg = read(os.path.join(ROOT, "config.yaml"))
    mem = re.search(r"^\s*memory_char_limit:\s*(\d+)", cfg, re.M)
    usr = re.search(r"^\s*user_char_limit:\s*(\d+)", cfg, re.M)
    return int(mem.group(1)) if mem else None, int(usr.group(1)) if usr else None


def memory():
    print("== 1. memory")
    lim = dict(zip(("MEMORY.md", "USER.md"), limits()))
    for f in ("MEMORY.md", "USER.md"):
        s = read(os.path.join(ROOT, "memories", f))
        if not s:
            print(f"  {f}: missing or empty")
            continue
        entries = [e.strip() for e in s.split(SEP) if e.strip()]
        cap = lim.get(f)
        pct = f" ({100 * len(s) // cap}% of {cap})" if cap else ""
        print(f"  {f}: {len(s)} chars{pct}, {len(entries)} entries")
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                r = difflib.SequenceMatcher(None, entries[i].lower(), entries[j].lower()).ratio()
                if r >= 0.55:
                    print(f"    near-duplicate ({r:.0%}): #{i + 1} and #{j + 1}: {entries[i][:70]!r}")


def jobs():
    p = os.path.join(ROOT, "cron", "jobs.json")
    try:
        j = json.load(open(p))
    except (OSError, ValueError):
        return []
    return j.get("jobs", []) if isinstance(j, dict) else j


def ts(v):
    if not v:
        return None
    try:
        return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def cron():
    print("== 2. cron")
    now = time.time()
    js = jobs()
    if not js:
        print("  no jobs.json")
        return
    rows = []
    for x in js:
        name = (x.get("name") or "")[:70]
        nxt = ts(x.get("next_run_at"))
        if x.get("state") == "completed":
            rows.append(("completed", x["id"], name))
        elif not x.get("enabled"):
            rows.append(("paused", x["id"], name))
        elif nxt and nxt - now > 300 * 86400:
            rows.append(("expired date (next run ~1 year away)", x["id"], name))
        elif nxt and nxt < now - 3600:
            rows.append(("overdue (next run in the past)", x["id"], name))
    active = sum(1 for x in js if x.get("enabled"))
    ai = sum(1 for x in js if x.get("enabled") and not x.get("no_agent"))
    print(f"  {len(js)} jobs, {active} enabled ({ai} with AI)")
    for kind, jid, name in rows:
        print(f"  {kind}: {jid} {name}")


def scripts():
    print("== 3. scripts")
    d = os.path.join(ROOT, "scripts")
    if not os.path.isdir(d):
        print("  no scripts folder")
        return
    files = sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)))
    corpus = json.dumps(jobs())
    for base in (os.path.join(ROOT, "skills"), d):
        for dp, _, fn in os.walk(base):
            for f in fn:
                if f.endswith((".md", ".py", ".sh", ".mjs", ".js", ".json", ".yaml")):
                    corpus += read(os.path.join(dp, f))
    unused = []
    for f in files:
        own = read(os.path.join(d, f)).count(f)
        if corpus.count(f) - own > 0:
            continue
        stem = os.path.splitext(f)[0]
        if f.endswith(".py") and re.search(rf"\b(import|from)\s+{re.escape(stem)}\b", corpus):
            continue  # imported as a module by another script
        unused.append(f)
    print(f"  {len(files)} files, {len(unused)} not referenced by any job, skill or script")
    for f in unused:
        dated = " (dated name: likely one-shot)" if re.search(r"(\d{4}|\d{2}[-_]\d{2})", f) else ""
        print(f"    {f}{dated}")


def processes():
    print("== 4. orphan processes (parent 1, > 24 h, started from the profile folder)")
    try:
        hz = os.sysconf("SC_CLK_TCK")
        up = float(read("/proc/uptime").split()[0])
    except (OSError, ValueError, IndexError):
        print("  /proc not available")
        return
    found = 0
    for pid in filter(str.isdigit, os.listdir("/proc")):
        stat = read(f"/proc/{pid}/stat")
        cmd = read(f"/proc/{pid}/cmdline").replace("\0", " ").strip()
        if not stat or ROOT not in cmd or "gateway" in cmd or cmd.startswith("s6-"):
            continue
        f = stat.rsplit(")", 1)[1].split()
        ppid, age = int(f[1]), up - int(f[19]) / hz
        if ppid == 1 and age > 86400:
            rss = int(f[21]) * os.sysconf("SC_PAGE_SIZE") // 1048576
            print(f"  pid {pid}, {age / 3600:.0f} h, {rss} MB: {cmd[:120]}")
            found += 1
    if not found:
        print("  none")


def disk():
    print("== 5. disk (top-level folders)")
    sizes = []
    for e in os.scandir(ROOT):
        total = 0
        if e.is_dir(follow_symlinks=False):
            for dp, _, fn in os.walk(e.path):
                for f in fn:
                    try:
                        total += os.lstat(os.path.join(dp, f)).st_size
                    except OSError:
                        pass
        elif e.is_file(follow_symlinks=False):
            total = e.stat(follow_symlinks=False).st_size
        sizes.append((total, e.name))
    for total, name in sorted(sizes, reverse=True)[:8]:
        print(f"  {total / 1048576:8.0f} MB  {name}")


def main():
    if not os.path.isdir(ROOT):
        sys.exit(f"profile folder not found: {ROOT}")
    print(f"Hermes profile audit: {ROOT}")
    for step in (memory, cron, scripts, processes, disk):
        step()


if __name__ == "__main__":
    main()
