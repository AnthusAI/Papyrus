import { DEMO_MONITOR_TYPES } from "./monitors-demo-types";
import type { MonitorOp, MonitorRow, MonitorScope, MonitorsApi, MonitorsRefusal } from "./monitors-client";

/**
 * Seeded monitors for `?demo=1` and the local preview: clearly fake sources, nothing that reads or spends. The answers have the shapes of `monitor_settings.py` (a refusal is
 * `{error, message, problems}`; a change is `{monitor, changed, hint}`), and the same checks the server makes on the settings a person is likely to get wrong. Times are relative to now.
 */
const HOUR = 3_600_000;
const iso = (ms: number) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
const ID_PATTERN = /^[a-z0-9][a-z0-9-]{0,62}$/;
const HINTS: Record<MonitorOp, string> = {
  create: "The monitor is created disabled. Check it with `papyrus monitors show <id>`, then `papyrus monitors enable <id>`. Schedules stay off until Always-on is ready: run it by hand with `papyrus monitors run <id>`.",
  update: "Check the result with `papyrus monitors show <id>`. A monitor runs on the settings it has when it next runs.",
  enable: "Enabling lets the monitor run when the shared schedule wakes it (the schedules are off until Always-on is ready) or when you run it by hand.",
  run: "The run started in the background. Read `papyrus monitors status <id>` in a minute for its result; an X monitor's calls are counted against the site's X budget first.",
  disable: "A disabled monitor is skipped, even by a manual run, until it is enabled again.",
};
const BINDING = { publication: "preview-site", corpusId: "preview-corpus", siteId: "preview-site" };
const XREAD = { connectionFunction: "x-connection", cycleCap: 25, cycleDay: 1, postPrice: 0.005, userPrice: 0.01, newsStoryPrice: 0.01 };

const refusal = (error: string, message: string, problems: string[] = []): MonitorsRefusal => ({ error, message, problems });

function seed(now: number): MonitorRow[] {
  const routed = (extra: Record<string, unknown> = {}) => [{ publicationId: "preview-site", mode: "route", ...extra }];
  const state = (lastStatus: string | null, finishedHoursAgo: number | null, dueInHours: number | null) => ({
    lastStatus, lastFinishedAt: finishedHoursAgo === null ? null : iso(now - finishedHoursAgo * HOUR), nextDueAt: dueInHours === null ? null : Math.round((now + dueInHours * HOUR) / 1000),
  });
  return [
    { id: "hacker-news", sourceType: "hn-rss", enabled: true, shared: true, yours: false, paused: false, siteMode: "route", settings: { enabled: true, intervalSeconds: 900 }, routing: routed(), status: state("complete", 0.2, 0.05) },
    { id: "ttab-decisions", sourceType: "ttab-decisions", enabled: true, shared: true, yours: false, paused: true, siteMode: "route", settings: { enabled: true, intervalSeconds: 21600, lookbackDays: 30, finalDecisionsOnly: true, pageSize: 100 }, routing: routed({ paused: true }), status: state("complete", 5, 1) },
    { id: "lab-blog-feed", sourceType: "feed", enabled: true, shared: false, yours: true, paused: false, siteMode: "route", settings: { enabled: true, intervalSeconds: 3600, sourceUrl: "https://lab.example.test/blog/feed.xml", sourceName: "Example Lab blog" }, routing: routed(), status: state("complete", 0.7, 0.3) },
    { id: "hf-papers", sourceType: "huggingface-papers", enabled: true, shared: false, yours: true, paused: false, siteMode: "route", settings: { enabled: true, intervalSeconds: 86400, lookbackDays: 3, pageSize: 50 }, routing: routed(), status: state("failed: the source answered 503", 9, 2) },
    { id: "security-web-search", sourceType: "web-search", enabled: false, shared: false, yours: true, paused: false, siteMode: "route", settings: { enabled: false, intervalSeconds: 86400, topic: "news", candidateGroup: "security", searchProviders: ["provider-one"], excludeDomains: ["spam.example.test"] }, routing: routed(), status: state(null, null, null) },
    { id: "x-saved-posts", sourceType: "x-bookmarks", enabled: true, shared: false, yours: true, paused: false, siteMode: "route", settings: { enabled: true, intervalSeconds: 43200, accountId: "1000001", siteId: "preview-site", binding: { ...BINDING, accountId: "1000001" }, xRead: XREAD }, routing: routed(), status: state("complete", 3, 9) },
    {
      id: "x-news", sourceType: "x-news", enabled: true, shared: false, yours: true, paused: false, siteMode: "route", routing: routed(), status: state("complete", 26, 22),
      settings: { enabled: true, intervalSeconds: 86400, binding: { ...BINDING, accountId: "1000001" }, xRead: XREAD, newsModes: { sections: { enabled: true, everyDays: 1, windowHours: 24 }, searches: { enabled: true, everyDays: 3, windowHours: 72 }, trends: { enabled: false, everyDays: 7, windowHours: 168 } } },
      newsModes: {
        sections: { enabled: true, everyDays: 1, windowHours: 24, lastRunAt: iso(now - 26 * HOUR), nextRun: iso(now - 2 * HOUR).slice(0, 10) + " (due now)" },
        searches: { enabled: true, everyDays: 3, windowHours: 72, lastRunAt: iso(now - 50 * HOUR), nextRun: iso(now + 22 * HOUR).slice(0, 10) },
        trends: { enabled: false, everyDays: 7, windowHours: 168, lastRunAt: null, nextRun: "when the next tick runs" },
      },
    },
  ];
}

/** What the server checks first: the id's shape and every setting its type needs, and the two number rules a person trips on. */
function problemsIn(type: string, settings: Record<string, unknown>, creating: boolean): string[] {
  const spec = DEMO_MONITOR_TYPES[type];
  const problems: string[] = [];
  if (creating) for (const setting of spec.settings) if (setting.needed && settings[setting.name] === undefined) problems.push(`${setting.name} is needed for a ${type} monitor.`);
  for (const [name, value] of Object.entries(settings)) {
    if (!spec.settings.some((setting) => setting.name === name)) problems.push(`${name} is not a setting of a ${type} monitor.`);
    else if (name === "intervalSeconds" && (typeof value !== "number" || value < 60)) problems.push("intervalSeconds is at least 60.");
    else if (name === "sourceUrl" && !(typeof value === "string" && value.startsWith("https://"))) problems.push("sourceUrl is an https address.");
  }
  return problems;
}

export function createDemoMonitorsApi(now: number = Date.now()): MonitorsApi {
  let rows = seed(now);
  const find = (id: unknown) => rows.find((row) => row.id === id);
  const replace = (next: MonitorRow) => { rows = rows.map((row) => (row.id === next.id ? next : row)); return next; };
  const visible = (scope: MonitorScope) => rows.filter((row) => scope === "all" || row.yours || (row.routing ?? []).length > 0);
  return {
    types: async () => ({ types: DEMO_MONITOR_TYPES }),
    list: async (scope) => ({ monitors: structuredClone(visible(scope)) }),
    show: async (id) => { const row = find(id); return row ? { monitor: structuredClone(row) } : refusal("not_found", `There is no monitor ${id}.`); },
    change: async (op, input, scope) => {
      if (op === "create") {
        const id = String(input.id ?? ""), type = String(input.sourceType ?? "");
        if (!ID_PATTERN.test(id)) return refusal("invalid", "The id is not usable.", ["id is lower case letters, digits and hyphens, and starts with a letter or digit."]);
        if (find(id)) return refusal("exists", `There is already a monitor ${id}.`);
        if (!DEMO_MONITOR_TYPES[type]) return refusal("invalid", `${type || "A type"} is not a monitor type.`, [`type is one of ${Object.keys(DEMO_MONITOR_TYPES).join(", ")}.`]);
        const settings = (input.settings ?? {}) as Record<string, unknown>;
        const problems = problemsIn(type, settings, true);
        if (problems.length) return refusal("invalid", "The settings do not fit this monitor type.", problems);
        const monitor: MonitorRow = { id, sourceType: type, enabled: false, shared: false, yours: true, paused: false, siteMode: "route", settings: { ...settings, enabled: false }, routing: scope === "publication" ? [{ publicationId: "preview-site", mode: "route" }] : [], status: { lastStatus: null, lastFinishedAt: null, nextDueAt: null } };
        rows = [...rows, monitor];
        return { monitor: structuredClone(monitor), changed: Object.keys(settings).sort(), hint: HINTS.create };
      }
      const row = find(input.id);
      if (!row) return refusal("not_found", `There is no monitor ${String(input.id)}.`);
      if (op === "update") {
        const settings = (input.settings ?? {}) as Record<string, unknown>;
        const problems = problemsIn(row.sourceType ?? "", settings, false);
        if (problems.length) return refusal("invalid", "The settings do not fit this monitor type.", problems);
        const changed = Object.keys(settings).filter((name) => JSON.stringify(settings[name]) !== JSON.stringify(row.settings?.[name])).sort();
        if (!changed.length) return { monitor: structuredClone(row), changed: [], hint: "Nothing changed." };
        const next = replace({ ...row, settings: { ...row.settings, ...settings }, enabled: typeof settings.enabled === "boolean" ? settings.enabled : row.enabled });
        return { monitor: structuredClone(next), changed, hint: HINTS.update };
      }
      if (op === "enable" || op === "disable") {
        const on = op === "enable";
        const next = replace(row.shared ? { ...row, paused: !on } : { ...row, enabled: on, settings: { ...row.settings, enabled: on } });
        return { monitor: structuredClone(next), changed: [op], hint: HINTS[op] };
      }
      if (!row.enabled || row.paused) return refusal("conflict", row.paused ? `${row.id} is paused for this site. Resume it first.` : `${row.id} is disabled. Enable it first.`);
      const asked = Array.isArray(input.modes) ? (input.modes as string[]) : null;
      const next = replace({
        ...row,
        status: { ...row.status, lastStatus: "started", lastFinishedAt: iso(Date.now()) },
        newsModes: row.newsModes && Object.fromEntries(Object.entries(row.newsModes).map(([name, mode]) => [name, !mode.enabled || (asked && !asked.includes(name)) ? mode : { ...mode, lastRunAt: iso(Date.now()), nextRun: iso(Date.now() + mode.everyDays * 24 * HOUR).slice(0, 10) }])),
      });
      return { monitor: structuredClone(next), changed: ["run"], hint: HINTS.run };
    },
  };
}
