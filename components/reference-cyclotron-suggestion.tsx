"use client";

import {
  curationForSuggestionChoice,
  type DelegatedCuration,
  provenanceSummary,
  suggestionConfidenceWords,
  type SuggestionChoice,
} from "../lib/cyclotron-suggestions";
import type { RelevanceCuration, RelevanceDecisionView } from "../lib/relevance-decisions";

const RULE_BUTTON_CLASS =
  "border border-foreground px-3 py-1 text-sm font-semibold text-foreground underline-offset-4 hover:underline disabled:cursor-not-allowed disabled:opacity-100 disabled:line-through";

/** UTC and fixed-format so server and browser render the same words. */
export function formatSuggestionTime(instant: string | null): string {
  if (!instant) return "time not recorded";
  const parsed = new Date(instant);
  if (Number.isNaN(parsed.getTime())) return "time not recorded";
  return `${parsed.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

/** The one-line suggestion in a queue row. Never worded as a decision. */
export function ReferenceSuggestionRowLine({
  decision,
  referenceLineageId,
}: {
  decision: RelevanceDecisionView;
  referenceLineageId: string;
}) {
  return (
    <p className="mt-1 text-xs text-foreground" data-reference-suggestion-row={referenceLineageId}>
      <span className="font-semibold">Suggestion:</span> {decision.label}, {suggestionConfidenceWords(decision)}
    </p>
  );
}

/**
 * The detail's Suggestion block. Agree and Overrule go through the ordinary
 * accept and reject actions; nothing changes until an editor clicks.
 */
export function ReferenceSuggestionBlock({
  decision,
  disabled,
  onCurate,
  referenceLineageId,
  statusLabel,
  settled,
}: {
  decision: RelevanceDecisionView;
  disabled?: boolean;
  onCurate?: (curation: RelevanceCuration) => void;
  referenceLineageId: string;
  statusLabel: string;
  settled: boolean;
}) {
  const choose = (choice: SuggestionChoice) => onCurate?.(curationForSuggestionChoice(decision, choice));
  const suggestsAccept = decision.positiveLabel !== null && decision.label === decision.positiveLabel;
  return (
    <section aria-label="Publication prediction" className="space-y-2 border-y border-foreground py-3" data-reference-suggestion={referenceLineageId}>
      <h3 className="text-xs font-semibold uppercase tracking-wide text-foreground">Publication prediction</h3>
      <p className="text-sm text-foreground">
        Papyrus suggests <span className="font-semibold">{decision.label}</span> ({suggestionConfidenceWords(decision)}).
      </p>
      {decision.reviewDetail ? <p className="text-xs text-foreground">Why review was requested: {decision.reviewDetail}</p> : null}
      <p className="text-xs text-foreground" data-reference-suggestion-notice>
        A suggestion never changes the status until an editor acts. This reference is {statusLabel.toLowerCase()}.
      </p>
      {!settled && onCurate ? (
        <div className="flex flex-wrap gap-2">
          <button
            className={RULE_BUTTON_CLASS}
            data-reference-suggestion-agree
            disabled={disabled}
            onClick={() => choose("agree")}
            type="button"
          >
            Agree ({suggestsAccept ? "accept" : "reject"})
          </button>
          <button
            className={RULE_BUTTON_CLASS}
            data-reference-suggestion-overrule
            disabled={disabled}
            onClick={() => choose("overrule")}
            type="button"
          >
            Overrule ({suggestsAccept ? "reject" : "accept"})
          </button>
        </div>
      ) : null}
    </section>
  );
}

/** The expandable "How this suggestion was made" block, from the recorded provenance. */
export function ReferenceSuggestionProvenance({ decision }: { decision: RelevanceDecisionView }) {
  const summary = provenanceSummary(decision);
  return (
    <details className="text-sm text-foreground" data-reference-suggestion-provenance>
      <summary className="cursor-pointer font-semibold underline-offset-4 hover:underline">How this suggestion was made</summary>
      {summary ? (
        <ul className="mt-2 space-y-1">
          {summary.teachingLabelsSentence ? <li>{summary.teachingLabelsSentence}.</li> : null}
          {summary.primingExamplesSentence ? <li>{summary.primingExamplesSentence}.</li> : null}
          {decision.provenance?.system ? <li>Source: {decision.provenance.system === "cyclotron-lab" ? "Shared publication classifier" : decision.provenance.system}.</li> : null}
          {decision.provenance?.output ? <li>Publication output: {decision.provenance.output}.</li> : null}
          {decision.classifierId ? <li>Classifier: {decision.classifierId}.</li> : null}
          <li>Guidelines code {summary.doctrineShortHash ?? "not recorded"}.</li>
          <li>Suggestion {summary.modelVersion ?? "revision not recorded"}.</li>
          <li>Decided {formatSuggestionTime(summary.decidedAt)}.</li>
        </ul>
      ) : (
        <p className="mt-2">Additional provenance was not recorded for this prediction.</p>
      )}
    </details>
  );
}

/** Shown only when the latest curation of the reference was made by a signed-in person. */
export function CountsAsTrainingLabelNote({ referenceLineageId }: { referenceLineageId: string }) {
  return (
    <p className="border-l-2 border-foreground pl-2 text-xs font-semibold text-foreground" data-reference-training-label={referenceLineageId}>
      Recorded as an editor&rsquo;s own decision.
    </p>
  );
}

/**
 * Shown on a record an agent decided for a person, under a delegation or on
 * their recorded instruction. It counts as that person's training label.
 */
export function DelegatedCurationNote({ delegated, referenceLineageId }: { delegated: DelegatedCuration; referenceLineageId: string }) {
  return (
    <section aria-label="Delegated decision" className="space-y-1 border-l-2 border-foreground pl-2 text-sm text-foreground" data-reference-delegated-curation={referenceLineageId}>
      <p className="font-semibold">
        Decided by {delegated.agent} on behalf of {delegated.person ?? "a person"}
      </p>
      {delegated.instruction ? <blockquote className="italic">&ldquo;{delegated.instruction}&rdquo;</blockquote> : null}
      {delegated.delegationShortId ? <p className="text-xs">Delegation {delegated.delegationShortId}.</p> : null}
      <p className="text-xs font-semibold" data-reference-training-label={referenceLineageId}>
        {delegated.countsAsTrainingLabel
          ? `Recorded as ${delegated.person ?? "the person"}'s own decision.`
          : "Not recorded as a person's own decision."}
      </p>
    </section>
  );
}
