import assert from "node:assert/strict";
import { test } from "node:test";
import { fieldText, parseField, settingsFromForm } from "../lib/monitor-form";

const spec = (name: string, kind: string) => ({ name, kind, needed: false, help: "" });

test("each kind of setting is read from its field, and a bad one says so in words", () => {
  assert.deepEqual(parseField(spec("intervalSeconds", "whole number"), " 120 "), { ok: true, value: 120 });
  assert.deepEqual(parseField(spec("intervalSeconds", "whole number"), "1.5"), { ok: false, message: "intervalSeconds is a whole number." });
  assert.deepEqual(parseField(spec("enabled", "true or false"), "true"), { ok: true, value: true });
  assert.deepEqual(parseField(spec("queries", "list of text"), "a\n\n b "), { ok: true, value: ["a", "b"] });
  assert.deepEqual(parseField(spec("binding", "object"), '{"a": 1}'), { ok: true, value: { a: 1 } });
  assert.equal((parseField(spec("binding", "object"), "[1]") as { ok: boolean }).ok, false);
  assert.equal((parseField(spec("binding", "object"), "{nope") as { message: string }).message, "binding is not valid JSON.");
  assert.deepEqual(parseField(spec("sourceUrl", "text"), "  "), { ok: true, value: undefined });
});

test("only the fields that changed are sent, and every unreadable field is listed", () => {
  const specs = [spec("sourceUrl", "text"), spec("intervalSeconds", "whole number"), spec("excludeDomains", "list of text")];
  const { settings, errors } = settingsFromForm(specs, { sourceUrl: "https://a.example/feed", intervalSeconds: "x", excludeDomains: "a.example" }, { sourceUrl: "https://a.example/feed", excludeDomains: [] });
  assert.deepEqual(settings, { excludeDomains: ["a.example"] });
  assert.deepEqual(errors, ["intervalSeconds is a whole number."]);
});

test("a stored setting is shown in its field the way it is typed", () => {
  assert.equal(fieldText("list of text", ["a", "b"]), "a\nb");
  assert.equal(fieldText("object", { a: 1 }), '{\n  "a": 1\n}');
  assert.equal(fieldText("whole number", undefined), "");
});
