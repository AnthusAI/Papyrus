#!/usr/bin/env node
// Prints what the post-deploy render's code hash covers under a Papyrus checkout (default: this one): the modules, the files and the hash.
// Usage: node scripts/render-code-closure.mjs [checkout-root]
import path from "node:path";
import { fileURLToPath } from "node:url";
import { renderCodeHash, renderCodeInputs } from "../amplify/functions/shared/render-code-hash.mjs";

const root = path.resolve(process.argv[2] ?? path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
const found = renderCodeInputs(root);
console.log(JSON.stringify({ hash: renderCodeHash(root), handlerFunctions: found.handlerFunctions, modules: found.modules, files: found.files }, null, 2));
