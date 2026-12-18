# deploy-watchdog-demo

A tiny demo storefront used as the deploy target for **Deploy Watchdog**, an OpenClaw workflow built for the DEV OpenClaw Challenge (Round 2).

Pipeline: push to `main` → a self-hosted runner on a Mac Studio builds amd64 + arm64 images and pushes them to a private Harbor (`harbor-mac.simple-web.cc`, reachable only over Tailscale) → Watchtower on the server pulls `:main` at the top of every hour → OpenClaw verifies the live site and reports to Trello.

`/version.json` returns the commit SHA baked into the image, so the watchdog can tell exactly which commit is live.

## Run locally

```bash
docker build --build-arg GIT_SHA=$(git rev-parse HEAD) -t deploy-watchdog-demo .
docker run --rm -p 8080:80 deploy-watchdog-demo
```
