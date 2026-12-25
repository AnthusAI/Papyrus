/**
 * What the backend tells the site's deploy step about agent runs, in `amplify_outputs.json`: which site this backend is and the NAMES of the SSM parameters that hold its
 * model keys. `papyrus procedures sync-schedules` puts them in the site's record (`/papyrus/sites/<site>/runtime`, src/papyrus_content/site_runtime_record.py), the only place
 * the shared procedure runner takes them from. A name is not a secret; no key is read or written here.
 */
export const AGENT_RUNTIME_OUTPUT = "agentRuntime";

export type AgentRuntimeOutput = { site: string; openaiKeyParameter?: string; providerKeyParameters: Record<string, string> };

export function agentRuntimeOutput(brandId: string, openaiKeyParameter: string | undefined, providerKeyParameters: Record<string, string>): AgentRuntimeOutput {
  return { site: brandId, ...(openaiKeyParameter === undefined ? {} : { openaiKeyParameter }), providerKeyParameters };
}
