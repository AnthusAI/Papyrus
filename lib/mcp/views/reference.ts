/** The Reference view: a Reference's fields, its decision (accept, or reject with a note) and its star rating. */
export const viewName = "reference";
export const commands = ["references show", "references approve", "references reject", "references set-rating", "stories show"] as const;

export const referenceScript = String.raw`
views.reference = {
  draw: data => renderRecord(data.reference,'reference'),
  actions: (record, lineageId, versionId) => {
    if (!(available.has('references approve') && available.has('references reject') && versionId && record.updatedAt)) return;
    const noteLabel = document.createElement('label'); noteLabel.textContent = 'Decision note (required to reject)'; const note = document.createElement('textarea'); noteLabel.append(note); actions.append(noteLabel);
    const decide = decision => { const words = note.value.trim(); if (decision === 'reject' && !words) { status.textContent = 'Enter a reason to reject.'; return; } mutate(['references',decision === 'accept' ? 'approve' : 'reject',lineageId,'--version-id=' + versionId,'--revision=' + record.updatedAt,...(words ? ['--note=' + words] : [])]); };
    button('Accept', () => decide('accept')); button('Reject', () => decide('reject'));
  },
};
`;
