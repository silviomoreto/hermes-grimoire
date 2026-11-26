#!/usr/bin/env python3
"""Delete the heavy media (video/audio) of content that was already PUBLISHED, so it does not pile up on disk.

The agent keeps a publishing queue (a JSON list of items). Each item points to a file under a media root, has a
status and the time it was published. A first-level folder under the media root is cleaned only when EVERY queue
item pointing into it is published and the newest publication is older than the grace period (time to fix or
repost). Folders not in the queue, drafts, items waiting for approval and discarded items are never touched.
Only media extensions are removed; scripts, captions, configs and images stay (they are templates for the next ones).

Config: a KEY=value file (default: <this script>.env next to it, or --config PATH); environment variables with the
same names override nothing in the file but fill what it leaves out.
  PMS_QUEUE            JSON queue file (a list, or an object holding the list under PMS_LIST_KEY)   [required]
  PMS_MEDIA_ROOT       folder whose first-level subfolders hold one piece of content each           [required]
  PMS_LIST_KEY         key of the list when the queue is an object                                   (default: items)
  PMS_PATH_KEY         item key with the media file path                                             (default: path)
  PMS_STATUS_KEY       item key with the status                                                      (default: status)
  PMS_PUBLISHED        comma-separated status values that mean "published"                           (default: published)
  PMS_PUBLISHED_AT_KEY item key with the publication time (ISO 8601 or epoch seconds)                (default: published_at)
  PMS_GRACE_DAYS       days to keep media after publishing                                           (default: 2)
  PMS_EXTS             comma-separated extensions to delete     (default: video and audio formats)
  PMS_LOG              optional JSONL log of what was deleted

Prints one line only when something was deleted (fits a no-AI cron). Usage: posted_media_sweep.py [--dry] [--config P]
"""
import datetime
import json
import os
import re
import sys

DEFAULT_EXTS = ".mp4,.mov,.webm,.mkv,.m4v,.avi,.wav,.mp3,.m4a,.aac,.ogg,.opus,.flac"


def load_config():
    a = sys.argv[1:]
    path = a[a.index("--config") + 1] if "--config" in a else os.path.splitext(os.path.abspath(__file__))[0] + ".env"
    cfg = {}
    if os.path.exists(path):
        for line in open(path):
            m = re.match(r"\s*([A-Z_]+)\s*=\s*(.*?)\s*$", line)
            if m and not line.lstrip().startswith("#"):
                cfg[m.group(1)] = m.group(2).strip("'\"")
    for k in ("PMS_QUEUE", "PMS_MEDIA_ROOT", "PMS_LIST_KEY", "PMS_PATH_KEY", "PMS_STATUS_KEY", "PMS_PUBLISHED",
              "PMS_PUBLISHED_AT_KEY", "PMS_GRACE_DAYS", "PMS_EXTS", "PMS_LOG"):
        if k not in cfg and os.environ.get(k):
            cfg[k] = os.environ.get(k)
    return cfg


def when(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) or re.fullmatch(r"\d{9,}(\.\d+)?", str(v)):
        return datetime.datetime.fromtimestamp(float(v), datetime.timezone.utc)
    s = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", str(v).replace("Z", "+00:00"))
    try:
        d = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def main():
    dry = "--dry" in sys.argv
    c = load_config()
    if not c.get("PMS_QUEUE") or not c.get("PMS_MEDIA_ROOT"):
        sys.exit("set PMS_QUEUE and PMS_MEDIA_ROOT (config file or environment)")
    root = os.path.realpath(c["PMS_MEDIA_ROOT"])
    q = json.load(open(c["PMS_QUEUE"]))
    items = q.get(c.get("PMS_LIST_KEY", "items"), []) if isinstance(q, dict) else q
    pk, sk = c.get("PMS_PATH_KEY", "path"), c.get("PMS_STATUS_KEY", "status")
    tk = c.get("PMS_PUBLISHED_AT_KEY", "published_at")
    ok = {s.strip() for s in c.get("PMS_PUBLISHED", "published").split(",") if s.strip()}
    grace = datetime.timedelta(days=float(c.get("PMS_GRACE_DAYS", "2")))
    exts = tuple(e.strip().lower() for e in c.get("PMS_EXTS", DEFAULT_EXTS).split(",") if e.strip())

    by_folder = {}
    for it in items:
        if not isinstance(it, dict) or not it.get(pk):
            continue
        rel = os.path.relpath(os.path.realpath(str(it[pk])), root)
        if rel.startswith("..") or os.sep not in rel:
            continue  # outside the media root, or a loose file at its top level: never touched
        by_folder.setdefault(rel.split(os.sep)[0], []).append(it)

    now = datetime.datetime.now(datetime.timezone.utc)
    freed, done = 0, []
    for folder, its in sorted(by_folder.items()):
        if any(str(i.get(sk)) not in ok for i in its):
            continue
        raw = [when(i.get(tk)) for i in its]
        stamps = [s for s in raw if s is not None]
        if len(stamps) != len(raw) or now - max(stamps) < grace:
            continue
        n = size = 0
        for dp, _, files in os.walk(os.path.join(root, folder)):
            for f in files:
                if f.lower().endswith(exts):
                    p = os.path.join(dp, f)
                    size += os.path.getsize(p)
                    n += 1
                    if not dry:
                        os.remove(p)
        if n:
            freed += size
            done.append(f"{folder} ({n} files, {size / 1048576:.0f} MB)")
    if not done:
        return
    if c.get("PMS_LOG") and not dry:
        with open(c["PMS_LOG"], "a") as f:
            f.write(json.dumps({"at": now.isoformat(timespec="minutes"), "mb": round(freed / 1048576), "folders": done}) + "\n")
    print(("[dry] " if dry else "") + f"Published media: {freed / 1048576:.0f} MB deleted in " + "; ".join(done))


if __name__ == "__main__":
    main()
