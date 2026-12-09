import { toPublicNewsroomPath } from "../../../../lib/newsroom-base-path";
import { SHARE_TOKEN_PATTERN, parseShareAnswer, shareResponse, signInRedirect, unavailableResponse } from "../../../../lib/story-share-view";
import { askRenderStoryShare, hasNewsroomSession } from "../../../../lib/story-share-server";

export const dynamic = "force-dynamic";

type ShareRouteContext = { params: Promise<{ token: string }> };

/**
 * A signed-in share link: the Story in the website's public layout, labelled DRAFT, for a signed-in editor or admin (docs/story-share-links.md). It sits in the newsroom app behind
 * the normal sign-in; the function checks the editor or admin group again and every unusable link is the same plain page.
 */
export async function GET(_request: Request, context: ShareRouteContext): Promise<Response> {
  const { token } = await context.params;
  if (!SHARE_TOKEN_PATTERN.test(token)) return unavailableResponse();
  try {
    if (!(await hasNewsroomSession())) return signInRedirect(toPublicNewsroomPath(`/newsroom/share/${token}/sign-in`));
    return shareResponse(parseShareAnswer(await askRenderStoryShare(token)));
  } catch {
    return unavailableResponse();
  }
}
