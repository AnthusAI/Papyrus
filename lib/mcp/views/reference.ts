/** The Reference view: a Reference's fields, its decision (accept, or reject with a note) and its star rating. */
export const viewName = "reference";
export const commands = ["references show", "references approve", "references reject", "references set-rating", "stories show"] as const;

export const referenceScript = String.raw`
views.reference = {
  draw: data => renderRecord(data.reference,'reference'),
  refresh: () => refreshRecord(),
  actions: (record, lineageId, versionId) => {
    if (!(available.has('references approve') && available.has('references reject') && versionId && record.updatedAt)) return;
    const bar = row(actions,'line buttons'); const note = noteBox(actions,'Decision note (required to reject)');
    const decide = decision => { const reason = note.value.trim(); if (decision === 'reject' && !reason) { status.textContent = 'Enter a reason to reject.'; note.focus(); return; } mutate(['references',decision === 'accept' ? 'approve' : 'reject',lineageId,'--version-id=' + versionId,'--revision=' + record.updatedAt,...(reason ? ['--note=' + reason] : [])]); };
    button('Accept',() => decide('accept'),bar,{kind:'primary',icon:'check'}); button('Reject',() => decide('reject'),bar,{kind:'danger',icon:'x'});
  },
};
`;
