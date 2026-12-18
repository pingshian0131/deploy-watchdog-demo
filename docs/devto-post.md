---
title: "Deploy Watchdog: an OpenClaw agent that signs off every deploy, in an OpenShell sandbox"
published: true
tags: openclawchallenge, devops, security, ai
---

*This is a submission for the [OpenClaw Challenge: Round 2](https://dev.to/challenges/openclaw-2026-12-16).*

## What it does

My small production setup looks like a lot of homelabs and small teams:

- I push to `main`, a self-hosted GitHub Actions runner builds the image and pushes it to a private Harbor registry.
- On the server, **watchtower** pulls the new image and restarts the container, on a schedule (hourly here, nightly on some of my other sites).

Nobody watches that last step. CI is green, but "green in CI" and "working in production" are different things:
the environment differs, the data differs, and the deploy happens hours later while I sleep.
And when I *do* look, the vulnerability scanner hands me 1,500 findings for one VPS, so I look away again.

I wanted something that behaves like a colleague who owns the release ticket:
follows the merge to production, checks the live site, tells me what changed security-wise, and only pings me when it matters.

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

To have a real, current CVE to work through, I pinned the demo site to Node.js 26.15.0 on purpose (commit `428ad1a`).
It is affected by **CVE-2026-143945** (CVSS 9.8). OpenCVE flagged it for the site — something Trivy missed because the
official `node` image is built from source. The flow was:

1. **Triage**: P2 — critical score, but the port is only on my tailnet.
2. **Verify**: an ARTEX pentest task, scoped by rules of engagement to that one IP:port, sent 16 requests and concluded *affected but not reachable*.
3. **Fix**: bump to `node:26.15.1-alpine`, merge.
4. **Confirm**: the Watchdog verified the deploy, and the next triage reported `✅ Resolved: CVE-2026-143945`.

The before and after triage excerpts are in
[docs/sample-triage.md](https://github.com/pingshian0131/deploy-watchdog-demo/blob/main/docs/sample-triage.md).

## How it works

- **Condition-triggered automation.** An OpenClaw automation checks every 2 minutes, but through a read-only
  *condition script*. The model only wakes up when the newest commit has work to do (new merge, CI finished, new
  version live). Quiet checks cost no model turn — important because the agent runs on a **local Qwen4 35B** on my Mac Studio.
- **A skill + a step script.** The agent follows a `deploy-watchdog` skill and calls one idempotent script per turn.
  The script owns state and every Trello write, so a confused model can't double-move a card; the agent decides what to
  report and how.
- **Silence by default.** Intermediate stages reply `NO_REPLY`. Discord only hears about verified deploys and failures.

### Architecture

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

### What I learned

- **Keep the model out of the state machine.** The agent is good at deciding what deserves a human's attention and
  writing it up; a script is better at "move card exactly once".
- **Condition triggers make local models practical.** Polling every two minutes with a 35B model would be silly; polling
  with a 1-second script and waking the model a few times per deploy is not.
- **Sandbox the agent, not just its tools.** Running the whole gateway inside OpenShell means even things I didn't think
  about (plugin catalog fetches, telemetry) hit the policy.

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

## Track

**Workshop Wonders.** This is operations work that normally needs a person: following each release to production,
checking the live site, reading the vulnerability scanner and keeping the ticket up to date. The agent does it for every
merge, and in the demo it caught a bug that passed CI (PR #5) within minutes of the rollout.

## North Pole Security: NVIDIA OpenShell Award

I'm entering this award. The video's last part is an unedited terminal recording of OpenShell allowing the agent's real
work and denying everything outside its policy.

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

### OpenShell feedback

**What worked well:** the policy reads like a firewall rule list but understands HTTP, so "GitHub, GET only" and
"this one Discord webhook, POST only" are one rule each. Binding each rule to a binary (python3, node, ssh) meant a
`curl` to an allowed host was still denied. The live decision log (`openshell logs --source sandbox`) made it easy to
see exactly why something was blocked while writing the policy.

**Friction:** v0.1.13 currently ships no compute drivers (ai-openshell/openshell#6705), so I stayed on 0.1.12. Inside the
sandbox `HOME` is the read-only `/app`, so every command needs `HOME` and `TMPDIR` set explicitly. If the OpenClaw
gateway process inside the sandbox stops, nothing restarts it, so I added a small keep-alive script run by a LaunchAgent.
I'd like a supported way to run a long-lived service in a sandbox.

I also submitted the OpenShell feedback survey.

## Setup

Everything is in [pingshian0131/deploy-watchdog-demo](https://github.com/pingshian0131/deploy-watchdog-demo):

- `src/`, `Dockerfile`, `.github/workflows/`: the demo site and its CI
- `openclaw/skills/deploy-watchdog/`: the skill, the condition script (`trigger.js`) and the step script (`watchdog.py`)
- `openclaw/openshell/`: the sandbox policy, setup notes and the gateway keep-alive script

The README covers running the site locally and creating the OpenClaw automation. The vulnerability triage lives in
[pingshian0131/vuln-triage](https://github.com/pingshian0131/vuln-triage).

**Disclosure:** the agent runs on a local Qwen4 35B model; no paid model provider is required. It uses existing open-source
tools (OpenClaw, NVIDIA OpenShell, watchtower, Harbor) and public vulnerability feeds (OSV, CISA KEV, FIRST EPSS, NVD,
OpenCVE). The demo site, skill, scripts and vuln-triage were written for this challenge, with help from Claude Code. ARTEX,
the pentest tool used once to verify CVE-2026-143945, existed before the challenge.
