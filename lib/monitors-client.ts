"use client";

import { generateClient } from "aws-amplify/data";

/** The data API of monitors (PPY-596f35): the site's own `monitorsRead` and `monitorsChange`, the same two fields the CLI and the MCP tools call. */
export type MonitorSettingSpec = { name: string; kind: string; needed: boolean; help: string };
export type MonitorTypeSpec = { label: string; collects: string; cost: string; settings: MonitorSettingSpec[] };
export type MonitorRow = {
  id: string; sourceType: string | null; enabled: boolean; shared: boolean; yours: boolean; paused?: boolean; siteMode?: string | null;
  settings?: Record<string, unknown>; routing?: Record<string, unknown>[]; routerMode?: string | null; routerEnabled?: boolean | null; decisions?: string | null;
  status?: { lastStatus?: string | null; lastFinishedAt?: string | null; nextDueAt?: number | null };
  newsModes?: Record<string, { enabled: boolean; everyDays: number; windowHours: number; lastRunAt: string | null; nextRun: string }>;
};
export type MonitorsRefusal = { error: string; message: string; problems: string[] };
export type MonitorsAnswer<T> = T | MonitorsRefusal | { state: string };

export function isRefusal(answer: unknown): answer is MonitorsRefusal {
  return typeof answer === "object" && answer !== null && "error" in answer;
}

async function call<T>(field: "monitorsRead" | "monitorsChange", text: string, variables: Record<string, string | null>): Promise<MonitorsAnswer<T>> {
  const client = generateClient({ authMode: "userPool" });
  try {
    const result = (await client.graphql({ query: text, variables })) as { data?: Record<string, unknown>; errors?: { message?: string }[] };
    const raw = result.data?.[field];
    if (result.errors?.length || raw === undefined || raw === null) return { state: "unavailable" };
    return (typeof raw === "string" ? JSON.parse(raw) : raw) as MonitorsAnswer<T>;
  } catch {
    return { state: "unavailable" };
  }
}

const READ = "query MonitorsRead($op: String!, $id: String, $scope: String) { monitorsRead(op: $op, id: $id, scope: $scope) }";
const CHANGE = "mutation MonitorsChange($op: String!, $input: AWSJSON!, $scope: String) { monitorsChange(op: $op, input: $input, scope: $scope) }";

export const loadMonitorTypes = () => call<{ types: Record<string, MonitorTypeSpec> }>("monitorsRead", READ, { op: "types", id: null, scope: "publication" });
export const loadMonitors = (scope: "publication" | "all") => call<{ monitors: MonitorRow[] }>("monitorsRead", READ, { op: "list", id: null, scope });
export const showMonitor = (id: string, scope: "publication" | "all") => call<{ monitor: MonitorRow }>("monitorsRead", READ, { op: "show", id, scope });
export const changeMonitor = (op: MonitorOp, input: Record<string, unknown>, scope: MonitorScope) =>
  call<{ monitor: MonitorRow; changed: string[]; hint: string }>("monitorsChange", CHANGE, { op, input: JSON.stringify(input), scope });

/** The five calls the console makes. The signed-in newsroom answers them from the site's API; the demo workspace and the local preview from memory (`monitors-demo.ts`). */
export type MonitorOp = "create" | "update" | "enable" | "disable" | "run";
export type MonitorScope = "publication" | "all";
export type MonitorsApi = {
  types: typeof loadMonitorTypes;
  list: typeof loadMonitors;
  show: typeof showMonitor;
  change: typeof changeMonitor;
};
export const liveMonitorsApi: MonitorsApi = { types: loadMonitorTypes, list: loadMonitors, show: showMonitor, change: changeMonitor };
