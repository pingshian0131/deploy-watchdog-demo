# deploy-watchdog-demo

A small demo storefront (Express 5 + Postgres 17) used as the deploy target for **Deploy Watchdog**, an OpenClaw workflow built for the DEV OpenClaw Challenge (Round 2).

Pipeline: push to `main` → a self-hosted runner on a Mac Studio builds amd64 + arm64 images and pushes them to a private Harbor (`harbor-mac.simple-web.cc`, reachable only over Tailscale) → Watchtower on the server pulls `:main` at the top of every hour → OpenClaw verifies the live site and reports to Trello.

`/version.json` returns the commit SHA baked into the image, so the watchdog can tell exactly which commit is live.

Pages: `/` (featured products), `/products?q=` (search), `/pricing`, `/contact` (writes to Postgres).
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
