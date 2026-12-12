/** The bridge every view shares: the host protocol (MCP Apps messages), the two tools a view may call, the host's theme and size (style variables, display modes,
 * container width), the small drawing kit (Lucide icons, buttons, chips, times in words) and the page chrome (back, title, refresh, expand). It is page script held in a
 * string so the app resource needs no file read; the views are concatenated after it in `app.ts`. */
export const bridgeScript = String.raw`
const element = id => document.getElementById(id);
const main = element('app'), title = element('title'), details = element('details'), actions = element('actions'), extra = element('extra'), queueBody = element('queue'), status = element('status'), back = element('back'), expand = element('expand'), refreshButton = element('refresh');
const views = {};
const pending = new Map();
let sequence = 0, provenance, lastInput, hostContext = {}, siteZone = null, current = null, currentKind = null, history = [], available = new Set(), selection = 0, busy = false, shown = null, shownData = null;
function send(method, params) { parent.postMessage({jsonrpc:'2.0',method,params}, '*'); }
function request(method, params) { return new Promise((resolve,reject) => { const id = ++sequence; pending.set(id,{resolve,reject}); parent.postMessage({jsonrpc:'2.0',id,method,params},'*'); }); }
function call(tool, argv) { return request('tools/call',{name:tool,arguments:{argv,...(provenance ? {provenance} : {})}}).then(result => { const sc = result.structuredContent; if (result.isError || sc?.ok === false) { const error = new Error(sc?.error?.message || result.content?.[0]?.text || 'The request failed'); error.code = sc?.error?.code; throw error; } return {data: sc?.result, meta: result._meta}; }); }
const read = argv => call('papyrus', argv), write = argv => call('papyrus_write', argv);

const ICONS = {
  star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
  'refresh-cw': '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  'maximize-2': '<polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" x2="14" y1="3" y2="10"/><line x1="3" x2="10" y1="21" y2="14"/>',
  'arrow-left': '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
  'arrow-right': '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  'message-square': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  'message-square-plus': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M12 7v6"/><path d="M9 10h6"/>',
  'external-link': '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  'circle-check': '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  'shield-check': '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
  'file-text': '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  'pen-line': '<path d="M12 20h9"/><path d="M16.376 3.622a1 1 0 0 1 3.002 3.002L7.368 18.635a2 2 0 0 1-.855.506l-2.872.838a.5.5 0 0 1-.62-.62l.838-2.872a2 2 0 0 1 .506-.854z"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
  'image-plus': '<path d="M16 5h6"/><path d="M19 2v6"/><path d="M21 11.5V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7.5"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/><circle cx="9" cy="9" r="2"/>',
  'file-image': '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><circle cx="10" cy="12" r="2"/><path d="m20 17-1.296-1.296a2.41 2.41 0 0 0-3.408 0L9 22"/>',
  'loader-circle': '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
  'circle-alert': '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
};
function icon(name, filled) { const span = document.createElement('span'); span.className = 'icon'; span.setAttribute('aria-hidden','true'); span.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" fill="' + (filled ? 'currentColor' : 'none') + '" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || '') + '</svg>'; return span; }
function button(label, handler, target = actions, options = {}) {
  const b = document.createElement('button'); b.type = 'button'; b.className = 'btn ' + (options.kind || 'secondary');
  if (options.icon) b.append(icon(options.icon,options.filled));
  if (label) b.append(document.createTextNode(label));
  if (options.name) b.setAttribute('aria-label',options.name);
  if (options.on) b.classList.add('on');
  if (options.pressed != null) b.setAttribute('aria-pressed',String(options.pressed));
  b.addEventListener('click',handler); target.append(b); return b;
}
function chip(label, iconName, tone, target) { const span = document.createElement('span'); span.className = 'chip ' + (tone || ''); if (iconName) span.append(icon(iconName)); span.append(document.createTextNode(label)); target.append(span); return span; }
function text(tag, content, target, className) { const node = document.createElement(tag); node.textContent = content; if (className) node.className = className; target.append(node); return node; }
function row(target, className) { const node = document.createElement('div'); node.className = className || 'line'; target.append(node); return node; }
function noteBox(target, label) { const area = document.createElement('textarea'); area.rows = 3; area.placeholder = label; area.setAttribute('aria-label',label); area.className = 'note'; target.append(area); return area; }
function externalLink(label, url, target) { const a = document.createElement('a'); a.href = url; a.textContent = label; a.className = 'link'; a.addEventListener('click',event => { event.preventDefault(); request('ui/open-link',{url}).catch(() => {}); }); target.append(a); return a; }
function linkButton(label, handler, target) { const a = document.createElement('a'); a.href = '#'; a.textContent = label; a.className = 'link'; a.addEventListener('click',event => { event.preventDefault(); handler(); }); target.append(a); return a; }
function readable(value) { if (value == null) return ''; if (typeof value !== 'object') return String(value); if (Array.isArray(value)) return value.map(readable).filter(Boolean).join('\n\n'); return Object.entries(value).map(([key,item]) => key.replace(/([A-Z])/g,' $1') + ': ' + readable(item)).join('\n'); }
function print(value, target) { const pre = document.createElement('pre'); pre.textContent = readable(value); target.append(pre); }

function words(value) {
  if (!value) return '';
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(String(value));
  const moment = new Date(dateOnly ? value + 'T12:00:00Z' : value);
  if (isNaN(moment.getTime())) return '';
  const zone = dateOnly ? 'UTC' : (siteZone || hostContext.timeZone || undefined);
  const parts = (date, options) => Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:zone,...options}).formatToParts(date).map(part => [part.type,part.value]));
  const day = date => { const p = parts(date,{year:'numeric',month:'numeric',day:'numeric'}); return Date.UTC(+p.year,+p.month - 1,+p.day); };
  const gap = Math.round((day(moment) - day(new Date())) / 86400000);
  const clock = dateOnly ? '' : new Intl.DateTimeFormat('en-US',{timeZone:zone,hour:'numeric',minute:'2-digit'}).format(moment);
  if (gap === 0) return dateOnly ? 'today' : 'today ' + clock;
  if (gap === -1) return dateOnly ? 'yesterday' : 'yesterday ' + clock;
  if (gap === 1) return dateOnly ? 'tomorrow' : 'tomorrow ' + clock;
  const p = parts(moment,{weekday:'long',month:'long',day:'numeric',year:'numeric'});
  const zoneName = dateOnly ? '' : ' ' + (parts(moment,{timeZoneName:'shortGeneric'}).timeZoneName || '');
  const year = +p.year === +parts(new Date(),{year:'numeric'}).year ? '' : ' ' + p.year;
  return p.weekday + ' ' + p.day + ' ' + p.month + year + (dateOnly ? '' : ', ' + clock + zoneName);
}
function hostOf(url) { try { return new URL(url).hostname.replace(/^www\./,''); } catch (error) { return ''; } }

function updateAvailable(meta) { const names = meta?.papyrus?.availableCommands; available = new Set(Array.isArray(names) ? names.filter(word => typeof word === 'string') : []); }
function offeredModes() { return Array.isArray(hostContext.availableDisplayModes) ? hostContext.availableDisplayModes : []; }
function containerWidth() { const box = hostContext.containerDimensions || {}; return typeof box.width === 'number' ? box.width : typeof box.maxWidth === 'number' ? box.maxWidth : window.innerWidth; }
function applyHostStyle() {
  const root = document.documentElement, styles = hostContext.styles || {};
  for (const [name,value] of Object.entries(styles.variables || {})) if (name.startsWith('--') && typeof value === 'string') root.style.setProperty(name,value);
  if (hostContext.theme === 'light' || hostContext.theme === 'dark') root.style.colorScheme = hostContext.theme;
  if (typeof styles.css?.fonts === 'string') { let sheet = element('host-fonts'); if (!sheet) { sheet = document.createElement('style'); sheet.id = 'host-fonts'; document.head.append(sheet); } sheet.textContent = styles.css.fonts; }
}
function layout() {
  applyHostStyle();
  document.body.classList.toggle('compact', containerWidth() < 600); document.body.classList.toggle('wide', hostContext.displayMode === 'fullscreen');
  expand.hidden = main.hidden || !offeredModes().includes('fullscreen') || hostContext.displayMode === 'fullscreen';
  refreshButton.hidden = main.hidden || !(shown && views[shown] && views[shown].refresh);
}
function saving(message) { status.textContent = message || 'Saving…'; status.className = ''; }
function tellAgent(sentence, facts) { request('ui/update-model-context',{content:[{type:'text',text:sentence}],structuredContent:facts}).catch(() => {}); }
function draw(name, data, again = false) { const view = views[name]; if (!view) { clearView(); return; } if (!again) selection++; if (shown && shown !== name && views[shown] && views[shown].leave) views[shown].leave(); shown = name; shownData = data; main.hidden = false; document.body.style.padding = ''; for (const section of [details,actions,extra,queueBody]) section.replaceChildren(); back.hidden = history.length === 0; view.draw(data); layout(); }
function clearView() { selection++; if (shown && views[shown] && views[shown].leave) views[shown].leave(); shown = null; shownData = null; current = null; history = []; main.hidden = true; document.body.style.padding = '0'; layout(); send('ui/notifications/size-changed',{height:0}); }
function navigate(name, data, meta) { if (shown) history.push({name:shown,data:shownData,available:[...available]}); updateAvailable(meta); draw(name,data); }
async function openRecord(type, id) { const token = selection; const result = await read([type === 'story' ? 'stories' : 'references','show',id]); if (token !== selection) return; navigate(type,result.data,result.meta); }
back.append(icon('arrow-left'),document.createTextNode('Back')); back.className = 'btn quiet';
refreshButton.append(icon('refresh-cw')); refreshButton.setAttribute('aria-label','Refresh'); refreshButton.className = 'btn quiet icon-only';
expand.append(icon('maximize-2')); expand.setAttribute('aria-label','Expand'); expand.className = 'btn quiet icon-only';
back.addEventListener('click',() => { const previous = history.pop(); if (previous) { available = new Set(previous.available); draw(previous.name,previous.data); } });
refreshButton.addEventListener('click',() => { const view = views[shown]; if (view && view.refresh) Promise.resolve(view.refresh()).catch(error => { status.textContent = error.message; }); });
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
