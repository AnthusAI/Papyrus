#!/usr/bin/env node
// Prints what the post-deploy render's code hash covers under a Papyrus checkout (default: this one): the hash, the modules, the definitions (`module:name`) and the data files.
// Usage: node scripts/render-code-closure.mjs [checkout-root]
import path from "node:path";
import { fileURLToPath } from "node:url";
import { renderCodeInputs } from "../amplify/functions/shared/render-code-hash.mjs";

const root = path.resolve(process.argv[2] ?? path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
console.log(JSON.stringify(renderCodeInputs(root), null, 2));
