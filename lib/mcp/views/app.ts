import { bridgeScript } from "./bridge";
import { recordScript } from "./record";
import { reviewAnswerScript } from "./review-answer";
import { storyScript } from "./story";
import { referenceScript } from "./reference";
import { queueScript } from "./queue";
import { previewScript } from "./preview";
import { uploadScript } from "./upload";

const styles = `
:root{color-scheme:light dark;
--bg:var(--color-background-primary,light-dark(#ffffff,#262624));--bg2:var(--color-background-secondary,light-dark(#f5f4ee,#30302e));--bg3:var(--color-background-tertiary,light-dark(#ece9df,#3a3a37));
--fg:var(--color-text-primary,light-dark(#1f1e1d,#faf9f5));--fg2:var(--color-text-secondary,light-dark(#5e5d59,#c2c0b6));--line:var(--color-border-secondary,light-dark(#e4e1d6,#43423e));--line2:var(--color-border-primary,light-dark(#cfcbbd,#5a5954));
--ink:var(--color-background-inverse,light-dark(#1f1e1d,#faf9f5));--onink:var(--color-text-inverse,light-dark(#faf9f5,#1f1e1d));--danger:var(--color-text-danger,light-dark(#b3261e,#f2958f));--good:var(--color-text-success,light-dark(#2d6a3e,#8fd4a2));--warn:var(--color-text-warning,light-dark(#8a5a00,#f0c36d));
--ring:var(--color-ring-primary,light-dark(#2f6fe4,#7aa7ff));--radius:var(--border-radius-md,8px);--radius-lg:var(--border-radius-lg,12px);--radius-full:var(--border-radius-full,999px);
--font:var(--font-sans,system-ui,-apple-system,"Segoe UI",sans-serif);--size:var(--font-text-md-size,14px);--size-sm:var(--font-text-sm-size,12.5px);--size-h:var(--font-heading-md-size,16px)}
[hidden]{display:none !important}:not(.draft-article *){box-sizing:border-box}body{margin:0;padding:12px 16px;background:var(--bg);color:var(--fg);font:var(--size)/1.45 var(--font)}main{max-width:44rem;margin:0 auto}body.wide main{max-width:60rem}
#app>header{display:flex;align-items:center;gap:8px;min-height:32px;margin-bottom:4px}#app>header h1{flex:1;min-width:0;margin:0;font-size:var(--size-h);font-weight:600;overflow-wrap:anywhere}
.icon{display:inline-flex;flex:none;line-height:0}.icon svg{display:block}
.btn{display:inline-flex;align-items:center;gap:6px;font:inherit;font-size:var(--size);padding:5px 12px;border-radius:var(--radius);border:1px solid var(--line2);background:var(--bg);color:var(--fg);cursor:pointer;line-height:1.3}
.btn:hover{background:var(--bg2)}.btn:focus-visible,a:focus-visible,textarea:focus-visible{outline:2px solid var(--ring);outline-offset:1px}
.btn.primary{background:var(--ink);color:var(--onink);border-color:var(--ink)}.btn.primary:hover{opacity:.9;background:var(--ink)}
.btn.danger{color:var(--danger)}.btn.quiet{border-color:transparent;background:transparent;color:var(--fg2)}.btn.quiet:hover{background:var(--bg2);color:var(--fg)}
.btn.icon-only{padding:6px}.btn.star{padding:4px;border-color:transparent;background:transparent;color:var(--fg2)}.btn.star.on,.btn.star:hover{color:var(--warn)}.buttons .btn.quiet:first-child{padding-left:0}
.stars{display:flex;align-items:center;gap:2px;margin:8px 0}.stars .label{color:var(--fg2);margin-right:6px}
.line{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px}.buttons{margin-top:8px}.chips{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 8px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:2px 9px;border-radius:var(--radius-full);background:var(--bg2);border:1px solid var(--line);font-size:var(--size-sm);color:var(--fg2)}.chip.good{color:var(--good)}.chip.stage{color:var(--fg)}
.meta{display:flex;flex-wrap:wrap;gap:2px 14px;color:var(--fg2);font-size:var(--size-sm);margin-top:2px}.fact{display:inline-flex;align-items:center;gap:5px;min-width:0}.fact.good{color:var(--good);margin-top:6px}.fact span:not(.icon){overflow-wrap:anywhere}
.summary{margin:4px 0 8px;overflow-wrap:anywhere}.link{color:var(--fg);text-decoration:underline;text-underline-offset:2px;text-decoration-color:var(--line2);overflow-wrap:anywhere}.link:hover{text-decoration-color:currentColor}
.block{margin-top:14px}.heading{display:flex;align-items:baseline;gap:8px;padding-bottom:4px;border-bottom:1px solid var(--line)}.heading h2{margin:0;font-size:var(--size);font-weight:600}.count{color:var(--fg2);font-size:var(--size-sm)}
.item{padding:10px 0;border-bottom:1px solid var(--line)}.item:last-child{border-bottom:0}.item strong{display:block;font-weight:600;overflow-wrap:anywhere}.empty{color:var(--fg2);margin:8px 0 0}
.notebox{margin-top:8px}.note,textarea{display:block;width:100%;font:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--line2);border-radius:var(--radius);padding:8px 10px;resize:vertical;margin-top:8px}
dl:not(.draft-article *){display:grid;grid-template-columns:minmax(6rem,auto) 1fr;gap:4px 12px;margin:8px 0;font-size:var(--size-sm)}dt:not(.draft-article *){color:var(--fg2)}dd:not(.draft-article *){margin:0;overflow-wrap:anywhere}pre:not(.draft-article *){white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg2);padding:8px 10px;border-radius:var(--radius);font-size:var(--size-sm)}
#status{min-height:1.4em;margin:4px 0;color:var(--fg2);font-size:var(--size-sm)}#extra h2{font-size:var(--size);margin:14px 0 4px}
input[type=text],input[type=url]{display:block;width:100%;font:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--line2);border-radius:var(--radius);padding:6px 10px}input:focus-visible{outline:2px solid var(--ring);outline-offset:1px}
.drop{display:flex;flex-direction:column;align-items:center;gap:8px;margin-top:10px;padding:20px 14px;text-align:center;border:1.5px dashed var(--line2);border-radius:var(--radius-lg);background:var(--bg2);color:var(--fg2);overflow-wrap:anywhere}.drop.over{border-color:var(--ring);background:var(--bg3);color:var(--fg)}.drop strong{color:var(--fg)}
.check{display:flex;align-items:center;gap:8px;margin-top:12px}.check input{accent-color:var(--ink);width:16px;height:16px;margin:0}.field{display:block;margin-top:10px}.field .label{display:block;margin-bottom:3px;color:var(--fg2);font-size:var(--size-sm)}
.steps{list-style:none;margin:12px 0 6px;padding:0;display:grid;gap:8px}.steps li{display:flex;align-items:center;gap:8px;color:var(--fg2)}.steps li.active{color:var(--fg)}.steps li.done{color:var(--good)}.steps li.failed{color:var(--danger)}
progress{display:block;width:100%;height:6px;accent-color:var(--ink)}.alert{display:flex;align-items:flex-start;gap:8px;margin-top:10px;color:var(--danger)}.alert .icon{margin-top:2px}
.spin svg{animation:spin 1s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}@media (prefers-reduced-motion:reduce){.spin svg{animation:none}}
body.compact{padding:8px 10px}body.compact main{max-width:none}body.compact .btn{padding:5px 10px}body.compact dl:not(.draft-article *){grid-template-columns:1fr}body.compact .meta{flex-direction:column}
.draft-article{margin-top:8px;overflow-wrap:anywhere}.draft-article img,.draft-article video{max-width:100%;height:auto}.draft-article article{padding-top:0}body.previewing{padding:0}body.previewing main{max-width:none}body.previewing #app>header,body.previewing #status,body.previewing .chips{padding-left:16px;padding-right:16px}body.previewing #app>header{padding-top:8px}.draft-site{background:transparent;margin:0;padding:0;max-width:none;min-height:0}
`;

const markup = `<main id="app" hidden><header><button id="back" hidden></button><h1 id="title"></h1><button id="refresh" hidden></button><button id="expand" hidden></button></header><p id="status" role="status" aria-live="polite"></p><section id="details" aria-label="Details"></section><section id="actions" aria-label="Actions"></section><section id="extra" aria-label="Additional information"></section><section id="queue" aria-label="Queue"></section></main>`;

const script = [bridgeScript, reviewAnswerScript, recordScript, storyScript, referenceScript, queueScript, uploadScript, previewScript].join("\n");

/** The app, one HTML page served as `ui://papyrus/app`: the bridge, then each view registers itself by name. It is a string in a module so the route bundles it with no file read. */
export const appHtml = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>${styles}</style></head><body>${markup}<script>
(() => {
${script}
})();
</script></body></html>`;
