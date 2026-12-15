/**
 * CloudFormation refuses a stack with more than 500 resources. Every Lambda-backed field of the data API lands in
 * Amplify's `FunctionDirectiveStack`, and an unshared field costs six resources there (data source, role, policy, two
 * function configurations, resolver), so adding fields without sharing the Lambda data source broke the deploy of
 * Papyrus 5.33.0 ("[TooManyResourcesInStack] ... FunctionDirectiveStack: 505"). This synthesizes the real backend with
 * every plugin enabled and holds EVERY template in it (the root stack and every nested stack: the data API's function
 * directive stack, one stack per model, per function, auth, storage, agents, ...) under 450 resources, naming the
 * stack and its count when one goes over. `scripts/report-backend-stack-sizes.ts` prints the full table for any config.
 */
import assert from "node:assert/strict";
import { CLOUDFORMATION_STACK_LIMIT, STACK_RESOURCE_BUDGET, measureBackendStacks, stacksOverBudget } from "./backend-stack-sizes";

const computeRoleArn = "arn:aws:iam::123456789012:role/AmplifyComputeRole-abc";
const plugins = [
  {
    name: "newsletter",
    siteId: "example",
    siteOrigin: "https://news.example.com",
    computeRoleArn,
    sendingDomain: "example.com",
    fromAddress: "newsletter@example.com",
    fromName: "Example News",
    theme: { accent: "#aa3300", text: "#111111", background: "#ffffff" },
    lists: [
      { id: "alerts-x", name: "Alerts", description: "Breaking items.", kind: "alert", rule: { sections: ["Security"], tags: ["breaking"] } },
    ],
  },
  { name: "reader-steering", computeRoleArn },
  { name: "signup", forms: ["news"] },
];

async function main() {
  const sizes = await measureBackendStacks({ plugins });

  const overBudget = stacksOverBudget(sizes);
  assert.deepEqual(overBudget, [], overBudget.join("\n"));

  const stack = sizes.find((candidate) => candidate.path.endsWith("/FunctionDirectiveStack"));
  assert.ok(stack, "the data API has a FunctionDirectiveStack");
  const count = (type: string) => stack.types[type] ?? 0;
  const resolvers = count("AWS::AppSync::Resolver");
  const dataSources = count("AWS::AppSync::DataSource");

  assert.ok(resolvers > 60, `expected the Lambda-backed resolvers in the stack, found ${resolvers}`);
  assert.ok(
    dataSources < resolvers / 2,
    `${dataSources} data sources for ${resolvers} resolvers: Lambda fields must share one data source per function. Handle new fields with functionHandler() from amplify/data/function-handler.ts.`,
  );
  console.log(`${sizes.length} templates; largest, with the limit at ${CLOUDFORMATION_STACK_LIMIT} and the budget at ${STACK_RESOURCE_BUDGET}:`);
  for (const size of sizes.slice(0, 8)) console.log(`  ${String(size.resources).padStart(4)}  ${size.path}`);
}

main().then(
  () => console.log("backend stack size tests passed"),
  (error) => {
    console.error(error);
    process.exit(1);
  },
);
