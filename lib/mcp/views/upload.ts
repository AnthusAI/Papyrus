/** The upload view: a person adds a picture to a Story or Reference without leaving the conversation (PPY-c08b0b). A drop zone and a file chooser, the credit, then four steps,
 * each one a command the grammar has or the one request the app may make: `images uploads create` (the file's SHA-256, taken here with `crypto.subtle`, answers a slot of one key,
 * one type and one length), a `PUT` of the bytes to the slot's address on the site's storage host (the only network request the app makes; the app's `connectDomains` allows only
 * that host), and `images candidates create --upload`. The candidate id goes to the agent with `ui/update-model-context`, so it can run `images apply`. The view holds no
 * credential: the address is the site's own signature.
 *
 * Capability detection, not a fallback: a host that does not apply `connectDomains`, or that has no `crypto.subtle`, cannot take the upload; the view says so and gives the command
 * to run on the command line (`images candidates create --file`). It never tries another route.
 *
 * The result that opens it carries `{upload: {story | reference, imageType, purpose?}}`. No verb names this view yet (the command that opens it, `files request`, is the open
 * design of PPY-c08b0b), so `features_backend/steps/mcp_views_steps.py` lists it as waiting for its verb. */
export const viewName = "upload";
export const commands = ["images uploads create", "images candidates create"] as const;

export const uploadScript = String.raw`
const PICTURE_TYPES = ['image/png','image/jpeg','image/gif','image/webp','image/avif','image/svg+xml'];
const PICTURE_LIMIT = 10 * 1024 * 1024;
let storageRefused = false;
document.addEventListener('securitypolicyviolation', event => { if (String(event.effectiveDirective || event.violatedDirective).startsWith('connect-src')) storageRefused = true; });
views.upload = { draw: drawUpload };
function uploadMegabytes(bytes) { return (bytes / 1048576).toFixed(bytes < 1048576 ? 2 : 1) + ' MB'; }
function uploadFlags(target) { return target.reference ? ['--reference=' + target.reference] : ['--story=' + target.story]; }
function uploadCommandLine(state) {
  const target = state.target;
  return 'papyrus images candidates create ' + (target.reference ? '--reference ' + target.reference : '--story ' + target.story) + ' --image-type ' + target.imageType + ' --file <path to the picture> ' + (state.ours ? '--ours' : '--credit "<who made it>"');
}
function drawUpload(data) {
  const state = data.uploading ? data : {uploading: true, target: data?.upload || {}, file: null, stage: 'choose', ours: false, credit: '', licence: '', sourceUrl: '', steps: {}, problem: '', candidateId: ''};
  shownData = state; current = null; title.textContent = 'Add a picture';
  const target = state.target;
  if (!(target.story || target.reference) || !target.imageType) { text('p','The request does not say which picture to add. Ask the agent to open the upload again.',details,'empty'); return; }
  if (!(available.has('images uploads create') && available.has('images candidates create'))) { uploadBlocked(state,'This site does not offer picture uploads in the app.'); return; }
  const line = row(details,'meta'); const fact = row(line,'fact'); fact.append(icon('image-plus')); text('span',(target.reference ? 'For a Reference' : 'For a Story') + ', as ' + target.imageType,fact);
  if (target.purpose) text('p',target.purpose,details,'summary');
  if (state.stage === 'blocked') { uploadBlocked(state,state.problem); return; }
  if (state.stage === 'done') { uploadDone(state); return; }
  if (state.stage === 'working') { uploadSteps(state); return; }
  uploadChoose(state);
}
function uploadBlocked(state, reason) {
  const alert = row(details,'alert'); alert.setAttribute('role','alert'); alert.append(icon('circle-alert')); text('span',reason,alert);
  text('p','Add the picture on the command line instead. Run this where the file is:',details,'summary');
  const pre = document.createElement('pre'); pre.textContent = uploadCommandLine(state); details.append(pre);
  status.textContent = '';
}
function uploadChoose(state) {
  const input = document.createElement('input'); input.type = 'file'; input.accept = PICTURE_TYPES.join(','); input.setAttribute('aria-label','Choose a picture'); input.hidden = true;
  const pick = file => {
    if (file && !PICTURE_TYPES.includes(file.type)) { state.file = null; status.textContent = 'That file is not a PNG, JPEG, GIF, WebP, AVIF or SVG picture.'; }
    else if (file && file.size > PICTURE_LIMIT) { state.file = null; status.textContent = 'That picture is ' + uploadMegabytes(file.size) + '. The limit is 10 MB.'; }
    else if (file && file.size === 0) { state.file = null; status.textContent = 'That file is empty.'; }
    else { state.file = file; status.textContent = ''; }
    const message = status.textContent; draw('upload',state,true); status.textContent = message;
  };
  input.addEventListener('change',() => pick(input.files[0] || null));
  const zone = document.createElement('div'); zone.className = 'drop'; details.append(zone, input);
  zone.addEventListener('dragover',event => { event.preventDefault(); zone.classList.add('over'); });
  zone.addEventListener('dragleave',() => zone.classList.remove('over'));
  zone.addEventListener('drop',event => { event.preventDefault(); zone.classList.remove('over'); pick(event.dataTransfer?.files[0] || null); });
  if (!state.file) {
    zone.append(icon('image-plus')); text('span','Drop a picture here',zone);
    button('Choose a file',() => input.click(),zone,{icon:'upload'});
    text('span','PNG, JPEG, GIF, WebP, AVIF or SVG, up to 10 MB',zone,'count');
    return;
  }
  zone.append(icon('file-image')); text('strong',state.file.name,zone); text('span',uploadMegabytes(state.file.size),zone,'count');
  button('Choose another',() => input.click(),zone,{kind:'quiet',icon:'upload'});
  const form = document.createElement('div'); actions.append(form);
  const ours = document.createElement('label'); ours.className = 'check'; const box = document.createElement('input'); box.type = 'checkbox'; box.checked = state.ours; ours.append(box,document.createTextNode('This picture is ours')); form.append(ours);
  const fields = document.createElement('div'); form.append(fields); fields.hidden = state.ours;
  box.addEventListener('change',() => { state.ours = box.checked; fields.hidden = state.ours; });
  const field = (label, key, kind) => { const wrap = document.createElement('label'); wrap.className = 'field'; text('span',label,wrap,'label'); const entry = document.createElement('input'); entry.type = kind || 'text'; entry.value = state[key]; entry.addEventListener('input',() => { state[key] = entry.value; }); wrap.append(entry); fields.append(wrap); return entry; };
  field('Credit (who made it)','credit'); field('Licence (optional)','licence'); field('Source address (optional)','sourceUrl','url');
  const bar = row(actions,'line buttons');
  button('Upload picture',() => runUpload(state),bar,{kind:'primary',icon:'upload'});
}
const UPLOAD_STEPS = [['hash','Reading the picture'],['slot','Asking the site for an upload address'],['send','Sending the picture to storage'],['add','Adding it as a candidate']];
function uploadSteps(state) {
  const list = document.createElement('ol'); list.className = 'steps'; list.setAttribute('aria-label','Upload progress'); details.append(list);
  for (const [key,label] of UPLOAD_STEPS) {
    const item = document.createElement('li'); const stage = state.steps[key] || 'waiting'; item.className = stage;
    const mark = icon(stage === 'done' ? 'circle-check' : stage === 'failed' ? 'circle-alert' : stage === 'active' ? 'loader-circle' : 'clock'); if (stage === 'active') mark.classList.add('spin');
    item.append(mark); text('span',label,item); list.append(item);
  }
  if (state.steps.send === 'active') { const bar = document.createElement('progress'); bar.setAttribute('aria-label','Sending the picture'); details.append(bar); }
}
function uploadDone(state) {
  const fact = row(details,'fact good'); fact.append(icon('circle-check')); text('span','Uploaded. The picture is a private candidate, not yet on any page, and the agent has its id.',fact);
  const list = document.createElement('dl'); text('dt','Candidate',list); text('dd',state.candidateId,list); details.append(list);
  const bar = row(actions,'line buttons'); button('Add another picture',() => { state.file = null; state.stage = 'choose'; state.steps = {}; state.candidateId = ''; draw('upload',state,true); },bar,{kind:'quiet',icon:'image-plus'});
}
function uploadStep(state, key, value) { state.steps[key] = value; if (shownData === state) draw('upload',state,true); }
async function runUpload(state) {
  const file = state.file;
  if (!state.ours && !state.credit.trim()) { status.textContent = 'Say who made the picture, or tick that it is ours.'; return; }
  if (busy) { status.textContent = 'Still working on the last change. Try again in a moment.'; return; }
  busy = true; storageRefused = false; state.stage = 'working'; state.steps = {}; status.textContent = ''; const token = selection;
  const stop = (key, message) => { state.stage = 'choose'; state.steps[key] = 'failed'; if (shownData === state) draw('upload',state,true); status.textContent = message; };
  const unable = reason => { state.stage = 'blocked'; state.problem = reason; if (shownData === state) draw('upload',state,true); };
  try {
    uploadStep(state,'hash','active');
    if (!(window.crypto && crypto.subtle)) return unable('This host does not let the app read the picture.');
    const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer()))).map(byte => byte.toString(16).padStart(2,'0')).join('');
    state.steps.hash = 'done'; uploadStep(state,'slot','active');
    let slot;
    try { slot = (await write(['images','uploads','create',...uploadFlags(state.target),'--filename=' + file.name,'--media-type=' + file.type,'--bytes=' + file.size,'--sha256=' + hash,'--image-type=' + state.target.imageType])).data; } catch (error) { return stop('slot',error.message); }
    if (!slot || typeof slot.uploadId !== 'string' || typeof slot.uploadUrl !== 'string' || !slot.requiredHeaders || typeof slot.requiredHeaders !== 'object') return stop('slot','The site answered without an upload address.');
    if (!/^https:\/\//.test(slot.uploadUrl)) return stop('slot','The site gave an upload address that is not secure, so nothing was sent.');
    state.steps.slot = 'done'; uploadStep(state,'send','active');
    let sent;
    try { sent = await fetch(slot.uploadUrl,{method:'PUT',headers:slot.requiredHeaders,body:state.file}); } catch (error) {
      await new Promise(done => setTimeout(done,50));
      return unable(storageRefused ? 'This host did not let the app reach the site’s storage.' : 'The app could not reach the site’s storage from this host.');
    }
    if (!sent.ok) return stop('send','The site’s storage refused the picture (status ' + sent.status + '). The address may have run out; try again.');
    state.steps.send = 'done'; uploadStep(state,'add','active');
    const flags = [...uploadFlags(state.target),'--image-type=' + state.target.imageType,'--upload=' + slot.uploadId,...(state.ours ? ['--ours'] : ['--credit=' + state.credit.trim(),...(state.licence.trim() ? ['--licence=' + state.licence.trim()] : []),...(state.sourceUrl.trim() ? ['--source-url=' + state.sourceUrl.trim()] : [])])];
    let made;
    try { made = (await write(['images','candidates','create',...flags])).data; } catch (error) { return stop('add',error.message); }
    const candidateId = made && (made.candidateId || made.candidate?.id);
    if (typeof candidateId !== 'string') return stop('add','The site recorded the picture but did not give its id. Ask the agent to list the candidates.');
    state.steps.add = 'done'; state.stage = 'done'; state.candidateId = candidateId;
    tellAgent('A picture was uploaded as candidate ' + candidateId + '. It is private until applied.',{candidateId,uploadId:slot.uploadId,imageType:state.target.imageType,...(state.target.reference ? {reference:state.target.reference} : {story:state.target.story})});
    if (token === selection) { status.textContent = ''; draw('upload',state,true); }
  } catch (error) { stop('hash',error.message); }
  finally { busy = false; }
}
`;
