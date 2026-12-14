---
name: nightly-dream
description: Use when setting up a nightly self-review cron for Hermes.
---

# Nightly dream: the agent consolidates the day while you sleep

## When to Use
- You want the agent to learn from the day's corrections without anyone saying "save this as a skill".
- Conversations restart from zero (`/new`, compression) and you want a written thread to pick up from.
- Set it up once per Hermes profile. Each profile dreams about its own conversations.

## What it does
A cron runs every night (e.g. 3:30 am), silently, on a strong model (e.g. Opus). It:

1. **Rereads the day.**
   - `scripts/day_transcript.py` dumps the last ~26h of user and agent messages, without tool output, so reading is cheap.
   - It also checks the cron outputs (`<HERMES_HOME>/cron/output/*/`) for errors and failed deliveries.
2. **Updates skills.** Every user correction, agent mistake, rework or new procedure that worked becomes a short imperative rule, with its "why", in the skill for that task (`skill_manage patch`). It reads the skill first, never duplicates, and makes at most 5 patches per night.
3. **Updates the task list:** done items, promises (with dates) and dropped items. It only changes what the history shows.
4. **Writes a diary** at `<data dir>/diary/YYYY-MM-DD.md`: at most 40 lines, mode 600, with these sections:
   - Decisions
   - Deliveries
   - Open items
   - Promises with dates
   - Mistakes and lessons
   - Memory suggestions
5. **Hands over to a fresh conversation.** Optional but recommended: right after the dream, the next user message starts a new gateway session (see "Dream, then a fresh session"). The diary is the thread that session picks up.
6. **Stays silent.** It answers `[SILENT]`, except when the user must know something today: a broken promise, a routine failing for 2+ days, an expired token. Then it sends up to 3 lines.

## Setup
1. Copy `scripts/day_transcript.py` to `<HERMES_HOME>/scripts/` and test it: `python3 day_transcript.py 26 --out /tmp/day.txt`.
2. Adapt `references/prompt.md`: paths, the user's main skills and the confidentiality rules.
3. Create the cron, pinned to a strong model:

   ```bash
   hermes cron create "30 3 * * *" "$(cat prompt.md)" --name "Dream · consolidate the day" --deliver <origin|telegram:<chat_id>> --model <strong model> --provider <provider>
   ```

4. Optional: `hermes config set curator.consolidate true`. The weekly cleanup then merges duplicate skills.
5. Several profiles on one machine: stagger the times (e.g. 3:00 and 3:30) so they don't compete for the same quota.
6. Recommended: pair the dream with a daily fresh session (next section).

## Dream, then a fresh session (cuts tokens)
Every gateway message resends the whole conversation. A chat that runs for a week costs several times more per message than a fresh one (seen in practice: ~70k tokens per call on a new chat, ~300k after 7 days). Resetting it daily cuts that cost by roughly half. The dream makes the reset safe: it writes open items and promises down first, so the new session loses nothing that matters.

**Order: dream first, reset after.** Dreaming first lets the dream save what lives only in the live chat to the task list and the diary, and the fresh session starts with the diary already written. If you reset first, the morning chat starts without yesterday's diary.

1. Install the reset plugin in each profile (core Hermes no longer resets on timers):

   ```bash
   hermes plugins install hermes-session-reset-policy
   hermes plugins enable hermes-session-reset-policy
   ```

2. Add to the profile's `config.yaml`. `at_hour` is the **server's** local hour: on a UTC server, 7 = 4 am in UTC-3. Pick an hour after the dream finishes.

   ```yaml
   session_reset:
     mode: daily
     at_hour: 7                 # server time; after the dream
     daily_min_idle_minutes: 120  # never cut a conversation that is still going
     carry_over:
       enabled: true            # the new session gets a short excerpt of the old one
       turns: 6
       max_chars: 2500
       max_age_hours: 24
   ```

   The plugin starts the new session on the first message past the boundary. It uses no timers and no background writes, and it takes effect after the gateway restarts.
3. Add a paragraph to the dream prompt (template in `references/prompt.md`): every open item, promise or piece of context that exists only in the live chat must be in the task list or today's diary before the dream ends.
4. Add to the agent's main skill: in a fresh conversation, read the latest diary and the open tasks (or `session_search`) before answering about pending work, instead of asking the user.
5. If the dream runs only a few nights a week, reset daily anyway and give the dream a transcript window that covers the nights in between (e.g. 72h for Mon/Wed/Fri).

## Rules that matter
- **Don't let the dream write memory** if memory writes need approval (`memory.write_approval`) or memory is nearly full. Otherwise the user wakes up to a pile of approvals. Suggestions go in the diary.
- **Confidentiality:**
  - Anything the user asked not to keep goes nowhere.
  - People and HR topics go in only as a neutral theme, without names.
  - No secrets or tokens.
  - Confidential numbers go only in the private diary.
- **Limits:**
  - The dream does not create, edit or remove crons.
  - It does not send messages, post or touch the calendar.
  - It reports broken routines; it doesn't fix them.
- **Never invent anything that is not in the history.**
- **When a conversation restarts from zero,** the agent reads the latest diary before answering about open items. Put this rule in the agent's main skill.
- **Run the dream on a cheaper model** (e.g. Sonnet) once the prompt is stable: it is reading and summarizing, not reasoning hard.
- **Don't put `session_reset` under `gateway:`.** The plugin reads the top-level block.

## Files
- `scripts/day_transcript.py`: transcript of the last N hours from `<HERMES_HOME>/state.db`, opened read-only.
- `references/prompt.md`: the cron prompt template.
