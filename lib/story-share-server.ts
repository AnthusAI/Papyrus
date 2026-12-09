import { generateServerClientUsingCookies } from "@aws-amplify/adapter-nextjs/api";
import { fetchAuthSession } from "aws-amplify/auth/server";
import { cookies } from "next/headers";
import type { Schema } from "../amplify/data/resource";
import { getAmplifyServerRuntime } from "./amplify-server-runtime";

/** True when the request carries a newsroom session. It only decides whether to ask or to send the visitor to sign in; the function and AppSync decide who may see the page. */
export async function hasNewsroomSession(): Promise<boolean> {
  const { runWithAmplifyServerContext } = getAmplifyServerRuntime();
  try {
    return await runWithAmplifyServerContext({
      nextServerContext: { cookies },
      operation: async (contextSpec) => Boolean((await fetchAuthSession(contextSpec)).tokens?.idToken),
    });
  } catch {
    return false;
  }
}

/** Asks the newsroom's function for a signed-in link's page as the visitor's own session. AppSync checks the editor or admin group; the function checks it again. The token is never logged. */
export async function askRenderStoryShare(token: string): Promise<unknown> {
  const client = generateServerClientUsingCookies<Schema>({ config: getAmplifyServerRuntime().config, cookies, authMode: "userPool" });
  const response = await client.queries.renderStoryShare({ input: JSON.stringify({ token }) });
  if (response.errors && response.errors.length > 0) throw new Error("The newsroom did not answer.");
  return response.data;
}
