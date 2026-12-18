import type { NextRequest } from "next/server";
import { readAmplifyOutputsFile } from "./amplify-outputs-path";
import { verifiedSiteIdentity } from "./mcp/identity";
import { pendingReviewHost, pendingReviewShell, pendingStoryPreview } from "./pending-story-preview";
import { publicSiteOrigin } from "./site-origin";
import { isSharedStack } from "./tenant-keys";

export async function servePendingStoryReview(request: NextRequest, params: { id: string; version: string },
  surface: "publication" | "launch" | "render") {
  const unavailable = (status: number) => new Response(null, { status, headers: {
    "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow",
  } });
  if (isSharedStack()) return unavailable(404);
  let origin: string;
  try { origin = publicSiteOrigin(request); } catch { return unavailable(503); }
  const viewerHost = request.headers.get("x-forwarded-host") ?? request.headers.get("host") ?? request.nextUrl.host;
  const { status, consoleOrigin } = pendingReviewHost(origin, process.env.PAPYRUS_CONSOLE_ORIGIN, viewerHost, surface);
  if (status !== 200) return unavailable(status);
  if (surface === "publication" && consoleOrigin) return pendingReviewShell(request, params, origin, consoleOrigin);

  let idToken: string | undefined;
  return pendingStoryPreview(request, params, {
    origin,
    frameOrigin: surface === "render" ? origin : undefined,
    mintOnly: surface === "launch",
    authorized: async () => {
      const session = await verifiedSiteIdentity(consoleOrigin ?? origin, "", request, "staff");
      idToken = session?.principal.kind === "staff" ? session.principal.idToken : undefined;
      return !!idToken;
    },
    load: async (args) => {
      const endpoint = (readAmplifyOutputsFile()?.data as { url?: string } | undefined)?.url;
      if (!endpoint?.startsWith("https://") || !idToken) throw new Error("No configured editorial endpoint");
      const upstream = await fetch(endpoint, {
        method: "POST", cache: "no-store", redirect: "error",
        headers: { authorization: idToken, "content-type": "application/json" },
        body: JSON.stringify({
          query: "mutation StoryCommand($input: AWSJSON!) { storyCommand(input: $input) }",
          variables: { input: JSON.stringify({ operation: "preview_revision", arguments: args }) },
        }),
      });
      const response = await upstream.json();
      if (!upstream.ok || response.errors?.length || response.data?.storyCommand == null) throw new Error("Preview resolver unavailable");
      const result = response.data.storyCommand;
      return typeof result === "string" ? JSON.parse(result) : result;
    },
  });
}
