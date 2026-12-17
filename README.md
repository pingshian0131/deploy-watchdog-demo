# deploy-watchdog-demo

A tiny demo storefront used as the deploy target for **Deploy Watchdog**, an OpenClaw workflow built for the DEV OpenClaw Challenge (Round 2).

Pipeline: push to `main` → GitHub Actions builds `ghcr.io/pingshian0131/deploy-watchdog-demo:main` → Watchtower on the server swaps the container at 03:00 Asia/Taipei → OpenClaw verifies the live site and reports to Trello.

`/version.json` returns the commit SHA baked into the image, so the watchdog can tell exactly which commit is live.

## Run locally

```bash
docker build --build-arg GIT_SHA=$(git rev-parse HEAD) -t deploy-watchdog-demo .
docker run --rm -p 8080:80 deploy-watchdog-demo
```
