---
name: hermes-profile-cleanup
description: "Use when an agent profile needs a cleanup or tidy-up."
---

# Hermes profile cleanup

A "clean up this agent" routine for one Hermes profile (the default one or any under `profiles/`): memory, cron jobs, scripts, orphan processes, disk and already-published media. Tested on a production Hermes running three bots on one volume.

Companion spell: [`hermes-railway-savings`](../hermes-railway-savings) covers RAM, caches and token cost in depth. This one is the checklist for "this agent has piled up junk".

## When to Use
- The user asks to clean up, tidy or reset clutter in one agent ("clean up the X bot").
- A profile's memory is near its character limit and new memories get rejected.
- `hermes cron list` is long with jobs that already ran, campaigns that ended or dates that passed.
- The agent produces media (reels, videos, podcasts) and the disk keeps growing.

## Safety rules (read first)
- **Back up before touching anything:** copy `memories/` and `cron/jobs.json` to `<profile>/backups/cleanup-<date>/`.
- **Move, don't delete,** for scripts and documents. Delete only caches, completed jobs and media the owner already published.
- **Media the user made is the user's.** Unpublished, waiting-for-approval and discarded content stays unless the owner says otherwise. Published media can go automatically once the owner agrees to a standing rule (step 6).
- **Conversation history (`state.db`) stays.** Pruning sessions is irreversible and the agent loses its search history; only with an explicit request.
- **Tell the other agent what changed** when you clean a sibling profile (memory facts, removed jobs, moved scripts), or it will look for things that are gone.

## Steps
1. **Audit (read-only):** `python3 scripts/profile_audit.py --profile <name>` (omit `--profile` for the default profile). It lists memory size vs limit and near-duplicate entries, completed/paused/expired jobs, unreferenced scripts, orphan processes and the biggest folders.
2. **Memory** (`<profile>/memories/MEMORY.md`, entries separated by `\n§\n`; limits in `config.yaml` under `memory.memory_char_limit` / `user_char_limit`):
   - Merge near-duplicates into one entry (the same rule saved three times is common when the agent keeps relearning it).
   - Update facts that expired (an account that was cancelled, a campaign that ended) instead of deleting them: the agent needs to know not to retry.
   - Keep every entry a declarative fact. Aim for 60–75% of the limit so new memories fit.
3. **Cron jobs:** `hermes [-p <name>] cron remove <id>` for: `state: completed` one-shots; paused jobs whose subject is over; enabled jobs with a dated schedule that already fired (their next run shows up about a year away). Their outputs stay in `cron/output/<id>/`. Leave paused jobs whose subject is still open: someone paused them on purpose.
4. **Scripts:** move one-shot scripts that no job, skill or other script mentions into `scripts/archive/` with a short README saying when and why. Dated names (`post_2111.py`, `batch7_create.py`) are the usual suspects.
5. **Processes and caches:** kill orphan processes from the audit by pid (`kill -TERM <pid>`, then check with `ps -p <pid>`), e.g. a test-runner worker alive for days. For npm, pip, uv and closed-Chrome caches, follow `hermes-railway-savings` (its `disk_sweep.sh` automates them weekly).
6. **Published media, automatically:** if the agent keeps a publishing queue (JSON with path, status and publication time), point `scripts/posted_media_sweep.py` at it and schedule it:
   - Config in `scripts/posted_media_sweep.env` next to the script (or `--config <file>`): `PMS_QUEUE`, `PMS_MEDIA_ROOT`, and the queue's key names and "published" status value (see the script header).
   - Run `--dry` first and check the folders it lists.
   - Then a no-AI daily job: `hermes cron create "40 4 * * *" --script posted_media_sweep.py --no-agent --name "Delete published media" --deliver local`.
   - It cleans a content folder only when every queue item in it is published and older than `PMS_GRACE_DAYS` (default 2, time to fix and repost); only media extensions go, captions and build scripts stay as templates.
7. **Report** in a few lines: before/after numbers (memory %, job count, disk), what was left on purpose and why (media awaiting approval, history, model caches the agent still uses as a fallback), and what now runs on its own.

## Pitfalls
- `find ... \( -name A -o -name B -prune -o -name C \) | xargs rm -rf` deletes B too: inside an `-o` chain, `-name B -prune` evaluates true and B lands in the list. List names with plain `-name ... -o -name ...` and run once with `-print` before adding `rm`.
- `pkill -f <text>` from the agent's own terminal can kill the shell running the command when the text is in that command line. Use `pgrep`/`ps` and kill by pid.
- A memory file edited by hand is picked up by new sessions; a session already open keeps the old snapshot until it ends.
- Skill references count as usage: a script mentioned only in a skill as a template is still "used". Check before archiving.
- A local model kept as a fallback (e.g. an offline speech-to-text model behind a cloud API) is not junk even if the main path never touches it: read the skill that uses it before deleting.

## Scripts
- `scripts/profile_audit.py`: read-only audit (`--profile`, `--home`). Standard library only.
- `scripts/posted_media_sweep.py`: deletes media of published content from a JSON queue, with grace period; silent when there is nothing to do. Standard library only.
