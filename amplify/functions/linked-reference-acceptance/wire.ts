import { Duration } from "aws-cdk-lib";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Architecture, CfnEventSourceMapping, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { pythonLambdaCode } from "../shared/python-bundle";
import { connectToSiteApi } from "../../site-api-access";

/**
 * Linked References are accepted (src/papyrus_content/linked_reference_acceptance.py): a DynamoDB Streams consumer on the SemanticRelation table. Whoever
 * links a pending Reference to a Story, a concept or another Reference (the console, a command, an MCP tool, an import), the Reference is accepted, recorded
 * as `auto:linked`. It calls no model.
 *
 * What it may do, and nothing else: read a Reference and its versions, update a Reference's curation fields, and move the newsroom summary's counts,
 * through its own site's API. A shared stack is not wired: its rows carry a tenant this function does not act for.
 */
export const LINKED_REFERENCE_ACCEPTANCE_API_FIELDS = [
  "Query/fields/getReference",
  "Query/fields/listReferencesByLineageAndVersion",
  "Mutation/fields/updateReference",
  "Mutation/fields/updateNewsroomSummary",
];
export const LINKED_REFERENCE_PREDICATES = ["uses_evidence", "cites", "see_also", "tagged_with", "related_to", "supports", "contradicts", "derived_from"];
const STREAM_READ_ACTIONS = ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:ListStreams"];

/** The SemanticRelation table's stream, with both images (the consumer acts only on an edge that has just become a link). */
function semanticRelationStream(backend: any): string {
  const cfnResources = backend.data.resources.cfnResources;
  const wrapper = cfnResources.amplifyDynamoDbTables?.SemanticRelation;
  if (wrapper !== undefined) {
    wrapper.streamSpecification = { streamViewType: dynamodb.StreamViewType.NEW_AND_OLD_IMAGES };
    return wrapper.resource.getAtt("TableStreamArn").toString();
  }
  const cfnTables = cfnResources.cfnTables ?? {};
  const found =
    cfnTables.SemanticRelation ??
    cfnTables.SemanticRelationTable ??
    Object.entries(cfnTables).find(([key]) => key.toLowerCase().replace(/table$/, "") === "semanticrelation")?.[1];
  if (!found) throw new Error(`Linked-reference acceptance needs the SemanticRelation table. cfnTables=${Object.keys(cfnTables).join(",")}`);
  found.streamSpecification = { streamViewType: dynamodb.StreamViewType.NEW_AND_OLD_IMAGES };
  return found.attrStreamArn;
}

/** Wires the consumer, or nothing when the site's schema leaves out the semantic models or References. */
export function wireLinkedReferenceAcceptance(backend: any): LambdaFunction | undefined {
  if (!backend.data.resources.tables.SemanticRelation || !backend.data.resources.tables.Reference) return undefined;
  const streamArn = semanticRelationStream(backend);
  const stack = backend.createStack("linked-reference-acceptance");
  const consumer = new LambdaFunction(stack, "LinkedReferenceAcceptance", {
    runtime: Runtime.PYTHON_3_12,
    architecture: Architecture.ARM_64,
    handler: "handler.handler",
    timeout: Duration.seconds(60),
    memorySize: 256,
    code: pythonLambdaCode(
      { functionDir: "linked-reference-acceptance", modules: ["papyrus_content"], noDeps: true },
      [
        "bash",
        "-c",
        [
          "set -euo pipefail",
          "mkdir -p /asset-output/papyrus_content",
          "cp amplify/functions/linked-reference-acceptance/handler.py /asset-output/handler.py",
          "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
        ].join(" && "),
      ],
    ),
  });
  connectToSiteApi(consumer, backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string);
  const apiId = backend.data.resources.graphqlApi.apiId as string;
  consumer.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["appsync:GraphQL"],
      resources: LINKED_REFERENCE_ACCEPTANCE_API_FIELDS.map((field) => `arn:aws:appsync:${stack.region}:${stack.account}:apis/${apiId}/types/${field}`),
    }),
  );
  consumer.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: STREAM_READ_ACTIONS, resources: [streamArn] }));
  new CfnEventSourceMapping(stack, "LinkedReferenceAcceptanceStreamMapping", {
    eventSourceArn: streamArn,
    functionName: consumer.functionArn,
    startingPosition: "LATEST",
    batchSize: 25,
    maximumBatchingWindowInSeconds: 2,
    maximumRetryAttempts: 5,
    functionResponseTypes: ["ReportBatchItemFailures"],
    filterCriteria: {
      filters: [
        {
          pattern: JSON.stringify({
            eventName: ["INSERT", "MODIFY"],
            dynamodb: { NewImage: { relationState: { S: ["current"] }, predicate: { S: LINKED_REFERENCE_PREDICATES } } },
          }),
        },
      ],
    },
  });
  return consumer;
}
