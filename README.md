# deploy-watchdog-demo

A small demo storefront (Express 5 + Postgres 17) used as the deploy target for **Deploy Watchdog**, an OpenClaw workflow built for the DEV OpenClaw Challenge (Round 2).

Pipeline: push to `main` → a self-hosted runner on a Mac Studio builds amd64 + arm64 images and pushes them to a private Harbor (`harbor-mac.simple-web.cc`, reachable only over Tailscale) → Watchtower on the server pulls `:main` at the top of every hour → OpenClaw verifies the live site and reports to Trello.

![Deploy Watchdog architecture](docs/architecture.svg)

`/version.json` returns the commit SHA baked into the image, so the watchdog can tell exactly which commit is live.

Pages: `/` (featured products), `/products?q=` (search), `/pricing`, `/contact` (writes to Postgres).
API: `POST /api/feedback` with `{"rating": 1-5, "comment": "..."}` (JSON, stored in Postgres, returns only an id).

> **Vulnerability demo history.** The image ran `node:26.15.0-alpine`, affected by
> [CVE-2026-143945](https://nodejs.org/en/blog/vulnerability/december-2026-json-parse-vulnerability)
> (V8 `JSON.parse` use-after-free). Deploy Watchdog's triage found it (P2: critical, but tailnet-only),
> an ARTEX verification task rated it "affected but not reachable" with no crash, and commit `d02cb60`
> upgraded the runtime to `node:26.15.1-alpine`, which contains the fix. The before and after triage
> excerpts are in [docs/sample-triage.md](docs/sample-triage.md).

`/healthz` returns `ok` only when the database answers.

## Run locally

```bash
docker network create shop
docker run -d --name shop-db --network shop -e POSTGRES_PASSWORD=dev -e POSTGRES_DB=shop postgres:17-alpine
docker build --build-arg GIT_SHA=$(git rev-parse HEAD) -t deploy-watchdog-demo .
docker run --rm --network shop -p 3000:3000 \
  -e DATABASE_URL=postgres://postgres:dev@shop-db:5432/shop deploy-watchdog-demo
```

Schema and seed data (`db/`) are applied on every start and are idempotent.

## OpenClaw automation

`openclaw/skills/deploy-watchdog/` is the skill the OpenClaw agent uses to follow each merge on the
**Deploy Watchdog Demo** Trello board (`Merged → Deploying → Verifying → Verified ✅ / Failed ❌`):

- `scripts/trigger.js`: read-only condition gate, checked every 2 minutes. It wakes the agent only when
  the newest commit on `main` has work to do, so quiet checks cost no model turn.
- `scripts/watchdog.py step`: creates and moves the card, comments CI and rollout status, runs smoke checks
  against the live site and [vuln-triage](https://github.com/pingshian0131/vuln-triage) on the host, and
  fails the card on a CI failure, a rollout timeout, a failed check, or a new P0/P1 vulnerability.
- The agent posts the result to Discord: verified deploys briefly, failures as alerts.

The host inventory runs over an SSH key that is pinned to the collector script (`command=` in
`authorized_keys`, no PTY, no forwarding), so the agent cannot run anything else on the server.

## Demo runs (2026-12-18)

Four merges, each followed end to end by the agent in the OpenShell sandbox:

| PR | What changed | What the agent reported |
|---|---|---|
| [#3](https://github.com/pingshian0131/deploy-watchdog-demo/pull/3) | Discord alerts, sturdier trigger | 16:02 rollout, 8/8 checks → Verified ✅ |
| [#4](https://github.com/pingshian0131/deploy-watchdog-demo/pull/4) | Pricing sorted by a column that does not exist | CI smoke test failed, nothing pushed → Failed ❌ |
| [#5](https://github.com/pingshian0131/deploy-watchdog-demo/pull/5) | Pricing fixed, `/contact` pre-fills `?topic=` | CI green, but after the 17:00 rollout `GET /contact` returned 500 → Failed ❌ |
| [#6](https://github.com/pingshian0131/deploy-watchdog-demo/pull/6) | `/contact` works without a topic | 18:02 rollout, 8/8 checks → Verified ✅ |

CI only exercises `POST /contact`, so the #5 bug passed CI; the watchdog caught it by checking the live site after the rollout.
