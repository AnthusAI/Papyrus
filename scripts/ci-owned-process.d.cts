export function runOwned(file: string, args: string[], options: {
  cwd?: string;
  env?: NodeJS.ProcessEnv;
  deadline: number;
  signal?: AbortSignal;
  maxBuffer?: number;
  grace?: number;
}): Promise<{ stdout: string; stderr: string }>;

export function runSiblings(tasks: Array<(signal: AbortSignal) => Promise<unknown>>, signal?: AbortSignal): Promise<void>;
