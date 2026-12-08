export const RENDER_CODE_HASH_FILE: string;
export const CONTENT_ACTIONS_RENDER_INPUTS: { functionDir: string; modules: string[] };
export const LAZY_IMPORT_DEPTH: number;
export const RENDER_ENTRY_POINTS: { handlerFunctions: string[]; modules: string[] };
export function parseImports(text: string, moduleName: string, isPackage: boolean): Array<{ module: string; lazy: boolean }>;
export function handlerRenderPath(text: string, entryFunctions?: string[]): { text: string; modules: string[]; functions: string[] };
export function importClosure(root: string, roots: string[], lazyDepth?: number): { modules: string[]; files: string[] };
export function renderCodeInputs(
  root: string,
  inputs?: { functionDir: string; modules: string[] },
): { handlerText: string; handlerFunctions: string[]; requirementsFile: string; modules: string[]; files: string[] };
export function renderCodeHash(root: string, inputs?: { functionDir: string; modules: string[] }): string;
export function renderCodeHashPath(root: string, functionDir?: string): string;
export function renderCodeHashDocument(root: string, inputs?: { functionDir: string; modules: string[] }): string;
