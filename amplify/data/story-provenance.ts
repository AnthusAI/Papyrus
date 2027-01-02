import { a } from "@aws-amplify/backend";

/** Stored on a version or editorial action. Self-reported model identity is separate from the authenticated principal. */
export const storyActorProvenance = a.customType({
  actorKind: a.string().required(),
  executionMode: a.string(),
  agentVendor: a.string(),
  agentProduct: a.string(),
  modelName: a.string(),
  modelVersion: a.string(),
  modelVersionStatus: a.string(),
  actorSub: a.string(),
  onBehalfOfSub: a.string(),
  publicDisplayName: a.string(),
});
