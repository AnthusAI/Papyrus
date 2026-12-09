export const RENDER_CODE_HASH_FILE: string;
export const CONTENT_ACTIONS_RENDER_INPUTS: { functionDir: string; modules: string[] };
export const RENDER_ENTRY_POINTS: { handlerFunctions: string[]; modules: string[] };
export function renderCodeInputs(
  root: string,
  inputs?: { functionDir: string; modules: string[] },
): { hash: string; requirementsFile: string; modules: string[]; units: string[]; files: string[] };
export function renderCodeHash(root: string, inputs?: { functionDir: string; modules: string[] }): string;
export function renderCodeHashPath(root: string, functionDir?: string): string;
export function renderCodeHashDocument(root: string, inputs?: { functionDir: string; modules: string[] }): string;
