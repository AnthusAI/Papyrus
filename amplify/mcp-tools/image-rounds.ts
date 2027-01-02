import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { allowWakeSending } from "../agents/wake-queue";

/** The switch and names `papyrus images generate` needs on the tools function (`papyrus_content/images/round_wake.py`). */
export const IMAGE_ROUNDS_ENABLED = "PAPYRUS_IMAGE_ROUNDS_ENABLED";
export const IMAGE_KEY_PARAMETERS = "PAPYRUS_IMAGE_KEY_PARAMETERS";

/**
 * Lets the tools function hand a recorded round of pictures to the site's background runner. It adds no resource: the one new permission is `sqs:GetQueueUrl` and `sqs:SendMessage` on this
 * site's own wake queue (the same grant `automation-view` has for Run now), and the function holds no provider key. `keyParameters` names, by provider, the SSM parameter that holds the
 * provider's key; a name is not a secret, and only the runner (whose role already reads these parameters) reads the key. A provider with no entry is refused up front.
 */
export function wireImageRounds(tools: LambdaFunction, brandId: string, keyParameters: Record<string, string>): void {
  allowWakeSending(tools, brandId);
  tools.addEnvironment("PAPYRUS_AGENT_PUBLICATION_ID", brandId);
  tools.addEnvironment(IMAGE_KEY_PARAMETERS, JSON.stringify(keyParameters));
  tools.addEnvironment(IMAGE_ROUNDS_ENABLED, "true");
}
