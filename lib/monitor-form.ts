import type { MonitorSettingSpec } from "./monitors-client";

/** The form of a monitor's settings is made from its type's declared settings: one field of each kind, no per-type code (PPY-596f35). */
export type FormValues = Record<string, string>;

/** How a stored setting is shown in its field. */
export function fieldText(kind: string, value: unknown): string {
  if (value === undefined || value === null) return "";
  if (kind === "list of text") return Array.isArray(value) ? value.join("\n") : String(value);
  if (kind === "object") return JSON.stringify(value, null, 2);
  return String(value);
}

/** What a field's text means as a setting, or why it cannot be one. An empty field is no setting. */
export function parseField(spec: MonitorSettingSpec, text: string): { ok: true; value: unknown } | { ok: false; message: string } | { ok: true; value: undefined } {
  const trimmed = text.trim();
  if (trimmed === "") return { ok: true, value: undefined };
  if (spec.kind === "whole number") {
    return /^-?\d+$/.test(trimmed) ? { ok: true, value: Number(trimmed) } : { ok: false, message: `${spec.name} is a whole number.` };
  }
  if (spec.kind === "true or false") {
    if (trimmed === "true" || trimmed === "false") return { ok: true, value: trimmed === "true" };
    return { ok: false, message: `${spec.name} is true or false.` };
  }
  if (spec.kind === "list of text") return { ok: true, value: trimmed.split("\n").map((line) => line.trim()).filter(Boolean) };
  if (spec.kind === "object") {
    try {
      const parsed = JSON.parse(trimmed);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? { ok: true, value: parsed } : { ok: false, message: `${spec.name} is a JSON object.` };
    } catch {
      return { ok: false, message: `${spec.name} is not valid JSON.` };
    }
  }
  return { ok: true, value: trimmed };
}

/** The settings of the changed fields, or every field that cannot be read (the server then checks the values and lists its own problems). */
export function settingsFromForm(specs: MonitorSettingSpec[], values: FormValues, original: Record<string, unknown> = {}): { settings: Record<string, unknown>; errors: string[] } {
  const settings: Record<string, unknown> = {};
  const errors: string[] = [];
  for (const spec of specs) {
    if (!(spec.name in values)) continue;
    const parsed = parseField(spec, values[spec.name]);
    if (!parsed.ok) { errors.push(parsed.message); continue; }
    if (parsed.value === undefined) continue;
    if (JSON.stringify(parsed.value) !== JSON.stringify(original[spec.name])) settings[spec.name] = parsed.value;
  }
  return { settings, errors };
}
