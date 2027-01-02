import assert from "node:assert/strict";
import { isRefusal } from "../lib/monitors-client";
import { createDemoMonitorsApi } from "../lib/monitors-demo";

/** The demo workspace's Monitors answers keep the shapes and refusals of `monitor_settings.py`. */
async function main() {
  const api = createDemoMonitorsApi();
  const listed = await api.list("publication");
  assert.ok("monitors" in listed);
  const kinds = new Set(listed.monitors.map((monitor) => monitor.sourceType));
  for (const kind of ["hn-rss", "feed", "web-search", "x-bookmarks", "x-news"]) assert.ok(kinds.has(kind), `${kind} is seeded`);
  assert.ok(listed.monitors.some((monitor) => monitor.shared && monitor.paused), "a shared monitor is paused for the site");
  const news = listed.monitors.find((monitor) => monitor.sourceType === "x-news");
  assert.deepEqual(Object.keys(news?.newsModes ?? {}), ["sections", "searches", "trends"]);

  const refused = await api.change("update", { id: "lab-blog-feed", settings: { intervalSeconds: 10 } }, "publication");
  assert.ok(isRefusal(refused) && refused.problems.includes("intervalSeconds is at least 60."));

  const created = await api.change("create", { id: "new-feed", sourceType: "feed", settings: { intervalSeconds: 600, sourceUrl: "https://example.test/f.xml" } }, "publication");
  assert.ok("monitor" in created && created.monitor.enabled === false, "a new monitor is created disabled");
  const missing = await api.change("create", { id: "other-feed", sourceType: "feed", settings: {} }, "publication");
  assert.ok(isRefusal(missing) && missing.problems.length === 2);

  const disabledRun = await api.change("run", { id: "new-feed" }, "publication");
  assert.ok(isRefusal(disabledRun), "a disabled monitor does not run");
  const paused = await api.change("disable", { id: "hacker-news" }, "publication");
  assert.ok("monitor" in paused && paused.monitor.paused === true && paused.monitor.enabled === true, "a shared monitor is paused for the site, not disabled");
  console.log("monitors demo ok");
}
void main();
