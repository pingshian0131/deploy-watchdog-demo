---
name: deploy-watchdog
description: Follow each merge to main of deploy-watchdog-demo through CI, watchtower rollout and verification on the "Deploy Watchdog Demo" Trello board, then report the result. Use when the Deploy Watchdog automation fires, or when asked about the demo site's deploy status, its Trello card, or whether the latest deploy was verified.
---

# Deploy Watchdog

Tracks every new commit on `main` of `pingshian0131/deploy-watchdog-demo` from merge to verified deploy
on the Trello board **Deploy Watchdog Demo**:

`Merged` → `Deploying` → `Verifying` → `Verified ✅` or `Failed ❌`

| Stage | Means | Moves on when |
|---|---|---|
| Merged | card created; GitHub Actions builds, smoke-tests and pushes the image to Harbor | CI finishes (failure → Failed) |
| Deploying | image is in Harbor; watchtower on the RackNerd host polls hourly | the site's `/version.json` reports the commit (100 min without → Failed) |
| Verifying | smoke checks against the live site + vuln-triage of the host over SSH | checks done |
| Verified ✅ | every check passed and the deploy introduced no new P0/P1 vulnerability | — |
| Failed ❌ | CI failed, rollout timed out, a check failed, or a new P0/P1 appeared | — |

All Trello writes happen inside the script, which keeps its own state and is safe to run repeatedly.
Do not move or comment on these cards by hand, and do not call the Trello API yourself.

## Run one step

Always call exec with these options: triage of the host takes about 4 minutes.

```json
{"command": "python3 ~/.openclaw/workspace/skills/deploy-watchdog/scripts/watchdog.py step",
 "awaitResults": true, "timeoutSeconds": 1500}
```

It prints JSON: `head`, `title`, `stage`, `ci`, `deployed`, `events` (stage changes made in this step;
the final one may carry `summary`), and `alerts`.

Other commands: `watchdog.py status` (tracked cards), `watchdog.py observe` (read-only snapshot).

## What to reply (automation runs)

The script posts verified deploys and alerts to the Discord channel webhook itself (`discord` in the
JSON says whether it was sent). Your reply is the run summary. Keep it short, in 繁體中文, no tables.
If `discord` starts with `failed`, say so first.

- `alerts` not empty → start with `🚨 Deploy Watchdog`, list each alert, the card stage, and what to check.
  Mention that details are in the Trello card comment.
- an event reached `verified` → `✅ <head> <title> 已上線並驗收通過`, then one line with
  `checks_passed/checks`, one line with the triage counts, and the resolved / new CVE ids from
  `summary.changes` if any.
- an event reached `failed` → treat as an alert (above).
- only `merged`, `deploying` or `verifying` events, or no events, and no alerts → reply exactly `NO_REPLY`.
- the script itself errors (non-zero exit, a traceback) → `🚨 Deploy Watchdog 執行失敗` plus the last
  error line. Do not retry more than once.

## Rules

- Never run anything against hosts other than the demo site and the restricted collector SSH key.
  The key in `~/.openclaw/deploy-watchdog/ssh/` can only run the inventory collector on RackNerd.
- vuln-triage may queue findings for review. Starting an ARTEX verification task needs the owner's
  explicit go-ahead in chat: never start one from an automation run.
- Do not restart containers, redeploy, or reboot the host. Report and stop.
