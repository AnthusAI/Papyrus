/** Optional MCP Apps. Tool results remain unchanged for hosts without app support.
 *
 * One card, `ui://papyrus/card`, is attached to the `papyrus` tool. It renders a Story or a Reference when the result holds one and nothing for any other
 * result. It reads through `papyrus` and changes records through `papyrus_write`, both with `argv`, so it needs no tool of its own. The commands it may offer
 * come from the tools function in `_meta.papyrus.availableCommands` (the site's grammar words). */
const cardUri = "ui://papyrus/card";
const mimeType = "text/html;profile=mcp-app";
const ui = { csp: { connectDomains: [], resourceDomains: [] } };

/** The grammar words the card may use; the tools function filters this list to what the site runs (`mcp_tools.CARD_COMMANDS` holds the same words). */
export const cardCommands = [
  "stories show", "stories list-evidence", "stories next-steps", "stories set-rating",
  "references show", "references approve", "references reject", "references set-rating",
  "reviews list", "reviews show", "reviews answer",
];

export function listMcpAppResources() {
  return [{ uri: cardUri, name: "Papyrus card", mimeType, _meta: { ui } }];
}

export function withMcpAppMetadata<T extends { name: string; [key: string]: unknown }>(tool: T): T & { _meta?: { ui: { resourceUri: string } } } {
  if (tool.name !== "papyrus") return tool;
  return { ...tool, _meta: { ...(typeof tool._meta === "object" && tool._meta ? tool._meta : {}), ui: { resourceUri: cardUri } } };
}

export function readMcpAppResource(uri: string) {
  if (uri !== cardUri) throw new Error("Unknown MCP App resource");
  return { contents: [{ uri, mimeType, _meta: { ui }, text: cardHtml() }] };
}

function cardHtml() {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>
:root{color-scheme:light dark;font:15px system-ui,sans-serif}body{margin:0;padding:16px}main{max-width:48rem}h1{font-size:1.25rem;margin:.2em 0}h2{font-size:1rem}button,input,textarea{font:inherit}button{margin:.25rem .4rem .25rem 0;padding:.4rem .7rem}dl{display:grid;grid-template-columns:minmax(8rem,auto) 1fr;gap:.4rem}dt{font-weight:600}dd{margin:0;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}label{display:block;margin:.5rem 0}textarea{display:block;width:100%;max-width:32rem}#status{min-height:1.5em}nav{margin-bottom:.5rem}
</style></head><body><main hidden><nav><button id="back" hidden>Back</button></nav><h1 id="title"></h1><p id="status" role="status" aria-live="polite"></p><section id="details" aria-label="Details"></section><section id="actions" aria-label="Actions"></section><section id="extra" aria-label="Additional information"></section></main><script>
(() => {
  const known = new Set(${JSON.stringify(cardCommands)});
  const main = document.querySelector('main'), title = document.getElementById('title'), details = document.getElementById('details'), actions = document.getElementById('actions'), extra = document.getElementById('extra'), status = document.getElementById('status'), back = document.getElementById('back');
  let sequence = 0, current = null, currentKind = null, history = [], available = new Set(), selection = 0, busy = false;
  let provenance;
  const pending = new Map();
  function send(method, params) { parent.postMessage({jsonrpc:'2.0',method,params}, '*'); }
  function request(method, params) { return new Promise((resolve,reject) => { const id = ++sequence; pending.set(id,{resolve,reject}); parent.postMessage({jsonrpc:'2.0',id,method,params},'*'); }); }
  function call(tool, argv) { return request('tools/call',{name:tool,arguments:{argv,...(provenance ? {provenance} : {})}}).then(result => { const sc = result.structuredContent; if (result.isError || sc?.ok === false) { const error = new Error(sc?.error?.message || result.content?.[0]?.text || 'The request failed'); error.code = sc?.error?.code; throw error; } return {data: sc?.result, meta: result._meta}; }); }
  const read = argv => call('papyrus', argv), write = argv => call('papyrus_write', argv);
  function button(label, handler, target = actions) { const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.addEventListener('click',handler); target.append(b); return b; }
  function readable(value) { if (value == null) return ''; if (typeof value !== 'object') return String(value); if (Array.isArray(value)) return value.map(readable).filter(Boolean).join('\\n\\n'); return Object.entries(value).map(([key,item]) => key.replace(/([A-Z])/g,' $1') + ': ' + readable(item)).join('\\n'); }
  function print(value, target) { const pre = document.createElement('pre'); pre.textContent = readable(value); target.append(pre); }
  function updateAvailable(meta) { const words = meta?.papyrus?.availableCommands; available = new Set(Array.isArray(words) ? words.filter(word => typeof word === 'string' && known.has(word)) : []); }
  function clearCard() { selection++; current = null; history = []; main.hidden = true; document.body.style.padding = '0'; send('ui/notifications/size-changed',{height:0}); }
  function renderRecord(record, type) {
    if (!record || typeof record !== 'object') throw new Error('Record unavailable'); current = record; currentKind = type; selection++; main.hidden = false; document.body.style.padding = ''; title.textContent = record.title || (type === 'reference' ? 'Reference' : 'Story'); details.replaceChildren(); actions.replaceChildren(); extra.replaceChildren(); back.hidden = history.length === 0;
    const dl = document.createElement('dl');
    const fields = {lineageId:'Lineage', id:'Version', updatedAt:'Updated', status:'Status', stage:'Stage', summary:'Summary', description:'Description', url:'Source', source:'Source', author:'Author', publishedAt:'Published', createdAt:'Created', versionState:'Version state', provenance:'Provenance', citation:'Citation', notes:'Notes'};
    for (const [key,label] of Object.entries(fields)) { const value = record[key]; if (value == null || typeof value === 'object') continue; const dt = document.createElement('dt'), dd = document.createElement('dd'); dt.textContent = label; dd.textContent = String(value); dl.append(dt,dd); }
    details.append(dl); addNavigation(record,details);
    const lineageId = record.lineageId;
    if (!lineageId) return;
    const noun = type === 'story' ? 'stories' : 'references', versionId = record.currentVersionId || record.id;
    button('Refresh', () => refresh().catch(e => { status.textContent = e.message; }));
    if (type === 'story') {
      if (available.has('stories list-evidence')) button('Evidence', () => show(['stories','list-evidence',lineageId],'Evidence'));
      if (available.has('stories next-steps')) button('Next step', () => show(['stories','next-steps',lineageId],'Next step'));
      if (available.has('reviews list')) button('Reviews', () => reviews(lineageId));
    } else if (available.has('references approve') && available.has('references reject') && versionId && record.updatedAt) {
      const noteLabel = document.createElement('label'); noteLabel.textContent = 'Decision note (required to reject)'; const note = document.createElement('textarea'); noteLabel.append(note); actions.append(noteLabel);
      const decide = (decision) => { const text = note.value.trim(); if (decision === 'reject' && !text) { status.textContent = 'Enter a reason to reject.'; return; } mutate(['references',decision === 'accept' ? 'approve' : 'reject',lineageId,'--version-id=' + versionId,'--revision=' + record.updatedAt,...(text ? ['--note=' + text] : [])]); };
      button('Accept', () => decide('accept')); button('Reject', () => decide('reject'));
    }
    const starRevision = type === 'story' ? record.revision : record.updatedAt;
    if (available.has(noun + ' set-rating') && versionId && starRevision) { const label = document.createElement('label'); label.textContent = 'Stars (1–5) '; const stars = document.createElement('input'); stars.type='number'; stars.min='1'; stars.max='5'; stars.step='1'; label.append(stars); actions.append(label);
    button('Save stars', () => { const value = Number(stars.value); if (!Number.isInteger(value) || value < 1 || value > 5) { status.textContent = 'Enter a whole number from 1 to 5.'; return; } mutate([noun,'set-rating',lineageId,'--version-id=' + versionId,'--revision=' + starRevision,'--stars=' + value]); }); }
  }
  async function refresh() { const token = selection, type = currentKind, noun = type === 'story' ? 'stories' : 'references'; const result = await read([noun,'show',current.lineageId]); if (token !== selection) return false; updateAvailable(result.meta); renderRecord(result.data?.[type],type); return true; }
  async function mutate(argv) { if (busy) return; busy = true; const token = selection; actions.querySelectorAll('button,input,textarea').forEach(control => control.disabled = true); try { await write(argv); if (token !== selection) return; try { if (await refresh()) status.textContent = 'Saved.'; } catch(e) { status.textContent = 'Saved, but refresh failed: ' + e.message; } } catch(e) { if (token !== selection) return; if (e.code === 'stale_revision' || e.code === 'stale_version') { status.textContent = 'This record changed. Refreshing; review it before trying again.'; try { await refresh(); } catch(refreshError) { status.textContent = 'This record changed and refresh failed: ' + refreshError.message; } } else status.textContent = e.message; } finally { busy = false; actions.querySelectorAll('button,input,textarea').forEach(control => control.disabled = false); } }
  async function show(argv,heading) { const token = selection; try { const result = await read(argv); if (token !== selection) return; extra.replaceChildren(); const h = document.createElement('h2'); h.textContent = heading; extra.append(h); print(result.data,extra); addNavigation(result.data,extra); } catch(e) { if (token === selection) status.textContent = e.message; } }
  async function reviews(lineageId, propagate = false) { const token = selection; try { const result = await read(['reviews','list','--subject-type=story','--subject-id=' + lineageId,'--state=open']); if(token !== selection) return; extra.replaceChildren(); const h = document.createElement('h2'); h.textContent = 'Reviews'; extra.append(h); const rows = result.data?.reviews || []; if (!rows.length) { print('No open reviews.',extra); return; } for (const row of rows) { const section = document.createElement('section'); extra.append(section); print(row,section); if (available.has('reviews show') && row.id) button('Open review',() => show(['reviews','show',row.id],'Review'),section); if (available.has('reviews answer') && row.state === 'open' && typeof row.raisedBy === 'string' && row.raisedBy !== 'publish-gate' && row.id && row.updatedAt) { const label = document.createElement('label'); label.textContent = 'Feedback (optional)'; const feedback = document.createElement('textarea'); label.append(feedback); section.append(label); const decisions = row.mode === 'flag' ? [['Acknowledge','acknowledge'],['Reject','reject']] : [['Accept','approve'],['Reject','reject']]; for (const [label,decision] of decisions) button(label,() => answerReview(lineageId,row,decision,feedback.value),section); } } } catch(e) { if (propagate) throw e; if(token === selection) status.textContent = e.message; } }
  async function answerReview(lineageId,row,decision,feedback) { if (busy) return; busy = true; const token = selection; extra.querySelectorAll('button,textarea').forEach(control => control.disabled = true); try { const text = feedback.trim(); await write(['reviews','answer',row.id,'--revision=' + row.updatedAt,'--decision=' + decision,...(text ? ['--feedback=' + text] : [])]); if(token !== selection) return; try { await reviews(lineageId,true); if(token === selection) status.textContent = 'Saved.'; } catch(e) { if(token === selection) status.textContent = 'Saved, but refresh failed: ' + e.message; } } catch(e) { if(token !== selection) return; if(e.code === 'stale_revision' || e.code === 'stale_version') { try { await reviews(lineageId,true); if(token === selection) status.textContent = 'This review changed. Refreshed; review it before trying again.'; } catch(refreshError) { if(token === selection) status.textContent = 'This review changed and refresh failed: ' + refreshError.message; } } else status.textContent = e.message; } finally { busy = false; extra.querySelectorAll('button,textarea').forEach(control => control.disabled = false); } }
  function addNavigation(value,target) { if (!value || typeof value !== 'object') return; if (Array.isArray(value)) { value.forEach(item => addNavigation(item,target)); return; } for (const [key,item] of Object.entries(value)) { if ((key === 'referenceLineageId' || key === 'storyLineageId') && typeof item === 'string') { const type = key.startsWith('reference') ? 'reference' : 'story'; button('Open ' + type,async () => { try { const token = selection; const result = await read([type === 'story' ? 'stories' : 'references','show',item]); if (token !== selection) return; history.push({record:current,type:currentKind,available:[...available]}); updateAvailable(result.meta); renderRecord(result.data?.[type],type); } catch(e) { status.textContent=e.message; } },target); } else if (typeof item === 'object') addNavigation(item,target); } }
  back.addEventListener('click',() => { const previous = history.pop(); if(previous) { available = new Set(previous.available); renderRecord(previous.record,previous.type); } });
  window.addEventListener('message', event => { if(event.source !== parent || !event.data || event.data.jsonrpc !== '2.0') return; const msg = event.data; if (msg.id != null && pending.has(msg.id)) { const p = pending.get(msg.id); pending.delete(msg.id); msg.error ? p.reject(new Error(msg.error.message)) : p.resolve(msg.result); return; } if(msg.method === 'ui/notifications/tool-input') { provenance = msg.params?.arguments?.provenance; } if(msg.method === 'ui/notifications/tool-result') { const sc = msg.params?.structuredContent, data = sc?.ok === true ? sc.result : null; if (data?.story || data?.reference) { updateAvailable(msg.params?._meta); const type = data.story ? 'story' : 'reference'; history = []; renderRecord(data[type],type); } else clearCard(); } });
  request('ui/initialize',{appInfo:{name:'Papyrus cards',version:'1.0.0'},appCapabilities:{},protocolVersion:'2026-01-26'}).then(() => send('ui/notifications/initialized',{})).catch(() => { main.hidden = false; status.textContent='Unable to connect to the host.'; });
})();
</script></body></html>`;
}
