/** Answering a review request from a view: the controls and the write, shared by the Story card's reviews and the queue. A row is
 * `{id, state, mode, raisedBy, revision}`; the answer quotes the revision the row carries and is refused as stale when the review has changed. A publish approval
 * never gets a control: a person approves publishing in the newsroom. After an answer the agent is told which review was answered and how. */
export const reviewAnswerScript = String.raw`
function canAnswerReview(row) { return available.has('reviews answer') && row.state === 'open' && typeof row.raisedBy === 'string' && row.raisedBy !== 'publish-gate' && !!row.id && !!row.revision; }
function answerControls(section, row, hooks) {
  if (!canAnswerReview(row)) return;
  const label = document.createElement('label'); label.textContent = 'Feedback (optional)'; const feedback = document.createElement('textarea'); label.append(feedback); section.append(label);
  const decisions = row.mode === 'flag' ? [['Acknowledge','acknowledge'],['Reject','reject']] : [['Accept','approve'],['Reject','reject']];
  for (const [name,decision] of decisions) button(name,() => answerReview(section,row,decision,feedback.value,hooks),section);
}
async function answerReview(section, row, decision, feedback, hooks) {
  if (busy) return; busy = true; const token = selection; const controls = () => section.querySelectorAll('button,textarea'); controls().forEach(control => control.disabled = true);
  try {
    const note = feedback.trim();
    await write(['reviews','answer',row.id,'--revision=' + row.revision,'--decision=' + decision,...(note ? ['--feedback=' + note] : [])]);
    tellAgent('Review ' + row.id + ' was answered: ' + decision + '.',{reviewId:row.id,decision});
    if (token !== selection) return;
    try { await hooks.answered(decision); if (token === selection) status.textContent = 'Saved.'; } catch (error) { if (token === selection) status.textContent = 'Saved, but refresh failed: ' + error.message; }
  } catch (error) {
    if (token !== selection) return;
    if (error.code === 'stale_revision' || error.code === 'stale_version') {
      try { await hooks.changed(); if (token === selection) status.textContent = 'This review changed. Refreshed; review it before trying again.'; } catch (refreshError) { if (token === selection) status.textContent = 'This review changed and refresh failed: ' + refreshError.message; }
    } else status.textContent = error.message;
  } finally { busy = false; controls().forEach(control => control.disabled = false); }
}
`;
