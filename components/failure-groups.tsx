import { ChevronDownIcon, OctagonXIcon, XIcon } from "lucide-react";
import { failedInLast24Hours, failureGroupLine, failureReasonWords } from "../lib/failure-groups";
import type { TodayAttentionEntry, TodayFailureGroup } from "../lib/today-overview";

/** The failed runs that still need a person, one line for each agent and reason with its count and its latest time, newest first. A group opens to show its runs. A group whose
 *  newest failure is within 24 hours stands out by a heavy rule beside it and the words "Last 24 hours"; older ones keep a light rule and say nothing extra. Square, ink on paper, no
 *  inverted fill, no faint text (the newsprint rules). */
export function FailureGroups({ groups, asOf, attention }: { groups: TodayFailureGroup[]; asOf: string; attention: TodayAttentionEntry[] }) {
  const runs = new Map(attention.flatMap((entry) => (entry.kind === "run" ? [[entry.id, entry] as const] : [])));
  return (
    <ul className="space-y-3" data-today-failure-groups>
      {groups.map((group) => {
        const recent = failedInLast24Hours(group, asOf);
        return (
          <li className="today-failure-group" data-today-failure-group={group.lastRunId} data-today-failure-recent={recent ? "true" : "false"} key={`${group.title}:${group.reason}:${group.cause}`}>
            <details>
              <summary className="today-failure-summary">
                <span className="min-w-0 space-y-1">
                  {recent ? (
                    <span className="today-failure-recent" data-today-failure-recent-label>
                      <OctagonXIcon aria-hidden="true" className="size-4 shrink-0" />
                      Last 24 hours
                    </span>
                  ) : null}
                  <span className="block break-words font-semibold" data-today-failure-line>{failureGroupLine(group)}</span>
                  <span className="block break-words" data-today-failure-reason>
                    {failureReasonWords(group.reason)}{group.reason ? <> (<code>{group.reason}</code>)</> : null}
                  </span>
                </span>
                <ChevronDownIcon aria-hidden="true" className="today-failure-chevron size-4 shrink-0" />
              </summary>
              <div className="today-failure-runs space-y-2">
                <p className="break-words" data-today-failure-cause>{group.cause}</p>
                <ul className="space-y-2" data-today-failure-runs>
                  {[...group.runIds].reverse().map((id) => {
                    const run = runs.get(id);
                    return (
                      <li className="today-failure-run" data-today-failure-run={id} key={id}>
                        <span className="flex items-center gap-1.5 font-medium"><XIcon aria-hidden="true" className="size-4 shrink-0" />{run?.neededLocal ? `Failed ${run.neededLocal}` : "Failed"}</span>
                        {run?.error ? <span className="block break-words">Error: {run.error}</span> : null}
                        <span className="block break-all">Run <code>{id}</code></span>
                      </li>
                    );
                  })}
                </ul>
                <p className="break-all">Newest run: <code>{group.command}</code></p>
              </div>
            </details>
          </li>
        );
      })}
    </ul>
  );
}
