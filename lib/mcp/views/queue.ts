/** The queue view: what needs a person, drawn from the answer to `today` or `reviews list`. Three sections: open review requests (answered here), publish approvals
 * (only read here, never answered) and the drafts in progress (the Stories in any in-progress stage). A row opens its Story or Reference in this view, with Back. */
export const viewName = "queue";
export const commands = ["today", "reviews list", "reviews answer", "stories list", "stories show", "references show"] as const;

export const queueScript = String.raw`
const DRAFT_STAGES = ['assignment','reporting','copywriting','illustration','typesetting'];
views.queue = { draw: drawQueue, refresh: () => refreshQueue(shownData) };
function queueRows(data) {
  const entries = Array.isArray(data?.waiting) ? data.waiting : Array.isArray(data?.reviews) ? data.reviews : [];
  return entries.filter(entry => !entry.kind || entry.kind === 'review').map(entry => {
    const subject = entry.subject || {};
    return {id: entry.id, state: entry.state || 'open', mode: entry.mode, raisedBy: entry.raisedBy, reason: entry.reason || '', subjectType: subject.type, subjectId: subject.id, revision: entry.revision || entry.updatedAt, deadline: entry.deadline || null, answer: entry.answer?.decision || null};
  });
}
function queueSource(data) {
  const input = lastInput || {};
  if (Array.isArray(input.argv)) return input.argv;
  if (typeof input.command === 'string' && input.command.trim()) return input.command.trim().split(/\s+/);
  return Array.isArray(data?.waiting) ? ['today'] : null;
}
function drawQueue(data) {
  if (!data.queue && typeof data?.timeZone === 'string') siteZone = data.timeZone;
  const state = data.queue ? data : {queue: true, rows: queueRows(data), source: queueSource(data), drafts: null, draftsAsked: false, titles: {}, titlesAsked: false};
  shownData = state; current = null; title.textContent = 'Newsroom queue';
  const gated = entry => entry.raisedBy === 'publish-gate' || entry.raisedBy === 'adoption-gate'; const needs = state.rows.filter(entry => !gated(entry)), approvals = state.rows.filter(gated);
  queueSection('Needs you',needs.length,needs,'Nothing is waiting for you.',(entry,item) => queueRow(state,entry,true,item));
  queueSection('Approvals',approvals.length,approvals,'Nothing is waiting for approval.',(entry,item) => queueRow(state,entry,false,item));
  if (available.has('stories list')) queueSection('Drafts in progress',state.drafts ? state.drafts.length : null,state.drafts || [],state.drafts ? 'No drafts are in progress.' : 'Loading drafts…',(draft,item) => draftRow(draft,item));
  if (available.has('stories list') && !state.draftsAsked) { state.draftsAsked = true; loadDrafts(state); }
  if (available.has('stories show') && !state.titlesAsked) { state.titlesAsked = true; loadTitles(state); }
}
function queueSection(heading, count, rows, empty, drawRow) {
  const section = document.createElement('section'); section.className = 'block'; queueBody.append(section);
  const head = row(section,'heading'); text('h2',heading,head); if (count != null) text('span',String(count),head,'count');
  if (!rows.length) { text('p',empty,section,'empty'); return; }
  for (const entry of rows) { const item = document.createElement('div'); item.className = 'item'; section.append(item); drawRow(entry,item); }
}
function openStory(id) { return openRecord('story',id).catch(error => { status.textContent = error.message; }); }
function queueRow(state, entry, answerable, item) {
  text('strong',entry.reason || 'Review request',item);
  const meta = row(item,'meta');
  if (!answerable) { const fact = row(meta,'fact'); fact.append(icon('shield-check')); text('span','Waiting for a person to approve publishing in the newsroom',fact); }
  if (entry.subjectType === 'story' && entry.subjectId) { const fact = row(meta,'fact'); fact.append(icon('file-text')); const name = state.titles[entry.subjectId] || 'the Story'; if (available.has('stories show')) linkButton(name,() => openStory(entry.subjectId),fact); else text('span',name,fact); }
  if (entry.subjectType === 'reference' && entry.subjectId) { const fact = row(meta,'fact'); fact.append(icon('file-text')); if (available.has('references show')) linkButton('the Reference',() => openRecord('reference',entry.subjectId).catch(error => { status.textContent = error.message; }),fact); else text('span','the Reference',fact); }
  const due = words(entry.deadline); if (due && entry.state === 'open' && answerable) { const fact = row(meta,'fact'); fact.append(icon('clock')); text('span','Goes on without review ' + due,fact); }
  if (entry.state !== 'open') { const fact = row(item,'fact good'); fact.append(icon('circle-check')); text('span','Answered' + (entry.answer ? ': ' + decisionWords(entry.answer) : ''),fact); }
  const bar = row(item,'line buttons');
  if (entry.state === 'open' && entry.subjectType === 'story' && entry.subjectId && available.has('stories show')) button('Open story',() => openStory(entry.subjectId),bar,{kind:'quiet',icon:'arrow-right'});
  if (entry.state === 'open' && entry.subjectType === 'reference' && entry.subjectId && available.has('references show')) button('Open reference',() => openRecord('reference',entry.subjectId).catch(error => { status.textContent = error.message; }),bar,{kind:'quiet',icon:'arrow-right'});
  if (!bar.childNodes.length) bar.remove();
  if (answerable) answerControls(item,entry,{answered: async decision => { entry.state = 'answered'; entry.answer = decision; draw('queue',state,true); }, changed: () => refreshQueue(state)});
}
function draftRow(draft, item) {
  text('strong',draft.title || 'Untitled draft',item);
  const meta = row(item,'meta');
  if (draft.stage) chip(String(draft.stage),'pen-line','stage',meta);
  const updated = words(draft.updatedAt); if (updated) { const fact = row(meta,'fact'); fact.append(icon('clock')); text('span','Updated ' + updated,fact); }
  if (draft.lineageId && available.has('stories show')) { const bar = row(item,'line buttons'); button('Open story',() => openStory(draft.lineageId),bar,{kind:'quiet',icon:'arrow-right'}); }
}
async function loadDrafts(state) {
  try {
    const found = await Promise.all(DRAFT_STAGES.map(stage => read(['stories','list','--stage=' + stage,'--limit=10'])));
    state.drafts = found.flatMap(result => Array.isArray(result.data?.stories) ? result.data.stories : []).sort((a, b) => String(b.updatedAt || '').localeCompare(String(a.updatedAt || ''))).slice(0,20);
  } catch (error) { state.drafts = []; if (shownData === state) status.textContent = error.message; }
  if (shownData === state) draw('queue',state,true);
}
async function loadTitles(state) {
  const ids = [...new Set(state.rows.filter(entry => entry.subjectType === 'story' && entry.subjectId).map(entry => entry.subjectId))].slice(0,20);
  if (!ids.length) return;
  await Promise.all(ids.map(id => read(['stories','show',id]).then(result => { if (result.data?.story?.title) state.titles[id] = result.data.story.title; }).catch(() => {})));
  if (shownData === state) draw('queue',state,true);
}
async function refreshQueue(state) {
  if (!state.source) throw new Error('Run the command again to see the current queue.');
  const result = await read(state.source);
  updateAvailable(result.meta);
  state.rows = queueRows(result.data); state.titlesAsked = false;
  if (shownData === state) draw('queue',state,true);
}
`;
