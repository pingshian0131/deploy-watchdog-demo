// Condition gate for the Deploy Watchdog automation (read-only).
// Fires the agent turn only when the head of main, its CI run, the deployed commit, site health
// or the rollout deadline changed since the last check. Unchanged checks cost no model turn.
const r = await exec({
  command: "python3 /home/node/.openclaw/workspace/skills/deploy-watchdog/scripts/watchdog.py observe",
  timeoutSeconds: 25,
});
if (r.status !== "completed" || r.exitCode !== 0) {
  throw new Error("watchdog observe failed (exit " + r.exitCode + "): " +
    String(r.message || r.aggregated || "").slice(-200));
}
// The gateway's shell can print notices before the output; use the JSON line.
const out = String(r.aggregated || "");
const line = out.split("\n").find((l) => l.trim().startsWith("{"));
if (!line) throw new Error("watchdog observe printed no JSON: " + out.slice(0, 300));
const o = JSON.parse(line);
const observed = {
  head: o.head.sha,
  ci: o.ci.status + ":" + (o.ci.conclusion || ""),
  deployed: o.deployed_sha,
  up: o.site_up,
  stage: o.head_stage,
  overdue: o.overdue,
};
const before = trigger.state || {};
const changed = JSON.stringify(observed) !== JSON.stringify(before);
// Fire while the head's card has work to do; each step moves it on, so this stops by itself.
const pending = o.head_stage === null || o.head_stage === undefined ||
  (o.head_stage === "merged" && o.ci.status === "completed") ||
  (o.head_stage === "deploying" && (o.deployed_sha === o.head.sha || o.overdue)) ||
  o.head_stage === "verifying";
// The site going down (or coming back) is reported once per change.
const fire = pending || (changed && observed.up !== before.up && before.up !== undefined);
return {
  fire,
  ...(fire ? { message: "Observation: " + JSON.stringify(observed) } : {}),
  state: observed,
};
