"use client";

import { CircleCheck, Pause, Play, Plus, Power, PowerOff, Radio, Save, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { formatWhen } from "../lib/announcements-model";
import { fieldText, settingsFromForm, type FormValues } from "../lib/monitor-form";
import { createDemoMonitorsApi } from "../lib/monitors-demo";
import { isRefusal, liveMonitorsApi, type MonitorRow, type MonitorScope, type MonitorsApi, type MonitorTypeSpec } from "../lib/monitors-client";

type Failure = { message: string | null; problems: string[] };
const NO_FAILURE: Failure = { message: null, problems: [] };
const UNAVAILABLE = "Monitors are unavailable for this site right now.";

/** The words of a monitor's state: never colour alone. */
function stateOf(monitor: MonitorRow): { words: string; variant: "default" | "secondary" | "muted" } {
  if (monitor.shared && monitor.paused) return { words: "Paused for this site", variant: "muted" };
  if (!monitor.enabled) return { words: "Disabled", variant: "muted" };
  return { words: "Enabled", variant: "default" };
}

function nextDue(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return "not scheduled";
  return formatWhen(typeof value === "number" ? new Date(value * 1000).toISOString() : value);
}

/** The Monitors screen (PPY-596f35): every monitor type, set up from the one declared table of its settings. Nothing here is specific to a type. */
export function MonitorsPanel({ isAdmin, isDemo }: { isAdmin: boolean; isDemo: boolean }) {
  const api: MonitorsApi = useMemo(() => (isDemo ? createDemoMonitorsApi() : liveMonitorsApi), [isDemo]);
  const [scope, setScope] = useState<MonitorScope>("publication");
  const [types, setTypes] = useState<Record<string, MonitorTypeSpec> | null>(null);
  const [monitors, setMonitors] = useState<MonitorRow[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [state, setState] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [typeAnswer, listAnswer] = await Promise.all([api.types(), api.list(scope)]);
    if ("types" in typeAnswer) setTypes(typeAnswer.types);
    if ("monitors" in listAnswer) { setMonitors(listAnswer.monitors); setState(null); }
    else setState(isRefusal(listAnswer) ? listAnswer.message : UNAVAILABLE);
  }, [api, scope]);

  useEffect(() => { void refresh(); }, [refresh]);

  return <div className="space-y-4" data-news-desk-admin-panel="monitors">
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Radio aria-hidden="true" size={18} /> Monitors</CardTitle>
        <CardDescription>
          Each monitor collects candidates for the newsroom. A monitor&apos;s settings are data: change them here, with <code>papyrus monitors</code> or through an agent, and they take effect on its next run.
          Schedules stay off until Always-on is ready, so a monitor runs when you run it.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-3">
        {isAdmin ? <label className="flex items-center gap-2 text-sm">
          <span>Show</span>
          <Select value={scope} onValueChange={(value) => { if (value === "publication" || value === "all") { setScope(value); setSelected(null); setCreating(false); } }}>
            <SelectTrigger aria-label="Which monitors" className="w-56"><SelectValue>{scope === "all" ? "The whole pipeline" : "My site's monitors"}</SelectValue></SelectTrigger>
            <SelectContent><SelectItem value="publication">My site&apos;s monitors</SelectItem><SelectItem value="all">The whole pipeline</SelectItem></SelectContent>
          </Select>
        </label> : null}
        <Button type="button" variant="outline" disabled={!types} onClick={() => { setCreating(true); setSelected(null); }} data-monitors-new><Plus aria-hidden="true" /> New monitor</Button>
      </CardContent>
    </Card>

    {state ? <p className="flex items-center gap-2 text-sm text-destructive" role="alert"><TriangleAlert aria-hidden="true" size={16} /> {state}</p> : null}

    <Card>
      <CardContent className="p-0">
        {monitors === null ? <p className="flex items-center gap-2 p-4 text-sm text-muted-foreground" role="status"><Spinner /> Loading monitors…</p> : <ul aria-label="Monitors" className="divide-y divide-border">
          {monitors.map((monitor) => {
            const shown = stateOf(monitor);
            return <li key={monitor.id}>
              <button type="button" aria-pressed={selected === monitor.id} data-monitor-row={monitor.id}
                className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-left text-sm hover:bg-muted aria-pressed:bg-muted"
                onClick={() => { setSelected(monitor.id); setCreating(false); }}>
                <strong className="min-w-40">{monitor.id}</strong>
                <span className="text-muted-foreground">{monitor.sourceType}</span>
                <Badge variant={shown.variant}>{shown.words}</Badge>
                {monitor.shared ? <Badge variant="outline">Shared</Badge> : null}
                <span className="ml-auto max-w-full text-right text-muted-foreground">{monitor.status?.lastStatus ? `${monitor.status.lastStatus}, ${formatWhen(monitor.status.lastFinishedAt)}` : "has not run"}</span>
              </button>
            </li>;
          })}
          {monitors.length === 0 ? <li className="p-4 text-sm text-muted-foreground">No monitor routes to this site yet.</li> : null}
        </ul>}
      </CardContent>
    </Card>

    {creating && types ? <CreateMonitor api={api} types={types} scope={scope} onDone={(id) => { setCreating(false); setSelected(id); void refresh(); }} /> : null}
    {selected && types ? <MonitorDetail key={selected} api={api} id={selected} types={types} scope={scope} isAdmin={isAdmin} onChanged={() => void refresh()} /> : null}
  </div>;
}

function Problems({ failure }: { failure: Failure }) {
  if (!failure.message) return null;
  return <div role="alert" className="space-y-1 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive" data-monitor-problems>
    <p className="flex items-center gap-2 font-medium"><TriangleAlert aria-hidden="true" size={16} /> {failure.message}</p>
    {failure.problems.length ? <ul className="list-disc pl-8">{failure.problems.map((problem) => <li key={problem}>{problem}</li>)}</ul> : null}
  </div>;
}

function SettingFields({ spec, values, onChange, disabled }: { spec: MonitorTypeSpec; values: FormValues; onChange: (name: string, value: string) => void; disabled?: boolean }) {
  return <div className="grid gap-4 md:grid-cols-2">{spec.settings.map((setting) => {
    const multiline = setting.kind === "list of text" || setting.kind === "object";
    const id = `monitor-setting-${setting.name}`;
    const value = values[setting.name] ?? "";
    return <div key={setting.name} className={multiline ? "space-y-1.5 md:col-span-2" : "space-y-1.5"}>
      <label htmlFor={id} className="flex flex-wrap items-center gap-2 text-sm font-medium">
        {setting.name}
        {setting.needed ? <Badge variant="secondary">Needed</Badge> : null}
        <span className="text-xs font-normal text-muted-foreground">{setting.kind}</span>
      </label>
      {multiline ? <Textarea id={id} rows={4} className="font-mono text-xs" disabled={disabled} value={value} onChange={(event) => onChange(setting.name, event.target.value)} />
        : setting.kind === "true or false" ? <Select value={value || "unset"} disabled={disabled} onValueChange={(next) => { if (typeof next === "string") onChange(setting.name, next === "unset" ? "" : next); }}>
          <SelectTrigger id={id} className="w-full"><SelectValue>{value === "true" ? "true" : value === "false" ? "false" : "Not set"}</SelectValue></SelectTrigger>
          <SelectContent><SelectItem value="unset">Not set</SelectItem><SelectItem value="true">true</SelectItem><SelectItem value="false">false</SelectItem></SelectContent>
        </Select>
          : <Input id={id} disabled={disabled} value={value} onChange={(event) => onChange(setting.name, event.target.value)} />}
      <p className="text-xs text-muted-foreground">{setting.help}</p>
    </div>;
  })}</div>;
}

function CreateMonitor({ api, types, scope, onDone }: { api: MonitorsApi; types: Record<string, MonitorTypeSpec>; scope: MonitorScope; onDone: (id: string) => void }) {
  const names = useMemo(() => Object.keys(types).sort(), [types]);
  const [id, setId] = useState("");
  const [type, setType] = useState(names[0] ?? "");
  const [values, setValues] = useState<FormValues>({});
  const [routing, setRouting] = useState('{"publicationId": "", "site": "", "corpusId": ""}');
  const [failure, setFailure] = useState<Failure>(NO_FAILURE);
  const [busy, setBusy] = useState(false);
  const spec = types[type];

  const submit = async () => {
    const { settings, errors } = settingsFromForm(spec.settings, values);
    let routingValue: Record<string, unknown> | undefined;
    if (scope === "publication") {
      try { routingValue = JSON.parse(routing); } catch { errors.push("routing is not valid JSON."); }
    }
    if (errors.length) { setFailure({ message: "Fix these first.", problems: errors }); return; }
    setBusy(true);
    const answer = await api.change("create", { id, sourceType: type, settings, routing: routingValue }, scope);
    setBusy(false);
    if (isRefusal(answer)) setFailure({ message: answer.message, problems: answer.problems });
    else if ("monitor" in answer) onDone(answer.monitor.id);
    else setFailure({ message: UNAVAILABLE, problems: [] });
  };

  return <Card aria-label="New monitor">
    <CardHeader><CardTitle>New monitor</CardTitle><CardDescription>It is created disabled until you enable it.</CardDescription></CardHeader>
    <CardContent className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-1.5"><label htmlFor="monitor-new-id" className="text-sm font-medium">Id</label>
          <Input id="monitor-new-id" value={id} onChange={(event) => setId(event.target.value)} placeholder="lab-blog-feed" /></div>
        <div className="space-y-1.5"><label htmlFor="monitor-new-type" className="text-sm font-medium">Type</label>
          <Select value={type} onValueChange={(next) => { if (typeof next === "string") { setType(next); setValues({}); } }}>
            <SelectTrigger id="monitor-new-type" className="w-full"><SelectValue>{spec ? `${type}: ${spec.label}` : type}</SelectValue></SelectTrigger>
            <SelectContent>{names.map((name) => <SelectItem key={name} value={name}>{name}: {types[name].label}</SelectItem>)}</SelectContent>
          </Select></div>
      </div>
      {spec ? <div className="space-y-1 text-sm"><p>{spec.collects}</p><p className="text-muted-foreground">{spec.cost}</p></div> : null}
      {spec ? <SettingFields spec={spec} values={values} onChange={(name, value) => setValues((current) => ({ ...current, [name]: value }))} /> : null}
      {scope === "publication" ? <div className="space-y-1.5"><label htmlFor="monitor-new-routing" className="text-sm font-medium">Routing to your site</label>
        <Textarea id="monitor-new-routing" rows={3} className="font-mono text-xs" value={routing} onChange={(event) => setRouting(event.target.value)} /></div> : null}
      <Problems failure={failure} />
      <Button type="button" disabled={busy || !id.trim()} onClick={() => void submit()}><Plus aria-hidden="true" /> Create</Button>
    </CardContent>
  </Card>;
}

function MonitorDetail({ api, id, types, scope, isAdmin, onChanged }: { api: MonitorsApi; id: string; types: Record<string, MonitorTypeSpec>; scope: MonitorScope; isAdmin: boolean; onChanged: () => void }) {
  const [monitor, setMonitor] = useState<MonitorRow | null>(null);
  const [values, setValues] = useState<FormValues>({});
  const [failure, setFailure] = useState<Failure>(NO_FAILURE);
  const [notice, setNotice] = useState<string | null>(null);
  const [modes, setModes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  const fill = useCallback((row: MonitorRow) => {
    const spec = row.sourceType ? types[row.sourceType] : undefined;
    setValues(Object.fromEntries((spec?.settings ?? []).map((s) => [s.name, fieldText(s.kind, row.settings?.[s.name])])));
  }, [types]);

  useEffect(() => {
    let live = true;
    void api.show(id, scope).then((answer) => {
      if (!live || !("monitor" in answer)) return;
      setMonitor(answer.monitor);
      fill(answer.monitor);
    });
    return () => { live = false; };
  }, [api, id, scope, fill]);

  const spec = monitor?.sourceType ? types[monitor.sourceType] : undefined;
  const act = async (op: "update" | "enable" | "disable" | "run", extra: Record<string, unknown> = {}) => {
    setNotice(null);
    setBusy(true);
    const answer = await api.change(op, { id, ...extra }, scope);
    setBusy(false);
    if (isRefusal(answer)) { setFailure({ message: answer.message, problems: answer.problems }); return; }
    if (!("monitor" in answer)) { setFailure({ message: UNAVAILABLE, problems: [] }); return; }
    setFailure(NO_FAILURE);
    setMonitor(answer.monitor);
    if (op !== "run") fill(answer.monitor);
    setNotice(answer.hint);
    onChanged();
  };

  if (!monitor || !spec) return <p className="flex items-center gap-2 text-sm text-muted-foreground" role="status"><Spinner /> Loading {id}…</p>;
  const save = () => {
    const { settings, errors } = settingsFromForm(spec.settings, values, monitor.settings ?? {});
    if (errors.length) { setFailure({ message: "Fix these first.", problems: errors }); return; }
    if (Object.keys(settings).length === 0) { setFailure({ message: "Nothing changed.", problems: [] }); return; }
    void act("update", { settings });
  };
  const news = monitor.newsModes ? Object.entries(monitor.newsModes) : [];
  const shown = stateOf(monitor);
  const on = monitor.shared ? !monitor.paused : monitor.enabled;
  const toggleWords = monitor.shared ? (on ? "Pause for my site" : "Resume for my site") : on ? "Disable" : "Enable";
  const ToggleIcon = monitor.shared ? (on ? Pause : Play) : on ? PowerOff : Power;
  return <Card aria-label={`Monitor ${id}`} data-monitor-detail={id}>
    <CardHeader>
      <CardTitle className="flex flex-wrap items-center gap-2">{id} <Badge variant="outline">{monitor.sourceType}</Badge> <Badge variant={shown.variant}>{shown.words}</Badge>{monitor.shared ? <Badge variant="outline">Shared</Badge> : null}</CardTitle>
      <CardDescription>{spec.collects}</CardDescription>
    </CardHeader>
    <CardContent className="space-y-4">
      <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-3" data-monitor-status>
        <div><dt className="text-muted-foreground">Last status</dt><dd>{monitor.status?.lastStatus ?? "has not run"}</dd></div>
        <div><dt className="text-muted-foreground">Last run</dt><dd>{formatWhen(monitor.status?.lastFinishedAt)}</dd></div>
        <div><dt className="text-muted-foreground">Next due</dt><dd>{nextDue(monitor.status?.nextDueAt)}</dd></div>
      </dl>
      <p className="text-sm text-muted-foreground">{spec.cost}</p>
      {news.length ? <table className="w-full text-left text-sm" data-monitor-news-modes>
        <thead><tr className="text-muted-foreground"><th scope="col" className="py-1 font-medium">Mode</th><th scope="col" className="font-medium">On</th><th scope="col" className="font-medium">Every (days)</th><th scope="col" className="font-medium">Window (hours)</th><th scope="col" className="font-medium">Last run</th><th scope="col" className="font-medium">Next run</th></tr></thead>
        <tbody>{news.map(([name, mode]) => <tr key={name} className="border-t border-border">
          <th scope="row" className="py-1.5 font-medium">{name}</th>
          <td>{mode.enabled ? <span className="inline-flex items-center gap-1"><CircleCheck aria-hidden="true" size={14} /> On</span> : "Off"}</td>
          <td>{mode.everyDays}</td><td>{mode.windowHours}</td><td>{formatWhen(mode.lastRunAt)}</td><td>{mode.nextRun}</td></tr>)}</tbody>
      </table> : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="outline" disabled={busy} onClick={() => void act(monitor.shared ? (monitor.paused ? "enable" : "disable") : (monitor.enabled ? "disable" : "enable"))} data-monitor-toggle><ToggleIcon aria-hidden="true" /> {toggleWords}</Button>
        <Button type="button" disabled={busy} onClick={() => void act("run", modes.length ? { modes } : {})} data-monitor-run><Play aria-hidden="true" /> Run now{modes.length ? ` (${modes.join(", ")})` : ""}</Button>
        {monitor.sourceType === "x-news" ? <span className="flex items-center gap-1" role="group" aria-label="Run only these modes">
          <span className="text-sm text-muted-foreground">only</span>
          {["sections", "searches", "trends"].map((name) => <Button key={name} type="button" size="sm" variant={modes.includes(name) ? "default" : "outline"} aria-pressed={modes.includes(name)}
            onClick={() => setModes((current) => (current.includes(name) ? current.filter((m) => m !== name) : [...current, name]))}>{name}</Button>)}
        </span> : null}
        {busy ? <Spinner /> : null}
      </div>
      <h4 className="font-semibold">Settings</h4>
      {monitor.shared && !isAdmin ? <p className="text-sm text-muted-foreground">This monitor is shared. Its source settings are an admin&apos;s; your site changes its own routing and can pause it for itself.</p> : null}
      <SettingFields spec={spec} values={values} disabled={monitor.shared && !isAdmin} onChange={(name, value) => setValues((current) => ({ ...current, [name]: value }))} />
      <Problems failure={failure} />
      {notice ? <p className="flex items-start gap-2 text-sm" role="status" data-monitor-notice><CircleCheck aria-hidden="true" size={16} className="mt-0.5 shrink-0" /> {notice}</p> : null}
      <Button type="button" disabled={busy || (monitor.shared && !isAdmin)} onClick={save} data-monitor-save><Save aria-hidden="true" /> Save settings</Button>
    </CardContent>
  </Card>;
}
