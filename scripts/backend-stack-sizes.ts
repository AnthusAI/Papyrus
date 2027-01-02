/**
 * Synthesizes the real site backend in this process and counts the resources of every CloudFormation template in it:
 * the root stack and each nested stack (the data API's `FunctionDirectiveStack`, one stack per model, one per
 * function, auth, storage, agents, ...). CloudFormation fails any single template over 500 resources.
 *
 * Amplify allows one backend per process, so call `measureBackendStacks` once per process. Shared by
 * `test-function-directive-stack.ts` (the guard) and `report-backend-stack-sizes.ts` (the table).
 */
process.env.AWS_BRANCH ??= "main";
process.env.AWS_APP_ID ??= "dtestapp0001";
process.env.PAPYRUS_SITE_ID ??= "dtestsite";
process.env.CDK_CONTEXT_JSON ??= JSON.stringify({
  "aws:cdk:bundling-stacks": [],
  "amplify-backend-namespace": "dtestapp0001",
  "amplify-backend-name": "main",
  "amplify-backend-type": "branch",
});

export const CLOUDFORMATION_STACK_LIMIT = 500;
/** Fail while there is still room to split or consolidate; a template at 450 has 50 resources left. */
export const STACK_RESOURCE_BUDGET = 450;

export type StackSize = { path: string; name: string; resources: number; types: Record<string, number> };

/** Counts for every template, largest first. `backend` is merged into the site's `backend` config. */
export async function measureBackendStacks(backend: Record<string, unknown>, defaultBrand = "p-apyr-us"): Promise<StackSize[]> {
  const { Stack } = await import("aws-cdk-lib");
  const { Template } = await import("aws-cdk-lib/assertions");
  const { defineSiteBackend } = await import("../amplify/site-backend");

  const site = defineSiteBackend({ defaultBrand, backend: { productionAppId: "dtestprod", ...backend } } as never);
  const root = (site as any).data.resources.graphqlApi.node.root;
  const stacks = root.node.findAll().filter((construct: unknown) => Stack.isStack(construct)) as InstanceType<typeof Stack>[];

  const sizes: StackSize[] = [];
  for (const stack of stacks) {
    const resources = Object.values(Template.fromStack(stack).toJSON().Resources ?? {}) as { Type: string }[];
    const types: Record<string, number> = {};
    for (const resource of resources) types[resource.Type] = (types[resource.Type] ?? 0) + 1;
    sizes.push({ path: stack.node.path, name: stack.node.path.split("/").slice(-1)[0], resources: resources.length, types });
  }
  return sizes.sort((a, b) => b.resources - a.resources);
}

/** One message per template over the budget, naming the stack and its count; empty when every stack is within it. */
export function stacksOverBudget(sizes: StackSize[], budget = STACK_RESOURCE_BUDGET): string[] {
  return sizes
    .filter((size) => size.resources >= budget)
    .map(
      (size) =>
        `${size.path} has ${size.resources} resources; keep every stack under ${budget} (CloudFormation fails at ${CLOUDFORMATION_STACK_LIMIT}, error TooManyResourcesInStack). ` +
        `Largest types: ${Object.entries(size.types).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([type, count]) => `${type} x${count}`).join(", ")}. See docs/site-hosting.md, "Data API Lambda resolvers and the 500-resource stack limit".`,
    );
}
