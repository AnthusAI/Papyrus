"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { fieldText, settingsFromForm, type FormValues } from "../lib/monitor-form";
import {
  changeMonitor, isRefusal, loadMonitors, loadMonitorTypes, showMonitor,
  type MonitorRow, type MonitorTypeSpec,
} from "../lib/monitors-client";

/** The Monitors screen (PPY-596f35): every monitor type, set up from the one declared table of its settings. Nothing here is specific to a type. */
export function MonitorsPanel({ isAdmin, isDemo }: { isAdmin: boolean; isDemo: boolean }) {
  const [scope, setScope] = useState<"publication" | "all">("publication");
  const [types, setTypes] = useState<Record<string, MonitorTypeSpec> | null>(null);
  const [monitors, setMonitors] = useState<MonitorRow[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [state, setState] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [typeAnswer, listAnswer] = await Promise.all([loadMonitorTypes(), loadMonitors(scope)]);
    if ("types" in typeAnswer) setTypes(typeAnswer.types);
    if ("monitors" in listAnswer) { setMonitors(listAnswer.monitors); setState(null); }
    else setState(isRefusal(listAnswer) ? listAnswer.message : "Monitors are unavailable for this site right now.");
  }, [scope]);

  useEffect(() => { if (!isDemo) void refresh(); }, [refresh, isDemo]);

  if (isDemo) return <p role="status">Monitors are set up in a signed-in newsroom.</p>;
  return <div data-news-desk-admin-panel="monitors">
    <h2>Monitors</h2>
    <p>Each monitor collects candidates for the newsroom. A monitor&apos;s settings are data: change them here, with <code>papyrus monitors</code> or through an agent, and they take effect on its next run. Schedules stay off until Always-on is ready, so a monitor runs when you run it.</p>
    {isAdmin ? <label>Show <select value={scope} onChange={(event) => { setScope(event.target.value as "publication" | "all"); setSelected(null); }}>
      <option value="publication">my site&apos;s monitors</option><option value="all">the whole pipeline</option></select></label> : null}
    {state ? <p role="alert">{state}</p> : null}
    {monitors === null ? <p role="status">Loading monitors…</p> : <ul aria-label="Monitors">
      {monitors.map((monitor) => <li key={monitor.id}>
        <button type="button" aria-pressed={selected === monitor.id} onClick={() => { setSelected(monitor.id); setCreating(false); }}>
          <strong>{monitor.id}</strong> <span>{monitor.sourceType}</span>
          <span>{monitor.paused ? " paused for this site" : monitor.enabled ? " enabled" : " disabled"}</span>
          <span>{monitor.shared ? " shared" : ""}</span>
        </button>
      </li>)}
      {monitors.length === 0 ? <li>No monitor routes to this site yet.</li> : null}
    </ul>}
    <button type="button" onClick={() => { setCreating(true); setSelected(null); }}>New monitor</button>
    {creating && types ? <CreateMonitor types={types} scope={scope} onDone={(id) => { setCreating(false); setSelected(id); void refresh(); }} /> : null}
    {selected && types ? <MonitorDetail key={selected} id={selected} types={types} scope={scope} isAdmin={isAdmin} onChanged={() => void refresh()} /> : null}
  </div>;
}

function Problems({ problems, message }: { problems: string[]; message: string | null }) {
  if (!message) return null;
  return <div role="alert"><p>{message}</p>{problems.length ? <ul>{problems.map((problem) => <li key={problem}>{problem}</li>)}</ul> : null}</div>;
}

function SettingFields({ spec, values, onChange }: { spec: MonitorTypeSpec; values: FormValues; onChange: (name: string, value: string) => void }) {
  return <>{spec.settings.map((setting) => {
    const multiline = setting.kind === "list of text" || setting.kind === "object";
    const id = `monitor-setting-${setting.name}`;
    return <p key={setting.name}>
      <label htmlFor={id}><strong>{setting.name}</strong>{setting.needed ? " (needed)" : ""} <em>{setting.kind}</em></label><br />
      {multiline
        ? <textarea id={id} rows={4} value={values[setting.name] ?? ""} onChange={(event) => onChange(setting.name, event.target.value)} />
        : <input id={id} value={values[setting.name] ?? ""} onChange={(event) => onChange(setting.name, event.target.value)} />}
      <br /><small>{setting.help}</small>
    </p>;
  })}</>;
}

function CreateMonitor({ types, scope, onDone }: { types: Record<string, MonitorTypeSpec>; scope: "publication" | "all"; onDone: (id: string) => void }) {
  const names = useMemo(() => Object.keys(types).sort(), [types]);
  const [id, setId] = useState("");
  const [type, setType] = useState(names[0] ?? "");
  const [values, setValues] = useState<FormValues>({});
  const [routing, setRouting] = useState('{"publicationId": "", "site": "", "corpusId": ""}');
  const [failure, setFailure] = useState<{ message: string | null; problems: string[] }>({ message: null, problems: [] });
  const spec = types[type];

  const submit = async () => {
    const { settings, errors } = settingsFromForm(spec.settings, values);
    let routingValue: Record<string, unknown> | undefined;
    if (scope === "publication") {
      try { routingValue = JSON.parse(routing); } catch { errors.push("routing is not valid JSON."); }
    }
    if (errors.length) { setFailure({ message: "Fix these first.", problems: errors }); return; }
    const answer = await changeMonitor("create", { id, sourceType: type, settings, routing: routingValue }, scope);
    if (isRefusal(answer)) setFailure({ message: answer.message, problems: answer.problems });
    else if ("monitor" in answer) onDone(answer.monitor.id);
    else setFailure({ message: "Monitors are unavailable for this site right now.", problems: [] });
  };

  return <section aria-label="New monitor">
    <h3>New monitor</h3>
    <p><label>Id <input value={id} onChange={(event) => setId(event.target.value)} /></label></p>
    <p><label>Type <select value={type} onChange={(event) => { setType(event.target.value); setValues({}); }}>
      {names.map((name) => <option key={name} value={name}>{name} — {types[name].label}</option>)}</select></label></p>
    {spec ? <><p>{spec.collects}</p><p><small>{spec.cost}</small></p>
      <SettingFields spec={spec} values={values} onChange={(name, value) => setValues((current) => ({ ...current, [name]: value }))} /></> : null}
    {scope === "publication" ? <p><label>Routing to your site <textarea rows={3} value={routing} onChange={(event) => setRouting(event.target.value)} /></label></p> : null}
    <Problems {...failure} />
    <button type="button" onClick={() => void submit()}>Create (disabled until you enable it)</button>
  </section>;
}

function MonitorDetail({ id, types, scope, isAdmin, onChanged }: { id: string; types: Record<string, MonitorTypeSpec>; scope: "publication" | "all"; isAdmin: boolean; onChanged: () => void }) {
  const [monitor, setMonitor] = useState<MonitorRow | null>(null);
  const [values, setValues] = useState<FormValues>({});
  const [failure, setFailure] = useState<{ message: string | null; problems: string[] }>({ message: null, problems: [] });
  const [notice, setNotice] = useState<string | null>(null);
  const [modes, setModes] = useState<string[]>([]);

  useEffect(() => {
    let live = true;
    void showMonitor(id, scope).then((answer) => {
      if (!live || !("monitor" in answer)) return;
      setMonitor(answer.monitor);
      const spec = answer.monitor.sourceType ? types[answer.monitor.sourceType] : undefined;
      setValues(Object.fromEntries((spec?.settings ?? []).map((s) => [s.name, fieldText(s.kind, answer.monitor.settings?.[s.name])])));
    });
    return () => { live = false; };
  }, [id, scope, types]);

  const spec = monitor?.sourceType ? types[monitor.sourceType] : undefined;
  const act = async (op: "update" | "enable" | "disable" | "run", extra: Record<string, unknown> = {}) => {
    setNotice(null);
    const answer = await changeMonitor(op, { id, ...extra }, scope);
    if (isRefusal(answer)) { setFailure({ message: answer.message, problems: answer.problems }); return; }
    if (!("monitor" in answer)) { setFailure({ message: "Monitors are unavailable for this site right now.", problems: [] }); return; }
    setFailure({ message: null, problems: [] });
    setMonitor(answer.monitor);
    setNotice(answer.hint);
    onChanged();
  };

  if (!monitor || !spec) return <p role="status">Loading {id}…</p>;
  const save = () => {
    const { settings, errors } = settingsFromForm(spec.settings, values, monitor.settings ?? {});
    if (errors.length) { setFailure({ message: "Fix these first.", problems: errors }); return; }
    if (Object.keys(settings).length === 0) { setFailure({ message: "Nothing changed.", problems: [] }); return; }
    void act("update", { settings });
  };
  const news = monitor.newsModes ? Object.entries(monitor.newsModes) : [];
  return <section aria-label={`Monitor ${id}`}>
    <h3>{id} <small>{monitor.sourceType}</small></h3>
    <p>{spec.collects}</p>
    <p>Status: {monitor.status?.lastStatus ?? "has not run"}{monitor.status?.lastFinishedAt ? `, last run ${monitor.status.lastFinishedAt}` : ""}.
      {" "}{monitor.paused ? "Paused for this site." : monitor.enabled ? "Enabled." : "Disabled."}</p>
    {news.length ? <table><thead><tr><th>Mode</th><th>Every (days)</th><th>Window (hours)</th><th>Last run</th><th>Next run</th></tr></thead>
      <tbody>{news.map(([name, mode]) => <tr key={name}><td>{name}</td><td>{mode.everyDays}</td><td>{mode.windowHours}</td><td>{mode.lastRunAt ?? "never"}</td><td>{mode.nextRun}</td></tr>)}</tbody></table> : null}
    <p>
      <button type="button" onClick={() => void act(monitor.shared ? (monitor.paused ? "enable" : "disable") : (monitor.enabled ? "disable" : "enable"))}>
        {monitor.shared ? (monitor.paused ? "Resume for my site" : "Pause for my site") : monitor.enabled ? "Disable" : "Enable"}</button>
      {" "}<button type="button" onClick={() => void act("run", modes.length ? { modes } : {})}>Run now</button>
      {monitor.sourceType === "x-news" ? <label> only <select multiple value={modes} onChange={(event) => setModes(Array.from(event.target.selectedOptions).map((o) => o.value))}>
        {["sections", "searches", "trends"].map((name) => <option key={name} value={name}>{name}</option>)}</select></label> : null}
    </p>
    <h4>Settings</h4>
    {monitor.shared && !isAdmin ? <p>This monitor is shared. Its source settings are an admin&apos;s; your site changes its own routing and can pause it for itself.</p> : null}
    <SettingFields spec={spec} values={values} onChange={(name, value) => setValues((current) => ({ ...current, [name]: value }))} />
    <Problems {...failure} />
    {notice ? <p role="status">{notice}</p> : null}
    <button type="button" onClick={save}>Save settings</button>
  </section>;
}
