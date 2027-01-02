import { notFound } from "next/navigation";
import { NewsroomStoryPage } from "../../../../components/newsroom-story-page";
import { parseStoryAddress } from "../../../../lib/story-newsroom-address";
import { isSharedStack, tenantIdFromEnvironment, tenantScopedValue } from "../../../../lib/tenant-keys";

export const dynamic = "force-dynamic";

type NewsroomStoryAddressPageProps = { params: Promise<{ address: string[] }> };

/**
 * `/newsroom/stories/<public id>`, with an optional `<language>/` and `versions/<n>/` (lib/story-newsroom-address.ts). The server knows the site's
 * tenant, so it names the claim row to read; the browser reads it with the editor's own sign-in.
 */
export default async function NewsroomStoryAddressPage({ params }: NewsroomStoryAddressPageProps) {
  const { address: segments } = await params;
  const address = parseStoryAddress(segments);
  if (!address) notFound();
  const tenantId = tenantIdFromEnvironment() ?? null;
  const reviewOrigin = isSharedStack() ? undefined : (process.env.PAPYRUS_CONSOLE_ORIGIN ?? process.env.PAPYRUS_SITE_ORIGIN)?.trim();
  return <NewsroomStoryPage reviewOrigin={reviewOrigin} address={address} claimId={tenantScopedValue(tenantId ?? undefined, address.publicId)} tenantId={tenantId} />;
}
