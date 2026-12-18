# Deploy Watchdog in an OpenShell sandbox

The Deploy Watchdog runs on its own OpenClaw gateway inside an NVIDIA OpenShell sandbox, separate from
any everyday OpenClaw instance. `policy.yaml` is the sandbox policy: anything it does not list is denied.

| Rule | Binary | Allows |
|---|---|---|
| `github_read_only` | python3 | `api.github.com:443`, GET/HEAD only |
| `trello` | node | `api.trello.com:443` |
| `demo_site` | python3 | the demo site `100.84.251.94:8095` |
| `collector_ssh` | ssh | `100.84.251.94:22` (the key there can only run the inventory collector) |
| `vulnerability_feeds` | python3 | OSV, EPSS, CISA KEV, NVD, CVE.org, OpenCVE |
| `local_model` | node | the local model server (added with `openshell policy update`) |

Setup outline (OpenShell 0.1.12; 0.1.13 ships no compute drivers, see ai-openshell/openshell#6705):

```bash
openshell sandbox create --name deploy-watchdog --from openclaw-local:2026.12.10 \
  --policy ./policy.yaml --no-auto-providers --detach --no-tty -- sleep infinity
openshell policy update deploy-watchdog --rule-name local_model --binary /usr/local/bin/node \
  --add-endpoint host.docker.internal:8000:read-write:rest:enforce --wait
# inside the sandbox, run everything with HOME=/home/node TMPDIR=/tmp (/app and /var/tmp are read-only)
openclaw onboard --non-interactive --accept-risk --mode local --flow manual --auth-choice custom-api-key \
  --custom-base-url http://host.docker.internal:8000/v1 --custom-no-auth --skip-channels --skip-daemon
openclaw gateway run
openclaw cron add --name "Deploy Watchdog" --every 2m --trigger-script ./trigger.js --session isolated ...
```

Watch decisions live: `openshell logs deploy-watchdog --source sandbox` shows every `ALLOWED` / `DENIED`
connection with the binary, destination and matching rule.
