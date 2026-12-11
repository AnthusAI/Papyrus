/** The record card the Story view and the Reference view share: the record's fields, navigation to the records it names, refresh, a save that is refused when the
 * record changed, and the star rating. What differs between a Story and a Reference is each view's `actions` function (story.ts, reference.ts). */
export const recordScript = String.raw`
function addNavigation(value, target) { if (!value || typeof value !== 'object') return; if (Array.isArray(value)) { value.forEach(item => addNavigation(item,target)); return; } for (const [key,item] of Object.entries(value)) { if ((key === 'referenceLineageId' || key === 'storyLineageId') && typeof item === 'string') { const type = key.startsWith('reference') ? 'reference' : 'story'; button('Open ' + type,async () => { try { await openRecord(type,item); } catch (error) { status.textContent = error.message; } },target); } else if (typeof item === 'object') addNavigation(item,target); } }
function renderRecord(record, type) {
  if (!record || typeof record !== 'object') throw new Error('Record unavailable');
  current = record; currentKind = type; title.textContent = record.title || (type === 'reference' ? 'Reference' : 'Story');
  const dl = document.createElement('dl');
  const fields = {lineageId:'Lineage', id:'Version', updatedAt:'Updated', status:'Status', stage:'Stage', summary:'Summary', description:'Description', url:'Source', source:'Source', author:'Author', publishedAt:'Published', createdAt:'Created', versionState:'Version state', provenance:'Provenance', citation:'Citation', notes:'Notes'};
  for (const [key,label] of Object.entries(fields)) { const value = record[key]; if (value == null || typeof value === 'object') continue; const dt = document.createElement('dt'), dd = document.createElement('dd'); dt.textContent = label; dd.textContent = String(value); dl.append(dt,dd); }
  details.append(dl); addNavigation(record,details);
  const lineageId = record.lineageId;
  if (!lineageId) return;
  const noun = type === 'story' ? 'stories' : 'references', versionId = record.currentVersionId || record.id;
  button('Refresh', () => refreshRecord().catch(error => { status.textContent = error.message; }));
  views[type].actions(record,lineageId,versionId);
  const starRevision = type === 'story' ? record.revision : record.updatedAt;
  if (available.has(noun + ' set-rating') && versionId && starRevision) { const label = document.createElement('label'); label.textContent = 'Stars (1–5) '; const stars = document.createElement('input'); stars.type = 'number'; stars.min = '1'; stars.max = '5'; stars.step = '1'; label.append(stars); actions.append(label);
    button('Save stars', () => { const value = Number(stars.value); if (!Number.isInteger(value) || value < 1 || value > 5) { status.textContent = 'Enter a whole number from 1 to 5.'; return; } mutate([noun,'set-rating',lineageId,'--version-id=' + versionId,'--revision=' + starRevision,'--stars=' + value]); }); }
}
async function refreshRecord() { const token = selection, type = currentKind, noun = type === 'story' ? 'stories' : 'references'; const result = await read([noun,'show',current.lineageId]); if (token !== selection) return false; updateAvailable(result.meta); draw(type,result.data); return true; }
async function mutate(argv) { if (busy) return; busy = true; const token = selection; actions.querySelectorAll('button,input,textarea').forEach(control => control.disabled = true); try { await write(argv); if (token !== selection) return; try { if (await refreshRecord()) status.textContent = 'Saved.'; } catch (error) { status.textContent = 'Saved, but refresh failed: ' + error.message; } } catch (error) { if (token !== selection) return; if (error.code === 'stale_revision' || error.code === 'stale_version') { status.textContent = 'This record changed. Refreshing; review it before trying again.'; try { await refreshRecord(); } catch (refreshError) { status.textContent = 'This record changed and refresh failed: ' + refreshError.message; } } else status.textContent = error.message; } finally { busy = false; actions.querySelectorAll('button,input,textarea').forEach(control => control.disabled = false); } }
async function show(argv, heading) { const token = selection; try { const result = await read(argv); if (token !== selection) return; extra.replaceChildren(); const h = document.createElement('h2'); h.textContent = heading; extra.append(h); print(result.data,extra); addNavigation(result.data,extra); } catch (error) { if (token === selection) status.textContent = error.message; } }
`;
