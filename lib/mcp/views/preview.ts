/** The preview view: a Story's saved version drawn in the site's own layout, from the answer to `stories preview show`. The answer holds the article's markup (made by the
 * site's projector, the build that draws the public page), the addresses of the site's stylesheets and the version. The view loads those stylesheets, puts the markup in
 * the page with scripts, event attributes, frames and active addresses removed, and lets a person open the Story's card or ask for the draft again. A new result for the
 * same Story replaces what is shown, so the panel follows the draft as revisions are saved. The resource lists only the site's public origin and the picture preview host
 * as places to load from (apps.ts); it connects nowhere and frames nothing. */
export const viewName = "preview";
export const commands = ["stories preview show", "stories show"] as const;

export const previewScript = String.raw`
views.preview = { draw: drawPreview, refresh: refreshPreview, leave: leavePreview };
const UNSAFE_ELEMENTS = 'script,iframe,frame,frameset,object,embed,base,meta,link,applet,noscript,animate,set,animatemotion,animatetransform';
const ADDRESS_ATTRIBUTES = ['href','src','xlink:href','action','formaction','data','poster','background','ping'];
let previewSheets = [], previewBodyClasses = [], previewState = null;
function activeAddress(value) { const bare = String(value).replace(/[\u0000- \u007f-\u009f]/g,'').toLowerCase(); return /^(javascript|vbscript|data|blob|file):/.test(bare) && !/^data:image\/(png|jpe?g|gif|webp|avif);/.test(bare); }
function onSite(value, origin) { try { return new URL(value, origin).href; } catch (error) { return null; } }
function safeMarkup(markup, origin) {
  const parsed = new DOMParser().parseFromString('<!doctype html><body>' + markup, 'text/html');
  parsed.querySelectorAll(UNSAFE_ELEMENTS).forEach(node => node.remove());
  for (const node of parsed.body.querySelectorAll('*')) {
    for (const attribute of [...node.attributes]) {
      const name = attribute.name.toLowerCase();
      if (name.startsWith('on') || name === 'srcdoc') { node.removeAttribute(attribute.name); continue; }
      if (ADDRESS_ATTRIBUTES.includes(name) && activeAddress(attribute.value)) { node.removeAttribute(attribute.name); continue; }
      if (name === 'src' || name === 'poster') { const absolute = onSite(attribute.value, origin); if (absolute) node.setAttribute(attribute.name, absolute); }
      if (name === 'srcset') node.setAttribute('srcset', attribute.value.split(',').map(part => { const [address, ...rest] = part.trim().split(/\s+/); return [onSite(address, origin) || address, ...rest].join(' '); }).join(', '));
    }
  }
  return [...parsed.body.childNodes].map(node => document.importNode(node, true));
}
function loadSiteStyles(preview) {
  const wanted = (Array.isArray(preview.stylesheets) ? preview.stylesheets : []).filter(address => { try { return new URL(address).origin === new URL(preview.origin).origin; } catch (error) { return false; } });
  if (previewSheets.join('\n') !== wanted.join('\n')) {
    unloadSiteStyles();
    for (const address of wanted) { const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = address; link.dataset.preview = 'true'; document.head.append(link); previewSheets.push(address); }
  }
  const classes = String(preview.bodyClass || '').split(/\s+/).filter(name => name && !document.body.classList.contains(name));
  previewBodyClasses.forEach(name => document.body.classList.remove(name));
  classes.forEach(name => document.body.classList.add(name)); previewBodyClasses = classes;
}
function unloadSiteStyles() { document.querySelectorAll('link[data-preview]').forEach(link => link.remove()); previewSheets = []; previewBodyClasses.forEach(name => document.body.classList.remove(name)); previewBodyClasses = []; }
function leavePreview() { unloadSiteStyles(); }
function previewSource() {
  const input = lastInput || {};
  if (Array.isArray(input.argv)) return input.argv;
  if (typeof input.command === 'string' && input.command.trim()) return input.command.trim().split(/\s+/);
  return null;
}
function drawPreview(data) {
  const preview = data && data.preview;
  if (!preview || typeof preview.markup !== 'string') throw new Error('Preview unavailable');
  const state = {source: previewSource() || ['stories','preview','show',preview.lineageId], lineageId: preview.lineageId};
  shownData = data; current = null; title.textContent = preview.title || 'Draft preview';
  const bar = row(details,'chips');
  chip('Version ' + preview.versionNumber,'pen-line','stage',bar);
  if (preview.versionState === 'draft') chip('Not published','clock','plain',bar);
  if (preview.lineageId && available.has('stories show')) button('Story card',() => openRecord('story',preview.lineageId).catch(error => { status.textContent = error.message; }),bar,{kind:'quiet',icon:'arrow-right'});
  loadSiteStyles(preview);
  const article = document.createElement('article'); article.className = 'draft-article'; article.dataset.version = String(preview.versionNumber); details.append(article);
  article.append(...safeMarkup(preview.markup, preview.origin));
  article.addEventListener('click',event => { const anchor = event.target.closest && event.target.closest('a[href]'); if (!anchor) return; event.preventDefault(); const address = onSite(anchor.getAttribute('href'), preview.origin); if (address && /^https?:/.test(address)) request('ui/open-link',{url:address}).catch(() => {}); });
  previewState = state;
}
async function refreshPreview() {
  const source = previewState ? previewState.source : null;
  if (!source) throw new Error('Run the command again to see the current draft.');
  const result = await read(source);
  updateAvailable(result.meta);
  draw('preview',result.data,true);
}
`;
