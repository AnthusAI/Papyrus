export declare const SYNTH_WAVES: (string | null)[];
export declare function resolveTemplateValue(value: unknown, appId?: string): string;
export declare function amplifyBuildEnvironment(template: unknown, appId?: string): Record<string, string>;
export declare function readSiteBuildEnvironment(options: { cwd: string; appId?: string; run?: unknown }): Record<string, string>;
export declare function synthEnvironment(wave: string | null, environment?: NodeJS.ProcessEnv): NodeJS.ProcessEnv;
export declare function runBackendSynthCommand(options?: { environment?: NodeJS.ProcessEnv; cwd?: string; run?: (wave: string | null, env: NodeJS.ProcessEnv) => number; siteEnvironment?: Record<string, string>; log?: (line: string) => void }): (string | null)[];
