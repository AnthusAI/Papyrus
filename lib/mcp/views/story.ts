/** The Story view: a Story's fields, its evidence, the next step of its procedure, its open reviews (answered in place) and its star rating. */
export const viewName = "story";
export const commands = ["stories show", "stories evidence list", "stories procedure show", "stories set-rating", "references show", "reviews list", "reviews answer"] as const;

export const storyScript = String.raw`
views.story = {
  draw: data => renderRecord(data.story,'story'),
  refresh: () => refreshRecord(),
  actions: (record, lineageId) => {
    const bar = row(actions,'line buttons');
    if (available.has('stories evidence list')) button('Evidence', () => show(["stories", "evidence", "list",lineageId],'Evidence'),bar,{icon:'file-text'});
    if (available.has('stories procedure show')) button('Next step', () => show(["stories", "procedure", "show",lineageId],'Next step'),bar,{icon:'arrow-right'});
    if (available.has('reviews list')) button('Reviews', () => storyReviews(lineageId),bar,{icon:'message-square'});
    if (!bar.childNodes.length) bar.remove();
  },
};
async function storyReviews(lineageId, propagate = false) {
  const token = selection;
  try {
    const result = await read(['reviews','list','--subject-type=story','--subject-id=' + lineageId,'--state=open']);
    if (token !== selection) return;
    extra.replaceChildren(); text('h2','Reviews',extra);
    const rows = result.data?.reviews || [];
    if (!rows.length) { text('p','No open reviews.',extra,'empty'); return; }
    for (const found of rows) {
      const item = document.createElement('div'); item.className = 'item'; extra.append(item);
      text('strong',found.reason || 'Review request',item);
      const meta = row(item,'meta'); const raised = row(meta,'fact'); raised.append(icon('clock')); text('span',[found.raisedBy ? 'Asked by ' + found.raisedBy : null,words(found.raisedAt)].filter(Boolean).join(' · '),raised);
      if (found.state && found.state !== 'open') { const done = row(item,'fact good'); done.append(icon('circle-check')); text('span','Answered',done); }
      const hooks = {answered: () => storyReviews(lineageId,true), changed: () => storyReviews(lineageId,true)};
      answerControls(item,{...found,revision:found.updatedAt},hooks);
    }
  } catch (error) { if (propagate) throw error; if (token === selection) status.textContent = error.message; }
}
`;
