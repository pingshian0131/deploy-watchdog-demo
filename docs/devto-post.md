---
title: "Deploy Watchdog: an OpenClaw agent that signs off every deploy, in an OpenShell sandbox"
published: false
tags: openclawchallenge, devops, security, ai
---

*This is a submission for the [OpenClaw Challenge: Round 2](https://dev.to/challenges/openclaw-2026-12-16), Workshop Wonders.*

## The problem

My small production setup looks like a lot of homelabs and small teams:

- I push to `main`, a self-hosted GitHub Actions runner builds the image and pushes it to a private Harbor registry.
- On the server, **watchtower** pulls the new image and restarts the container, on a schedule (hourly here, nightly on some of my other sites).

Nobody watches that last step. CI is green, but "green in CI" and "working in production" are different things:
the environment differs, the data differs, and the deploy happens hours later while I sleep.
And when I *do* look, the vulnerability scanner hands me 1,500 findings for one VPS, so I look away again.

I wanted something that behaves like a colleague who owns the release ticket:
follows the merge to production, checks the live site, tells me what changed security-wise, and only pings me when it matters.

## What Deploy Watchdog does

Every merge to `main` gets a card on a Trello board, and an OpenClaw agent moves it along:

`Merged → Deploying → Verifying → Verified ✅` or `Failed ❌`

| Stage | What the agent does |
|---|---|
| Merged | Creates the card (PR title, commit, image tag) and comments while CI builds, smoke-tests and pushes to Harbor |
| Deploying | Waits for watchtower; fails the card if the site still serves the old commit after 100 minutes |
| Verifying | Runs smoke checks against the **live** site and a vulnerability triage of the host and its containers |
| Verified / Failed | Comments the full report on the card and posts a short summary or a 🚨 alert to Discord |

A real card comment looks like this:

```
🔍 Verification of 25169b5: PASSED ✅
✅ version.json reports this commit
✅ health (GET /healthz -> 200)
✅ JSON API rejects malformed input (POST /api/feedback -> 400)
...
Vulnerability triage: P0 0 · P1 2 · P2 174 · P3 1084 · Filtered 232
Since previous run: 0 resolved, 0 new
This app's container: P2 CVE-2026-124747 in busybox 1.38.0-r9
```

### Triage instead of a wall of CVEs

The security half is [vuln-triage](https://github.com/pingshian0131/vuln-triage), which I built for this:
it inventories the host over SSH (packages with Ubuntu backport versions, running services, what actually listens on
which interface, loaded kernel modules, each container's packages and runtimes) and matches it against OSV, CISA KEV,
FIRST EPSS, NVD, CVE records and my OpenCVE subscriptions.

Then it ranks each finding with reasons:

- **P0** exploited in the wild (KEV) and the service is running
- **P1** EPSS > 0.5 or CVSS ≥ 9, running, and reachable from the internet
- **P2** serious, but local/tailnet only or no exploitation signal
- **Filtered** backported fix, service not running, kernel module not loaded, dev-only dependency

On my VPS that turned 1,500 raw matches into **2 P1s** (both kernel bugs with no Ubuntu fix yet) instead of a list nobody reads.

### A real fix, end to end

While building this, OpenCVE flagged **CVE-2026-143945** (Node.js, CVSS 9.8) for my demo site — something Trivy missed
because the official `node` image is built from source. The flow was:

1. **Triage**: P2 — critical score, but the port is only on my tailnet.
2. **Verify**: an ARTEX pentest task, scoped by rules of engagement to that one IP:port, sent 16 requests and concluded *affected but not reachable*.
3. **Fix**: bump to `node:26.15.1-alpine`, merge.
4. **Confirm**: the Watchdog verified the deploy, and the next triage reported `✅ Resolved: CVE-2026-143945`.

## How OpenClaw runs it

- **Condition-triggered automation.** An OpenClaw automation checks every 2 minutes, but through a read-only
  *condition script*. The model only wakes up when the newest commit has work to do (new merge, CI finished, new
  version live). Quiet checks cost no model turn — important because the agent runs on a **local Qwen4 35B** on my Mac Studio.
- **A skill + a step script.** The agent follows a `deploy-watchdog` skill and calls one idempotent script per turn.
  The script owns state and every Trello write, so a confused model can't double-move a card; the agent decides what to
  report and how.
- **Silence by default.** Intermediate stages reply `NO_REPLY`. Discord only hears about verified deploys and failures.

## Locked in an OpenShell sandbox

An agent with SSH access to production and write access to my task board is exactly the thing I don't want roaming free.
So the Watchdog runs on **its own OpenClaw gateway inside an NVIDIA OpenShell sandbox**, separate from my everyday assistant.
The sandbox policy is a short allow-list; everything else is denied:

| Rule | Binary | Allowed |
|---|---|---|
| github_read_only | python3 | `api.github.com` GET only |
| trello | node | `api.trello.com` |
| demo_site | python3 | the demo site, one IP:port |
| collector_ssh | ssh | port 22 on the server, with a key pinned to the inventory script (`command=`, no PTY, no forwarding) |
| vulnerability_feeds | python3 | OSV, EPSS, KEV, NVD, CVE.org, OpenCVE |
| discord_webhook | python3 | `POST /api/webhooks/<one id>/**` only |
| local_model | node | the local model server |

What OpenShell logged while I tested it:

```
ALLOWED /usr/bin/python3.13 -> api.github.com:443 [policy:github_read_only]
DENIED  POST https://api.github.com/user/repos            (read-only rule, blocked at L7)
DENIED  /usr/bin/python3.13 -> example.com:443            (any host not in the policy)
DENIED  /usr/bin/curl -> api.github.com:443                (same host, different binary)
DENIED  /usr/local/bin/node -> telemetry.openclaw.ai:443   (even the platform's own telemetry)
```

Reading the webhook's details or calling any other Discord API returns 403: the most the agent can do with that secret is
post to one channel.

## Architecture

```
GitHub (merge to main)
   │ push
   ▼
Mac Studio ── self-hosted runner → build + smoke test → Harbor
   │                                                   ▲ pull (Tailscale)
   │                                                   │
   │                         RackNerd VPS ── watchtower → demo site (Node.js + Postgres)
   │                                                   ▲
   └── OpenShell sandbox ── OpenClaw gateway ── Deploy Watchdog agent (local Qwen4)
          policy: allow-list only              │ smoke checks, SSH collector, feeds
                                               ├──▶ Trello card + comments
                                               └──▶ Discord webhook
```

## What I learned

- **Keep the model out of the state machine.** The agent is good at deciding what deserves a human's attention and
  writing it up; a script is better at "move card exactly once".
- **Condition triggers make local models practical.** Polling every two minutes with a 35B model would be silly; polling
  with a 1-second script and waking the model a few times per deploy is not.
- **Sandbox the agent, not just its tools.** Running the whole gateway inside OpenShell means even things I didn't think
  about (plugin catalog fetches, telemetry) hit the policy.
- **OpenShell notes:** v0.1.13 currently ships no compute drivers (ai-openshell/openshell#6705), so I used 0.1.12; inside
  the sandbox `HOME` is the read-only `/app`, so set `HOME` and `TMPDIR` explicitly.

## Demo

{% embed https://youtu.be/MIvLGFlSDdU %}

Everything in the video was captured on one day from real runs:

- **Live run (PR #7):** CI builds and pushes the image, the agent opens a card in *Deploying*, waits for the hourly
  rollout, runs 8/8 checks on the live site and moves the card to *Verified* with a Discord message.
- **PR #4:** the pricing query sorts by a column that doesn't exist. The CI smoke test fails, nothing is pushed, and the
  card goes straight to *Failed* with a 🚨 alert.
- **PR #5:** CI is green, but after the rollout `GET /contact` returns 500 because the new code calls `.trim()` on a
  query parameter that isn't always there. CI only tested `POST /contact`; the agent's check on the live site caught it.
- **PR #6:** the fix. The next rollout passes all checks and the card goes to *Verified*.
- **OpenShell:** an unedited terminal recording. On the left, commands run inside the sandbox; on the right, OpenShell's
  live decision log shows which ones were allowed and which were denied.

## Code

- Demo site, CI, OpenClaw skill, sandbox policy: https://github.com/pingshian0131/deploy-watchdog-demo
- vuln-triage: https://github.com/pingshian0131/vuln-triage
