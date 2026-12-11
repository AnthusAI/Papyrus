/** The bridge every view shares: the host protocol (MCP Apps messages), the two tools a view may call, the layout the host's size and display modes decide, and the
 * page chrome (back, title, expand). It is page script held in a string so the app resource needs no file read; the views are concatenated after it in `app.ts`. */
export const bridgeScript = String.raw`
const element = id => document.getElementById(id);
const main = element('app'), title = element('title'), details = element('details'), actions = element('actions'), extra = element('extra'), queueBody = element('queue'), status = element('status'), back = element('back'), expand = element('expand');
const views = {};
const pending = new Map();
let sequence = 0, provenance, lastInput, hostContext = {}, current = null, currentKind = null, history = [], available = new Set(), selection = 0, busy = false, shown = null, shownData = null;
function send(method, params) { parent.postMessage({jsonrpc:'2.0',method,params}, '*'); }
function request(method, params) { return new Promise((resolve,reject) => { const id = ++sequence; pending.set(id,{resolve,reject}); parent.postMessage({jsonrpc:'2.0',id,method,params},'*'); }); }
function call(tool, argv) { return request('tools/call',{name:tool,arguments:{argv,...(provenance ? {provenance} : {})}}).then(result => { const sc = result.structuredContent; if (result.isError || sc?.ok === false) { const error = new Error(sc?.error?.message || result.content?.[0]?.text || 'The request failed'); error.code = sc?.error?.code; throw error; } return {data: sc?.result, meta: result._meta}; }); }
const read = argv => call('papyrus', argv), write = argv => call('papyrus_write', argv);
function button(label, handler, target = actions) { const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.addEventListener('click',handler); target.append(b); return b; }
function text(tag, content, target) { const node = document.createElement(tag); node.textContent = content; target.append(node); return node; }
function readable(value) { if (value == null) return ''; if (typeof value !== 'object') return String(value); if (Array.isArray(value)) return value.map(readable).filter(Boolean).join('\n\n'); return Object.entries(value).map(([key,item]) => key.replace(/([A-Z])/g,' $1') + ': ' + readable(item)).join('\n'); }
function print(value, target) { const pre = document.createElement('pre'); pre.textContent = readable(value); target.append(pre); }
function updateAvailable(meta) { const words = meta?.papyrus?.availableCommands; available = new Set(Array.isArray(words) ? words.filter(word => typeof word === 'string') : []); }
function offeredModes() { return Array.isArray(hostContext.availableDisplayModes) ? hostContext.availableDisplayModes : []; }
function containerWidth() { const box = hostContext.containerDimensions || {}; return typeof box.width === 'number' ? box.width : typeof box.maxWidth === 'number' ? box.maxWidth : window.innerWidth; }
function layout() { document.body.classList.toggle('compact', containerWidth() < 600); document.body.classList.toggle('wide', hostContext.displayMode === 'fullscreen'); expand.hidden = main.hidden || !offeredModes().includes('fullscreen') || hostContext.displayMode === 'fullscreen'; }
function tellAgent(words, facts) { request('ui/update-model-context',{content:[{type:'text',text:words}],structuredContent:facts}).catch(() => {}); }
function draw(name, data, again = false) { const view = views[name]; if (!view) { clearView(); return; } if (!again) selection++; shown = name; shownData = data; main.hidden = false; document.body.style.padding = ''; for (const section of [details,actions,extra,queueBody]) section.replaceChildren(); back.hidden = history.length === 0; view.draw(data); layout(); }
function clearView() { selection++; shown = null; shownData = null; current = null; history = []; main.hidden = true; document.body.style.padding = '0'; layout(); send('ui/notifications/size-changed',{height:0}); }
function navigate(name, data, meta) { if (shown) history.push({name:shown,data:shownData,available:[...available]}); updateAvailable(meta); draw(name,data); }
async function openRecord(type, id) { const token = selection; const result = await read([type === 'story' ? 'stories' : 'references','show',id]); if (token !== selection) return; navigate(type,result.data,result.meta); }
back.addEventListener('click',() => { const previous = history.pop(); if (previous) { available = new Set(previous.available); draw(previous.name,previous.data); } });
expand.addEventListener('click',() => { request('ui/request-display-mode',{mode:'fullscreen'}).then(result => { hostContext.displayMode = result?.mode || 'fullscreen'; layout(); }).catch(error => { status.textContent = error.message; }); });
window.addEventListener('resize',layout);
window.addEventListener('message', event => {
  if (event.source !== parent || !event.data || event.data.jsonrpc !== '2.0') return;
  const msg = event.data;
  if (msg.id != null && pending.has(msg.id)) { const waiting = pending.get(msg.id); pending.delete(msg.id); msg.error ? waiting.reject(new Error(msg.error.message)) : waiting.resolve(msg.result); return; }
  if (msg.method === 'ui/notifications/host-context-changed') { Object.assign(hostContext,msg.params || {}); layout(); }
  if (msg.method === 'ui/notifications/tool-input') { provenance = msg.params?.arguments?.provenance; lastInput = msg.params?.arguments; }
  if (msg.method === 'ui/notifications/tool-result') {
    const sc = msg.params?.structuredContent, name = msg.params?._meta?.papyrus?.view;
    status.textContent = '';
    if (sc?.ok === true && typeof name === 'string' && views[name]) { updateAvailable(msg.params?._meta); history = []; draw(name,sc.result); } else clearView();
  }
});
request('ui/initialize',{appInfo:{name:'Papyrus',version:'2.0.0'},appCapabilities:{availableDisplayModes:['inline','fullscreen']},protocolVersion:'2026-01-26'}).then(result => { hostContext = result?.hostContext || {}; layout(); send('ui/notifications/initialized',{}); }).catch(() => { main.hidden = false; status.textContent = 'Unable to connect to the host.'; });
`;
