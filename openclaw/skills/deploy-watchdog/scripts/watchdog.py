#!/usr/bin/env python3
"""Deploy Watchdog: follow each commit on main from merge to verified deploy, on a Trello card.

    watchdog.py observe   read-only snapshot (used by the OpenClaw condition trigger)
    watchdog.py step      advance every open card one stage; prints a JSON report
    watchdog.py status    show tracked cards

Stages (Trello lists):  Merged -> Deploying -> Verifying -> Verified ✅ | Failed ❌

  Merged     card created for the new head of main; CI (build + smoke test + push to Harbor) running
  Deploying  CI pushed the image; waiting for watchtower on the host to roll it out
  Verifying  the site reports the new commit; running smoke checks and vulnerability triage
  Verified   checks passed and the deploy introduced no new P0/P1 vulnerability
  Failed     CI failed, the deploy did not appear in time, a check failed, or a new P0/P1 appeared

Everything that changes the world (Trello cards, comments) happens in `step`, which is idempotent:
it keeps its own state file and only acts on transitions. Standard library only.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("OPENCLAW_HOME_DIR", "/home/node/.openclaw"))
BASE = HOME / "deploy-watchdog"
STATE = BASE / "state.json"
RUNS = BASE / "runs"

REPO = os.environ.get("WATCHDOG_REPO", "pingshian0131/deploy-watchdog-demo")
WORKFLOW = "build-image.yml"
SITE = os.environ.get("WATCHDOG_SITE", "http://100.84.251.94:8095")
IMAGE = "harbor-mac.simple-web.cc/deploy-watchdog/demo-site"
DEPLOY_TIMEOUT_MIN = int(os.environ.get("WATCHDOG_DEPLOY_TIMEOUT_MIN", "100"))  # watchtower polls hourly

TRELLO = HOME / "workspace/skills/trello/scripts/trello.mjs"
LISTS = {
    "merged": "6b236faa695db89b7529be3a",
    "deploying": "6b236faa02155b2ce93bfe92",
    "verifying": "6b236fab7ae4fbed814220bc",
    "verified": "6b236fac8d9394f3faaeb382",
    "failed": "6b236fad8f89cf8eecce9908",
}
FINAL = {"verified", "failed"}

VT_DIR = HOME / "tools/vuln-triage"
VT_ENV = {"VULN_TRIAGE_ENV": str(BASE / "env"), "VULN_TRIAGE_CACHE": str(BASE / "cache")}
VT_SSH = ["--ssh", "racknerd-collector", "--ssh-config", str(BASE / "ssh/config")]
CONTAINER_ASSET = "deploy-watchdog-demo-site-1"

# Smoke checks: (name, method, path, body, expected status, text that must appear). Read-only:
# the POST sends malformed JSON, which the app rejects before touching the database.
CHECKS = [
    ("health", "GET", "/healthz", None, 200, "ok"),
    ("home page", "GET", "/", None, 200, "</html>"),
    ("product search", "GET", "/products?q=boot", None, 200, "Snow boots"),
    ("pricing", "GET", "/pricing", None, 200, "Expedition"),
    ("contact form", "GET", "/contact", None, 200, "<form"),
    ("JSON API rejects malformed input", "POST", "/api/feedback", b'{"rating":', 400, "invalid JSON body"),
    ("unknown page is 404", "GET", "/no-such-page", None, 404, ""),
]


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def minutes_since(ts: str) -> float:
    t = dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 60


def http(url: str, method: str = "GET", body: bytes | None = None, timeout: int = 20,
         headers: dict | None = None, resp_headers: dict | None = None) -> tuple[int, str, float]:
    req = urllib.request.Request(url, data=body, method=method, headers={
        "User-Agent": "deploy-watchdog", "Accept": "application/json, text/html;q=0.9", **(headers or {})})
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if resp_headers is not None:
                resp_headers.update(r.headers.items())
            return r.status, r.read().decode(errors="replace"), time.monotonic() - t0
    except urllib.error.HTTPError as e:
        if resp_headers is not None:
            resp_headers.update(e.headers.items())
        return e.code, e.read().decode(errors="replace"), time.monotonic() - t0


GH_CACHE = BASE / "github-etags.json"


def gh(path: str):
    """GitHub API GET with ETag revalidation. Unauthenticated calls get 60 per hour per IP. A 304 answer only
    skips the limit for authenticated calls (GITHUB_TOKEN), so observe() also keeps the number of calls low."""
    try:
        cache = json.loads(GH_CACHE.read_text())
    except (OSError, ValueError):
        cache = {}
    hit = cache.get(path)
    got: dict = {}
    code, text, _ = http(f"https://api.github.com/repos/{REPO}{path}",
                         headers={"If-None-Match": hit["etag"]} if hit else None, resp_headers=got)
    if code == 304 and hit:
        return json.loads(hit["body"])
    if code != 200:
        raise RuntimeError(f"GitHub {path}: HTTP {code} {text[:150]}")
    etag = next((v for k, v in got.items() if k.lower() == "etag"), None)
    if etag:
        cache[path] = {"etag": etag, "body": text}
        cache = dict(list(cache.items())[-50:])
        BASE.mkdir(parents=True, exist_ok=True)
        tmp = GH_CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache))
        tmp.replace(GH_CACHE)
    return json.loads(text)


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {"cards": {}}


def save_state(s: dict) -> None:
    BASE.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1, ensure_ascii=False))
    tmp.replace(STATE)


# ---------------------------------------------------------------- observe

def observe(state: dict | None = None) -> dict:
    """Read-only snapshot. Stable between calls unless something actually changed."""
    state = state if state is not None else load_state()
    c = gh("/commits/main")
    head = {"sha": c["sha"], "title": c["commit"]["message"].splitlines()[0][:120]}
    card = state["cards"].get(head["sha"], {})
    # CI status only matters until the card leaves "merged"; skipping it afterwards halves the GitHub calls.
    if card.get("stage") in (None, "merged"):
        runs = gh(f"/actions/workflows/{WORKFLOW}/runs?head_sha={head['sha']}&per_page=1").get("workflow_runs", [])
        ci = {"status": runs[0]["status"], "conclusion": runs[0]["conclusion"]} if runs else {"status": "none"}
    else:
        ci = {"status": "not-checked"}
    code, text, _ = http(f"{SITE}/version.json", timeout=15)
    try:
        deployed = json.loads(text).get("sha") if code == 200 else None
    except ValueError:
        deployed = None
    overdue = (card.get("stage") == "deploying"
               and minutes_since(card["since"]["deploying"]) > DEPLOY_TIMEOUT_MIN)
    return {"head": head, "ci": ci, "deployed_sha": deployed, "site_up": code == 200,
            "head_stage": card.get("stage"), "overdue": overdue}


# ---------------------------------------------------------------- trello

def trello(*args: str) -> str:
    p = subprocess.run(["node", str(TRELLO), *args], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"trello {args[0]} failed: {p.stderr.strip()[:200]}")
    return p.stdout.strip()


def create_card(name: str, desc: str) -> str:
    out = trello("create-card", "--list", LISTS["merged"], "--name", name, "--desc", desc)
    m = re.match(r"Created: (\w+)", out)
    if not m:
        raise RuntimeError(f"unexpected create-card output: {out[:100]}")
    return m.group(1)


def move(card: dict, stage: str, events: list) -> None:
    trello("move-card", "--card", card["card"], "--list", LISTS[stage])
    card["stage"] = stage
    card.setdefault("since", {})[stage] = now()
    events.append({"sha": card["sha"][:7], "stage": stage})


def comment(card: dict, text: str) -> None:
    trello("comment", "--card", card["card"], "--text", text[:15000])


# ---------------------------------------------------------------- verify

def smoke(sha: str) -> list[dict]:
    results = []
    code, text, secs = http(f"{SITE}/version.json")
    try:
        got = json.loads(text).get("sha")
    except ValueError:
        got = None
    results.append({"name": "version.json reports this commit", "ok": got == sha,
                    "detail": f"sha {str(got)[:7]}", "ms": round(secs * 1000)})
    for name, method, path, body, want, must in CHECKS:
        code, text, secs = http(SITE + path, method=method, body=body)
        ok = code == want and (must in text)
        results.append({"name": name, "ok": ok, "detail": f"{method} {path} -> {code}", "ms": round(secs * 1000)})
    return results


def triage(sha: str) -> dict:
    out = RUNS / f"{sha[:7]}-{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M}"
    prev = RUNS / "latest" / "triage.json"
    cmd = [sys.executable, "-m", "vuln_triage", "run", *VT_SSH, "-o", str(out)]
    if prev.exists():
        cmd += ["--previous", str(prev)]
    p = subprocess.run(cmd, cwd=VT_DIR, env={**os.environ, **VT_ENV}, capture_output=True, text=True, timeout=1200)
    if p.returncode != 0:
        return {"ok": False, "error": (p.stderr or p.stdout).strip()[-400:]}
    doc = json.loads((out / "triage.json").read_text())
    latest = RUNS / "latest"
    latest.mkdir(parents=True, exist_ok=True)
    for f in ("triage.json", "triage.md", "review.json"):
        if (out / f).exists():
            (latest / f).write_bytes((out / f).read_bytes())
    findings = doc["findings"]
    top = [f for f in findings if f["priority"] in ("P0", "P1", "NeedsReview")]
    changes = doc["meta"].get("changes") or {}
    new_bad = [c for c in changes.get("new", []) if c["priority"] in ("P0", "P1")]
    return {"ok": True, "dir": str(out), "counts": doc["counts"], "changes": changes, "new_bad": new_bad,
            "top": [{"vuln_id": f["vuln_id"], "priority": f["priority"], "asset": f["asset"]["name"],
                     "component": f"{f['component']['name']} {f['component']['version']}",
                     "action": f["action"]} for f in top[:8]],
            "app": [{"vuln_id": f["vuln_id"], "priority": f["priority"],
                     "component": f"{f['component']['name']} {f['component']['version']}"}
                    for f in findings if f["asset"]["name"] == CONTAINER_ASSET
                    and f["priority"] in ("P0", "P1", "P2", "NeedsReview")],
            "review": sum(1 for f in findings if f.get("review"))}


def verify_comment(sha: str, checks: list[dict], tri: dict, passed: bool) -> str:
    L = [f"🔍 Verification of {sha[:7]}: {'PASSED ✅' if passed else 'FAILED ❌'}", "", "Smoke checks"]
    L += [f"{'✅' if c['ok'] else '❌'} {c['name']} ({c['detail']}, {c['ms']} ms)" for c in checks]
    L += ["", "Vulnerability triage (vuln-triage)"]
    if not tri.get("ok"):
        L.append(f"⚠️ triage did not complete: {tri.get('error', '')[:300]}")
        return "\n".join(L)
    c = tri["counts"]
    L.append(" · ".join(f"{p} {c.get(p, 0)}" for p in ("P0", "P1", "NeedsReview", "P2", "P3", "Filtered")))
    ch = tri["changes"]
    if ch:
        L.append(f"Since previous run: {ch.get('resolved_total', 0)} resolved, {ch.get('new_total', 0)} new")
        L += [f"✅ resolved {r['vuln_id']} ({r['priority']}) in {r['component']} on {r['asset']}" for r in ch.get("resolved", [])]
        L += [f"🆕 new {r['vuln_id']} ({r['priority']}) in {r['component']} on {r['asset']}" for r in ch.get("new", [])]
    L.append("")
    if tri["app"]:
        L.append("This app's container:")
        L += [f"- {a['priority']} {a['vuln_id']} in {a['component']}" for a in tri["app"][:10]]
    else:
        L.append("This app's container: no P0-P2 findings.")
    if tri["top"]:
        L += ["", "Open P0 / P1 / NeedsReview on the host (not caused by this deploy unless listed as new):"]
        L += [f"- {t['priority']} {t['vuln_id']} {t['component']} on {t['asset']}: {t['action']}" for t in tri["top"]]
    if tri["review"]:
        L += ["", f"{tri['review']} finding(s) queued for review. ARTEX verification needs the owner's go-ahead."]
    L += ["", f"Full report: {tri['dir']}/triage.md"]
    return "\n".join(L)


# ---------------------------------------------------------------- discord

WEBHOOK_FILE = BASE / "discord-webhook"


def notify(report: dict) -> str:
    """Post verified deploys and alerts to the Discord channel webhook. Returns what happened."""
    finals = [e for e in report["events"] if e["stage"] in FINAL]
    if not finals and not report["alerts"]:
        return "nothing to send"
    if not WEBHOOK_FILE.exists():
        return "no webhook configured"
    card = f"Trello: Deploy Watchdog Demo board, card ({report['head']})"
    if report["alerts"] or any(e["stage"] == "failed" for e in finals):
        lines = [f"🚨 **Deploy Watchdog**: {report['head']} {report['title']}", f"Stage: {report['stage']}"]
        lines += [f"- {a}" for a in report["alerts"]]
        lines.append(f"Details in the card comment. {card}")
    else:
        summ = next((e.get("summary") for e in finals if e.get("summary")), {}) or {}
        tri = summ.get("triage") or {}
        ch = summ.get("changes") or {}
        lines = [f"✅ **{report['head']} {report['title']}** is live and verified",
                 f"Smoke checks {summ.get('checks_passed', '?')}/{summ.get('checks', '?')} passed",
                 "Triage: " + " · ".join(f"{p} {tri.get(p, 0)}" for p in ("P0", "P1", "P2", "P3"))]
        if ch.get("resolved"):
            lines.append("Resolved: " + ", ".join(ch["resolved"]))
        if ch.get("new"):
            lines.append("New: " + ", ".join(ch["new"]))
    body = json.dumps({"username": "Deploy Watchdog", "content": "\n".join(lines)[:1900],
                       "allowed_mentions": {"parse": []}}).encode()
    url = WEBHOOK_FILE.read_text().strip()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "deploy-watchdog"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return f"sent ({r.status})"
    except urllib.error.HTTPError as e:
        return f"failed (HTTP {e.code})"
    except OSError as e:
        return f"failed ({e})"


# ---------------------------------------------------------------- step

def step() -> dict:
    state = load_state()
    obs = observe(state)
    head = obs["head"]
    events: list = []
    alerts: list = []

    card = state["cards"].get(head["sha"])
    if card is None:
        pulls = []
        try:
            pulls = gh(f"/commits/{head['sha']}/pulls")
        except RuntimeError:
            pass
        pr = pulls[0] if pulls else None
        name = (f"#{pr['number']} {pr['title']}" if pr else head["title"]) + f" ({head['sha'][:7]})"
        desc = "\n".join(filter(None, [
            f"Commit: https://github.com/{REPO}/commit/{head['sha']}",
            f"PR: {pr['html_url']}" if pr else None,
            f"Image: {IMAGE}:{head['sha']}",
            f"Site: {SITE}",
        ]))
        card = {"sha": head["sha"], "card": create_card(name[:200], desc), "name": name,
                "stage": "merged", "since": {"merged": now()}}
        state["cards"][head["sha"]] = card
        events.append({"sha": head["sha"][:7], "stage": "merged", "card": name})
        comment(card, f"📥 Merged to main. CI is building, testing and pushing the image ({obs['ci']['status']}).")
        # Older commits still in flight will ship with this one.
        for other in state["cards"].values():
            if other is not card and other["stage"] not in FINAL and not other.get("superseded_by"):
                other["superseded_by"] = head["sha"]
                comment(other, f"⏭️ Superseded by {head['sha'][:7]}; it will be deployed and verified with that commit.")

    ci = obs["ci"]
    if card["stage"] == "merged" and ci.get("status") == "completed":
        if ci.get("conclusion") == "success":
            move(card, "deploying", events)
            comment(card, f"📦 CI passed: image {IMAGE}:{head['sha'][:7]} pushed to Harbor (also tagged :main). "
                          f"Waiting for watchtower on the host to roll it out (it checks hourly).")
        else:
            move(card, "failed", events)
            comment(card, f"❌ CI {ci.get('conclusion')}: https://github.com/{REPO}/actions/workflows/{WORKFLOW}")
            alerts.append(f"CI {ci.get('conclusion')} for {head['sha'][:7]}")

    if card["stage"] in ("deploying", "verifying"):
        if obs["deployed_sha"] == head["sha"]:
            if card["stage"] == "deploying":
                move(card, "verifying", events)
                comment(card, "🚀 The site now reports this commit. Running smoke checks and vulnerability triage.")
                save_state(state)  # triage takes minutes; if this run dies, the next step verifies again
            else:
                events.append({"sha": head["sha"][:7], "stage": "verifying", "retry": True})
            checks = smoke(head["sha"])
            tri = triage(head["sha"])
            passed = all(c["ok"] for c in checks) and tri.get("ok") and not tri.get("new_bad")
            comment(card, verify_comment(head["sha"], checks, tri, bool(passed)))
            move(card, "verified" if passed else "failed", events)
            card["verification"] = {"checks": checks, "triage": {k: tri.get(k) for k in ("ok", "counts", "dir", "new_bad")}}
            if not passed:
                bad = [c["name"] for c in checks if not c["ok"]]
                alerts.append(f"Verification failed for {head['sha'][:7]}: "
                              + "; ".join(filter(None, [", ".join(bad),
                                                        "triage error" if not tri.get("ok") else "",
                                                        f"{len(tri.get('new_bad') or [])} new P0/P1" if tri.get("new_bad") else ""])))
            for other in state["cards"].values():
                if other.get("superseded_by") == head["sha"] and other["stage"] not in FINAL:
                    comment(other, f"Shipped with {head['sha'][:7]}: {'verified ✅' if passed else 'failed ❌'}.")
                    move(other, "verified" if passed else "failed", events)
            events[-1]["summary"] = {"checks_passed": sum(c["ok"] for c in checks), "checks": len(checks),
                                     "triage": tri.get("counts"), "changes": {
                                         "resolved": [r["vuln_id"] for r in (tri.get("changes") or {}).get("resolved", [])],
                                         "new": [r["vuln_id"] for r in (tri.get("changes") or {}).get("new", [])]}}
        elif card["stage"] == "deploying" and obs["overdue"]:
            move(card, "failed", events)
            comment(card, f"⏰ Not deployed after {DEPLOY_TIMEOUT_MIN} minutes: the site still reports "
                          f"{str(obs['deployed_sha'])[:7]}. Check watchtower on the host.")
            alerts.append(f"{head['sha'][:7]} not deployed after {DEPLOY_TIMEOUT_MIN} min")

    if not obs["site_up"]:
        alerts.append(f"Site {SITE} is not answering /version.json")

    save_state(state)
    report = {"head": head["sha"][:7], "title": head["title"], "stage": card["stage"], "ci": ci,
              "deployed": str(obs["deployed_sha"])[:7], "events": events, "alerts": alerts}
    report["discord"] = notify(report)
    return report


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "step"
    if cmd == "observe":
        print(json.dumps(observe()))
    elif cmd == "step":
        print(json.dumps(step(), ensure_ascii=False, indent=1))
    elif cmd == "test-discord":
        print(notify({"head": "test", "title": "webhook check from the sandbox", "stage": "-",
                      "events": [{"stage": "verified", "summary": {"checks_passed": 0, "checks": 0}}],
                      "alerts": []}))
    elif cmd == "status":
        for c in load_state()["cards"].values():
            print(f"{c['sha'][:7]}  {c['stage']:<10} {c['name']}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
