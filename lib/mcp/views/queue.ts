/** The queue view: what needs a person, drawn from the answer to `today` or `reviews list`. Three sections: open review requests (answered here), publish approvals
 * (only read here, never answered) and the drafts in progress (the Stories in any in-progress stage). A row opens its Story or Reference in this view, with Back. */
export const viewName = "queue";
export const commands = ["today", "reviews list", "reviews answer", "stories list", "stories show", "references show"] as const;

export const queueScript = String.raw`
const DRAFT_STAGES = ['assignment','reporting','copywriting','illustration','typesetting'];
views.queue = { draw: drawQueue };
function queueRows(data) {
  const entries = Array.isArray(data?.waiting) ? data.waiting : Array.isArray(data?.reviews) ? data.reviews : [];
  return entries.filter(entry => !entry.kind || entry.kind === 'review').map(entry => {
    const subject = entry.subject || {};
    return {id: entry.id, state: entry.state || 'open', mode: entry.mode, raisedBy: entry.raisedBy, reason: entry.reason || '', about: entry.subjectWords || [subject.type,subject.id].filter(Boolean).join(' '), subjectType: subject.type, subjectId: subject.id, revision: entry.revision || entry.updatedAt, due: entry.deadlineLocal || null, answer: entry.answer?.decision || null};
  });
}
function queueSource(data) {
  const input = lastInput || {};
  if (Array.isArray(input.argv)) return input.argv;
  if (typeof input.command === 'string' && input.command.trim()) return input.command.trim().split(/\s+/);
  return Array.isArray(data?.waiting) ? ['today'] : null;
}
function drawQueue(data) {
  const state = data.queue ? data : {queue: true, rows: queueRows(data), source: queueSource(data), drafts: null, draftsAsked: false};
  shownData = state; current = null; title.textContent = 'Newsroom queue';
  const needs = state.rows.filter(row => row.raisedBy !== 'publish-gate'), approvals = state.rows.filter(row => row.raisedBy === 'publish-gate');
  queueSection('Needs you (' + needs.length + ')',needs,'Nothing is waiting for you.',(row,item) => queueRow(state,row,true,item));
  queueSection('Publish approvals (' + approvals.length + ')',approvals,'No publication is waiting for approval.',(row,item) => queueRow(state,row,false,item));
  if (available.has('stories list')) queueSection('Drafts in progress' + (state.drafts ? ' (' + state.drafts.length + ')' : ''),state.drafts || [],state.drafts ? 'No drafts are in progress.' : 'Loading drafts…',(draft,item) => draftRow(draft,item));
  if (available.has('stories list') && !state.draftsAsked) { state.draftsAsked = true; loadDrafts(state); }
}
function queueSection(heading, rows, empty, drawRow) {
  const section = document.createElement('section'); queueBody.append(section); text('h2',heading,section);
  if (!rows.length) { text('p',empty,section); return; }
  const list = document.createElement('ul'); section.append(list);
  for (const row of rows) { const item = document.createElement('li'); list.append(item); drawRow(row,item); }
}
function queueRow(state, row, answerable, item) {
  {
    text('strong',row.reason || 'Review request',item);
    const facts = [row.about, row.due ? 'goes on without review at ' + row.due : null].filter(Boolean).join(' · ');
    if (facts) text('p',facts,item);
    if (row.state !== 'open') { text('p','Answered' + (row.answer ? ': ' + row.answer : '') + '.',item); }
    else if (!answerable) text('p','A person approves publishing in the newsroom.',item);
    if (row.subjectType === 'story' && row.subjectId && available.has('stories show')) button('Open story',() => openRecord('story',row.subjectId).catch(error => { status.textContent = error.message; }),item);
    if (row.subjectType === 'reference' && row.subjectId && available.has('references show')) button('Open reference',() => openRecord('reference',row.subjectId).catch(error => { status.textContent = error.message; }),item);
    if (answerable) answerControls(item,row,{answered: async decision => { row.state = 'answered'; row.answer = decision; draw('queue',state,true); }, changed: () => refreshQueue(state)});
  }
}
function draftRow(draft, item) {
  {
    text('strong',draft.title || draft.lineageId,item);
    text('p',[draft.stage,draft.updatedAt].filter(Boolean).join(' · '),item);
    if (draft.lineageId && available.has('stories show')) button('Open story',() => openRecord('story',draft.lineageId).catch(error => { status.textContent = error.message; }),item);
  }
}
async function loadDrafts(state) {
  try {
    const found = await Promise.all(DRAFT_STAGES.map(stage => read(['stories','list','--stage=' + stage,'--limit=10'])));
    state.drafts = found.flatMap(result => Array.isArray(result.data?.stories) ? result.data.stories : []).sort((a, b) => String(b.updatedAt || '').localeCompare(String(a.updatedAt || ''))).slice(0,20);
  } catch (error) { state.drafts = []; if (shownData === state) status.textContent = error.message; }
  if (shownData === state) draw('queue',state,true);
}
async function refreshQueue(state) {
  if (!state.source) throw new Error('Run the command again to see the current queue.');
  const result = await read(state.source);
  updateAvailable(result.meta);
  state.rows = queueRows(result.data);
  if (shownData === state) draw('queue',state,true);
}
`;
