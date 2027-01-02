/** The record card the Story view and the Reference view share: the title, the stage and status as chips, the summary, who and when in words, links to the records it
 * names, refresh, a save that is refused when the record changed, and the star rating as five buttons. Ids stay in the data the commands use and are never drawn.
 * What differs between a Story and a Reference is each view's `actions` function (story.ts, reference.ts). */
export const recordScript = String.raw`
const HIDDEN_FIELDS = new Set(['lineageId','id','currentVersionId','versionState','revision','provenance','title','summary','description','stage','status','author','updatedAt','publishedAt','createdAt','url','source','sourceUri','starRating','stars','rating']);
function addNavigation(value, target) { if (!value || typeof value !== 'object') return; if (Array.isArray(value)) { value.forEach(item => addNavigation(item,target)); return; } for (const [key,item] of Object.entries(value)) { if ((key === 'referenceLineageId' || key === 'storyLineageId') && typeof item === 'string') { const type = key.startsWith('reference') ? 'reference' : 'story'; button('Open ' + type,async () => { try { await openRecord(type,item); } catch (error) { status.textContent = error.message; } },target,{kind:'quiet',icon:'arrow-right'}); } else if (typeof item === 'object') addNavigation(item,target); } }
function currentStars(record) { const value = Number(record.starRating ?? record.stars ?? record.rating); return Number.isInteger(value) && value >= 1 && value <= 5 ? value : 0; }
function renderRecord(record, type) {
  if (!record || typeof record !== 'object') throw new Error('Record unavailable');
  current = record; currentKind = type; title.textContent = record.title || (type === 'reference' ? 'Reference' : 'Story');
  const chips = row(details,'chips');
  if (record.stage) chip(String(record.stage),'pen-line','stage',chips);
  if (record.status) chip(String(record.status),record.status === 'published' || record.status === 'accepted' ? 'circle-check' : 'clock',record.status === 'published' || record.status === 'accepted' ? 'good' : 'plain',chips);
  if (!chips.childNodes.length) chips.remove();
  const body = record.summary || record.description; if (body) text('p',String(body),details,'summary');
  const facts = row(details,'meta');
  const source = record.url || record.sourceUri || record.source;
  if (type === 'reference' && typeof source === 'string' && hostOf(source)) { const item = row(facts,'fact'); item.append(icon('external-link')); externalLink(hostOf(source),source,item); }
  if (record.author) { const item = row(facts,'fact'); text('span','By ' + record.author,item); }
  const published = words(record.publishedAt); if (published) { const item = row(facts,'fact'); item.append(icon('clock')); text('span','Published ' + published,item); }
  const updated = words(record.updatedAt); if (updated) { const item = row(facts,'fact'); item.append(icon('clock')); text('span','Updated ' + updated,item); }
  if (!facts.childNodes.length) facts.remove();
  const rest = Object.entries(record).filter(([key,value]) => !HIDDEN_FIELDS.has(key) && value != null && typeof value !== 'object' && value !== '');
  if (rest.length) { const dl = document.createElement('dl'); for (const [key,value] of rest) { text('dt',key.replace(/([A-Z])/g,' $1').replace(/^./,c => c.toUpperCase()),dl); text('dd',String(value),dl); } details.append(dl); }
  addNavigation(record,details);
  const lineageId = record.lineageId;
  if (!lineageId) return;
  const noun = type === 'story' ? 'stories' : 'references', versionId = record.currentVersionId || record.id;
  views[type].actions(record,lineageId,versionId);
  const starRevision = type === 'story' ? record.revision : record.updatedAt;
  if (available.has(noun + ' set-rating') && versionId && starRevision) {
    const stars = row(actions,'stars'); text('span','Stars',stars,'label'); const now = currentStars(record);
    for (let value = 1; value <= 5; value++) button('',() => mutate([noun,'set-rating',lineageId,'--version-id=' + versionId,'--revision=' + starRevision,'--stars=' + value]),stars,{kind:'star',icon:'star',filled:value <= now,on:value <= now,name:'Rate ' + value + (value === 1 ? ' star' : ' stars'),pressed:value === now});
  }
}
async function refreshRecord() { const token = selection, type = currentKind, noun = type === 'story' ? 'stories' : 'references'; const result = await read([noun,'show',current.lineageId]); if (token !== selection) return false; updateAvailable(result.meta); draw(type,result.data); return true; }
async function mutate(argv) { if (busy) { status.textContent = 'Still saving the last change. Try again in a moment.'; return; } busy = true; const token = selection; saving('Saving…'); try { await write(argv); if (token !== selection) return; try { if (await refreshRecord()) status.textContent = 'Saved.'; } catch (error) { status.textContent = 'Saved, but refresh failed: ' + error.message; } } catch (error) { if (token !== selection) return; if (error.code === 'stale_revision' || error.code === 'stale_version') { status.textContent = 'This record changed. Refreshing; review it before trying again.'; try { await refreshRecord(); } catch (refreshError) { status.textContent = 'This record changed and refresh failed: ' + refreshError.message; } } else status.textContent = error.message; } finally { busy = false; } }
async function show(argv, heading) { const token = selection; try { const result = await read(argv); if (token !== selection) return; extra.replaceChildren(); text('h2',heading,extra); print(result.data,extra); addNavigation(result.data,extra); } catch (error) { if (token === selection) status.textContent = error.message; } }
`;
