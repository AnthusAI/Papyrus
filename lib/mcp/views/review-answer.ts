/** Answering a review request from a view: the controls and the write, shared by the Story card's reviews and the queue. A row is
 * `{id, state, mode, raisedBy, revision}`; the answer quotes the revision the row carries and is refused as stale when the review has changed. A publish approval
 * never gets a control: a person approves publishing in the newsroom. The choices are exactly Accept and Reject. The note is a full-width box below the buttons that
 * opens when the person chooses Add a note or chooses Reject (a second Reject sends it). After an answer the agent is told which review was answered and how. */
export const reviewAnswerScript = String.raw`
function canAnswerReview(row) { return available.has('reviews answer') && row.state === 'open' && typeof row.raisedBy === 'string' && row.raisedBy !== 'publish-gate' && row.raisedBy !== 'adoption-gate' && !!row.id && !!row.revision; }
function decisionWords(decision) { return decision === 'reject' ? 'Rejected' : 'Accepted'; }
function answerControls(section, row, hooks) {
  if (!canAnswerReview(row)) return;
  const bar = row_(section, 'line buttons'); const wrap = document.createElement('div'); wrap.className = 'notebox'; wrap.hidden = true; const note = noteBox(wrap,'Add a note for the requester (optional)');
  const send = decision => answerReview(section,row,decision,note.value,hooks);
  button('Accept',() => send(row.mode === 'flag' ? 'acknowledge' : 'approve'),bar,{kind:'primary',icon:'check'});
  button('Reject',() => { if (wrap.hidden) { wrap.hidden = false; note.focus(); status.textContent = 'Add a reason if you like, then choose Reject again.'; } else send('reject'); },bar,{kind:'danger',icon:'x'});
  button('Add a note',() => { wrap.hidden = !wrap.hidden; if (!wrap.hidden) note.focus(); },bar,{kind:'quiet',icon:'message-square-plus'});
  section.append(wrap);
}
function row_(target, className) { return row(target,className); }
async function answerReview(section, row, decision, feedback, hooks) {
  if (busy) { status.textContent = 'Still saving the last change. Try again in a moment.'; return; }
  busy = true; const token = selection; section.setAttribute('aria-busy','true'); saving('Saving…');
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
  } finally { busy = false; section.removeAttribute('aria-busy'); }
}
`;
