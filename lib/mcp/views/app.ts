import { bridgeScript } from "./bridge";
import { recordScript } from "./record";
import { reviewAnswerScript } from "./review-answer";
import { storyScript } from "./story";
import { referenceScript } from "./reference";
import { queueScript } from "./queue";

const styles = `
:root{color-scheme:light dark;font:15px system-ui,sans-serif}body{margin:0;padding:16px}main{max-width:48rem}body.wide main{max-width:64rem}header{display:flex;align-items:center;gap:.5rem;flex-wrap:wrap}header h1{flex:1;min-width:8rem}
h1{font-size:1.25rem;margin:.2em 0}h2{font-size:1rem}button,input,textarea{font:inherit}button{margin:.25rem .4rem .25rem 0;padding:.4rem .7rem}dl{display:grid;grid-template-columns:minmax(8rem,auto) 1fr;gap:.4rem}dt{font-weight:600}dd{margin:0;overflow-wrap:anywhere}
pre{white-space:pre-wrap;overflow-wrap:anywhere}label{display:block;margin:.5rem 0}textarea{display:block;width:100%;max-width:32rem;box-sizing:border-box}#status{min-height:1.5em}
#queue ul{list-style:none;margin:0;padding:0}#queue li{padding:.6rem 0;border-top:1px solid color-mix(in srgb,currentColor 20%,transparent)}#queue li p{margin:.2rem 0;opacity:.8}
body.compact{padding:8px}body.compact dl{grid-template-columns:1fr}body.compact main{max-width:none}body.compact button{margin:.2rem .3rem .2rem 0;padding:.35rem .55rem}body.compact textarea{max-width:none}
`;

const markup = `<main id="app" hidden><header><button id="back" hidden>Back</button><h1 id="title"></h1><button id="expand" hidden>Expand</button></header><p id="status" role="status" aria-live="polite"></p><section id="details" aria-label="Details"></section><section id="actions" aria-label="Actions"></section><section id="extra" aria-label="Additional information"></section><section id="queue" aria-label="Queue"></section></main>`;

const script = [bridgeScript, reviewAnswerScript, recordScript, storyScript, referenceScript, queueScript].join("\n");

/** The app, one HTML page served as `ui://papyrus/app`: the bridge, then each view registers itself by name. It is a string in a module so the route bundles it with no file read. */
export const appHtml = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>${styles}</style></head><body>${markup}<script>
(() => {
${script}
})();
</script></body></html>`;
