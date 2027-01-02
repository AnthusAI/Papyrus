import { LinkedInCallback } from "../../../../../../components/linkedin-callback";

export const dynamic = "force-dynamic";

/** Where LinkedIn sends the owner back after approving (the redirect URL entered in the LinkedIn developer app). */
export default function LinkedInCallbackPage() {
  return <LinkedInCallback />;
}
