import { CognitoJwtVerifier } from "aws-jwt-verify";
import { fetchAuthSession } from "aws-amplify/auth/server";
import { NextRequest, NextResponse } from "next/server";
import { readAmplifyOutputsFile } from "../amplify-outputs-path";
import { getAmplifyServerRuntime } from "../amplify-server-runtime";
import { resolveNewsroomChatIdentity } from "../newsroom-chat-identity";
import { signedInProspectusSession } from "../prospectus-session";
import { readerSubject } from "../reader-subject";
import type { McpPrincipal } from "./oauth-runtime";

/** The verified person behind this browser request for one identity kind, or null. Used to consent and to manage connections. */
export async function verifiedSiteIdentity(origin: string, secret: string, request: Request, kind: "staff" | "reader"): Promise<{ principal: McpPrincipal; upstream_expiry: number } | null> {
  // Identity comes only from the URL and the cookies. The consent POST has already read its form body, and a Request whose body
  // was read cannot be copied, so never copy the request itself.
  const nextRequest = new NextRequest(request.url, { headers: request.headers });
  if (kind === "reader") {
    if (process.env.PAPYRUS_SITE_ORIGIN !== origin) return null;
    const reader = signedInProspectusSession(nextRequest, secret);
    const subject = readerSubject(reader);
    if (!reader || !subject || reader.accessTokenExpiresAt <= Math.floor(Date.now() / 1000)) return null;
    return { principal: { kind: "reader" as const, siteSubject: subject }, upstream_expiry: reader.accessTokenExpiresAt };
  }
  const response = new NextResponse();
  const { runWithAmplifyServerContext } = getAmplifyServerRuntime();
  const tokens = await runWithAmplifyServerContext({ nextServerContext: { request: nextRequest, response }, operation: async context => {
    try { const session = await fetchAuthSession(context); return { accessToken: session.tokens?.accessToken?.toString(), idToken: session.tokens?.idToken?.toString() }; } catch { return null; }
  } });
  if (tokens?.accessToken && tokens.idToken) {
    const auth = readAmplifyOutputsFile()?.auth as { user_pool_id?: string; user_pool_client_id?: string } | undefined;
    if (!auth?.user_pool_id || !auth.user_pool_client_id) throw new Error("Staff identity configuration unavailable");
    const headers = new Headers(); headers.set("authorization", `Bearer ${tokens.accessToken}`);
    const staff = await resolveNewsroomChatIdentity(new NextRequest(origin, { headers }));
    if (staff) {
      const access = await CognitoJwtVerifier.create({ userPoolId: auth.user_pool_id, clientId: auth.user_pool_client_id, tokenUse: "access" }).verify(tokens.accessToken);
      const id = await CognitoJwtVerifier.create({ userPoolId: auth.user_pool_id, clientId: auth.user_pool_client_id, tokenUse: "id" }).verify(tokens.idToken);
      if (access.sub !== id.sub || access.sub !== staff.subject || typeof id.auth_time !== "number" || access.auth_time !== id.auth_time) throw new Error("Tokens are not from one login");
      const expiry = Math.min(access.exp, id.exp, staff.expiresAt);
      return { principal: { kind: "staff" as const, subject: staff.subject, accessToken: tokens.accessToken, idToken: tokens.idToken, expiresAt: expiry }, upstream_expiry: expiry };
    }
  }
  return null;
}
