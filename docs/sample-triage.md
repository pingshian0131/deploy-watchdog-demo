# CVE-2026-143945: from finding to fix (vuln-triage excerpts)

Two real [vuln-triage](https://github.com/pingshian0131/vuln-triage) runs against the demo VPS on 2026-12-18, before and
after the fix in `d02cb60`. Only the parts about this CVE are shown. The host name is replaced with `demo-vps`, and the
individual host and kernel findings (including the two P1 kernel bugs that have no Ubuntu fix yet) are left out on purpose.

**Background.** Commit `428ad1a` pinned the site to Node.js 26.15.0 on purpose, so the demo would have a real, current
CVE to work through. Commit `d02cb60` upgraded it to 26.15.1.

## Before the fix (triaged 2026-12-18T04:13:49Z)

| Priority | Count | Meaning |
|---|---|---|
| P0 | 0 | exploited in the wild, running: fix now |
| P1 | 2 | exposed to the internet and high risk: fix within days |
| NeedsReview | 0 | not enough data to rate automatically |
| P2 | 175 | serious, but not exposed or no exploitation signal: next planned update |
| P3 | 1111 | low risk: routine updates |
| Filtered | 232 | does not apply here (not running, dev-only, unused tooling) |

### CVE-2026-143945: node 26.15.0 on deploy-watchdog-demo-site-1

> A use-after-free in the JSON parser of V8, the JavaScript engine bundled with Node.js, lets malformed input corrupt process memory. When JSON.parse() rejects certain deeply nested, malformed documents, the iterative parser in JsonParser::ParseJsonValue() returns early from several syntax error paths

- **Why P2:** verified by ARTEX task 25 (2026-12-18): affected but not reachable; critical severity, but reachable only over the private tailnet: downgraded from P1; no exploitation-probability data yet; re-check when EPSS publishes a score; CVSS 9.8; no EPSS score yet; not in CISA KEV; reachable only over the private tailnet
- **Component:** node 26.15.0 (runtime, runtime:node)
- **Exposure:** tailnet: 100.84.251.94:8095 -> 3000/tcp (tailnet)
- **Action:** Rebuild the image on a base with node 26.15.1 in the next planned update
- **Fixed in:** 26.15.1
- **Sources:** artex:25, cve-record, opencve
- **References:** https://nodejs.org/en/blog/vulnerability/december-2026-json-parse-vulnerability https://cna.openjsf.org/security-advisories.html

## After the fix (triaged 2026-12-18T04:16:22Z)

| Priority | Count | Meaning |
|---|---|---|
| P0 | 0 | exploited in the wild, running: fix now |
| P1 | 2 | exposed to the internet and high risk: fix within days |
| NeedsReview | 0 | not enough data to rate automatically |
| P2 | 174 | serious, but not exposed or no exploitation signal: next planned update |
| P3 | 1111 | low risk: routine updates |
| Filtered | 232 | does not apply here (not running, dev-only, unused tooling) |

**Since the previous run** (2026-12-18T04:13:49Z): 1 findings resolved, 0 new.

- ✅ Resolved: **CVE-2026-143945** (P2) in node 26.15.0 on deploy-watchdog-demo-site-1
