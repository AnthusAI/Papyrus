/** The Story view: a Story's fields, its evidence, the next step of its procedure, its open reviews (answered in place) and its star rating. */
export const viewName = "story";
export const commands = ["stories show", "stories evidence list", "stories procedure show", "stories set-rating", "references show", "reviews list", "reviews show", "reviews answer"] as const;

export const storyScript = String.raw`
views.story = {
  draw: data => renderRecord(data.story,'story'),
  actions: (record, lineageId) => {
    if (available.has('stories evidence list')) button('Evidence', () => show(["stories", "evidence", "list",lineageId],'Evidence'));
    if (available.has('stories procedure show')) button('Next step', () => show(["stories", "procedure", "show",lineageId],'Next step'));
    if (available.has('reviews list')) button('Reviews', () => storyReviews(lineageId));
  },
};
async function storyReviews(lineageId, propagate = false) {
  const token = selection;
  try {
    const result = await read(['reviews','list','--subject-type=story','--subject-id=' + lineageId,'--state=open']);
    if (token !== selection) return;
    extra.replaceChildren(); text('h2','Reviews',extra);
    const rows = result.data?.reviews || [];
    if (!rows.length) { print('No open reviews.',extra); return; }
    for (const row of rows) {
      const section = document.createElement('section'); extra.append(section); print(row,section);
      if (available.has('reviews show') && row.id) button('Open review',() => show(['reviews','show',row.id],'Review'),section);
      const hooks = {answered: () => storyReviews(lineageId,true), changed: () => storyReviews(lineageId,true)};
      answerControls(section,{...row,revision:row.updatedAt},hooks);
    }
  } catch (error) { if (propagate) throw error; if (token === selection) status.textContent = error.message; }
}
`;
