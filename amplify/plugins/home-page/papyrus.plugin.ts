import { STORY_MESSAGE_KINDS } from "../../agents/change-feeds";
import { Duration, Stack, type CfnResource } from "aws-cdk-lib";
import { StreamViewType, type CfnTable } from "aws-cdk-lib/aws-dynamodb";
import { Rule, RuleTargetInput, Schedule } from "aws-cdk-lib/aws-events";
import { LambdaFunction as LambdaFunctionTarget } from "aws-cdk-lib/aws-events-targets";
import { Effect, PolicyStatement, Role, ServicePrincipal } from "aws-cdk-lib/aws-iam";
import { CfnEventSourceMapping, type Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { PROJECTION_LOCK_TABLE_NAME, projectionLeaseTableArn } from "../../publication/projection-lease";
import type { PapyrusPlugin, PluginManifest, PluginWiringContext } from "../types";
import { resolveHomePageConfig, type HomePageConfig } from "./config";
import { homePageTrigger } from "./function/resource";

export { resolveHomePageConfig };
export type { HomePageConfig };

export const HOME_PAGE_SNAPSHOT_SCHEDULE_PREFIX = "papyrus-home-page-snapshot-";
/** The interval rule's task: it names neither `incremental` nor a scope, so it reads the whole corpus. The trigger schedules the incremental form itself. */
export const HOME_PAGE_SNAPSHOT_TASK = { projectionTask: { task: "home-page-snapshot" } };
export const HOME_PAGE_STREAM_BATCH_SIZE = 100;
export const HOME_PAGE_STREAM_BATCH_WINDOW_SECONDS = 10;
/** A Message is a person waiting to see their post: its stream hands the trigger a record as soon as it arrives instead of filling a batch. */
export const HOME_PAGE_MESSAGE_STREAM_BATCH_WINDOW_SECONDS = 0;
export const HOME_PAGE_STREAM_RETRY_ATTEMPTS = 2;
const MINUTES_PER_HOUR = 60;

export const homePageManifest: PluginManifest = {
  name: "home-page",
  contract: 1,
  models: [],
  mutations: [],
  guest: { mutations: [] },
  newsroomPanels: [],
  staticAssets: [],
};

/**
 * Lambda event filter for the Reference stream: a record that carries a curation status (an insert or a change) or a REMOVE, which has
 * no new image. The handler then compares the public fields itself, and ignores a Reference that no page can show.
 */
export function homePageStreamFilterPattern(): string {
  return JSON.stringify({
    $or: [{ eventName: ["REMOVE"] }, { dynamodb: { NewImage: { curationStatus: { S: [{ exists: true }] } } } }],
  });
}

/**
 * Lambda event filter for the Message stream: a removal, or a write of a comment (the only Message kind a public thread shows; private notes also reach the newsroom activity feed). The
 * handler compares `status`, `content`, `editedAt` and `deletedAt` when the stream carries the old image.
 */
export function homePageMessageStreamFilterPattern(): string {
  return JSON.stringify({
    $or: [{ eventName: ["REMOVE"] }, { dynamodb: { NewImage: { messageKind: { S: STORY_MESSAGE_KINDS } } } }],
  });
}

type AmplifyTableWrapper = { streamSpecification: { streamViewType: StreamViewType }; resource: CfnResource };
type ReferenceStream = { enable: () => void; streamArn: string };

/**
 * Tables that the Amplify table manager owns (the default for this repository) are a custom resource wrapped in an
 * `AmplifyDynamoDbTableWrapper`; its stream ARN is the resource's `TableStreamArn` attribute. Plain CloudFormation tables are found
 * the way the Message stream finds them, including the search by table name.
 */
function referenceStream(backend: any): ReferenceStream {
  const cfnResources = backend.data.resources.cfnResources;
  const wrapper = (cfnResources.amplifyDynamoDbTables as Record<string, AmplifyTableWrapper> | undefined)?.Reference;
  if (wrapper !== undefined) {
    const resource = wrapper.resource;
    return {
      enable: () => {
        wrapper.streamSpecification = { streamViewType: StreamViewType.NEW_AND_OLD_IMAGES };
      },
      streamArn: resource.getAtt("TableStreamArn").toString(),
    };
  }
  const cfnTables = cfnResources.cfnTables as Record<string, CfnTable>;
  const found =
    cfnTables.Reference ??
    cfnTables.ReferenceTable ??
    Object.entries(cfnTables).find(([key]) => key.toLowerCase().replace(/table$/, "") === "reference")?.[1];
  if (!found) throw new Error(`The home-page plugin needs the Reference table. cfnTables=${Object.keys(cfnTables).join(",")}`);
  return {
    enable: () => {
      found.streamSpecification = { streamViewType: StreamViewType.NEW_AND_OLD_IMAGES };
    },
    streamArn: found.attrStreamArn,
  };
}

/**
 * The Message table's stream. When the console responder (or another feature) already switched a stream on, its ARN is read and the
 * specification is left alone, so there is never a second stream; otherwise the stream is switched on with both images.
 */
function messageStream(backend: any): ReferenceStream {
  const existingArn: string | undefined = backend.data.resources.tables?.Message?.tableStreamArn;
  const cfnResources = backend.data.resources.cfnResources;
  const wrapper = (cfnResources.amplifyDynamoDbTables as Record<string, AmplifyTableWrapper> | undefined)?.Message;
  if (wrapper !== undefined) {
    return {
      enable: () => {
        if (existingArn === undefined) {
          wrapper.streamSpecification = { streamViewType: StreamViewType.NEW_AND_OLD_IMAGES };
        }
      },
      streamArn: existingArn ?? wrapper.resource.getAtt("TableStreamArn").toString(),
    };
  }
  const cfnTables = cfnResources.cfnTables as Record<string, CfnTable>;
  const found =
    cfnTables.Message ??
    cfnTables.MessageTable ??
    Object.entries(cfnTables).find(([key]) => {
      const normalized = key.toLowerCase();
      return normalized.includes("message") && !normalized.includes("thread");
    })?.[1];
  if (!found) throw new Error(`The home-page plugin needs the Message table when homePage.threads is enabled. cfnTables=${Object.keys(cfnTables).join(",")}`);
  return {
    enable: () => {
      if (existingArn === undefined && found.streamSpecification === undefined) {
        found.streamSpecification = { streamViewType: StreamViewType.NEW_AND_OLD_IMAGES };
      }
    },
    streamArn: existingArn ?? found.attrStreamArn,
  };
}

function intervalRate(hours: number): Duration {
  return Number.isInteger(hours) ? Duration.hours(hours) : Duration.minutes(Math.round(hours * MINUTES_PER_HOUR));
}

export const homePagePlugin: PapyrusPlugin<HomePageConfig, { homePageTrigger: typeof homePageTrigger }> = {
  manifest: homePageManifest,
  resolveConfig: resolveHomePageConfig,
  functions: () => ({ homePageTrigger }),
  schemaDefinitions: () => ({}),
  publicSettings: (config) => ({
    contract: homePageManifest.contract,
    debounceSeconds: config.debounceSeconds,
    intervalHours: config.intervalHours,
    purge: config.purge,
  }),
  wire(backend, config, context: PluginWiringContext) {
    if (!context.projectionEnabled) {
      throw new Error("The home-page plugin writes pages through the S3 projection, so the site needs a publication (backend.publication) as well.");
    }
    const trigger = backend.homePageTrigger.resources.lambda as LambdaFunction;
    const contentActions = context.contentActionsLambda;
    const referenceTable = referenceStream(backend);
    referenceTable.enable();
    const streamArn = referenceTable.streamArn;
    const stack = Stack.of(trigger);

    trigger.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:ListStreams"],
        resources: [streamArn],
      }),
    );
    const mappingStack = context.createStack("home-page-trigger") as Stack;
    new CfnEventSourceMapping(mappingStack, "HomePageReferenceStreamMapping", {
      eventSourceArn: streamArn,
      functionName: trigger.functionArn,
      startingPosition: "TRIM_HORIZON",
      batchSize: HOME_PAGE_STREAM_BATCH_SIZE,
      maximumBatchingWindowInSeconds: HOME_PAGE_STREAM_BATCH_WINDOW_SECONDS,
      bisectBatchOnFunctionError: true,
      maximumRetryAttempts: HOME_PAGE_STREAM_RETRY_ATTEMPTS,
      filterCriteria: { filters: [{ pattern: homePageStreamFilterPattern() }] },
    });

    if (config.threads) {
      const messages = messageStream(backend);
      messages.enable();
      trigger.addToRolePolicy(
        new PolicyStatement({
          effect: Effect.ALLOW,
          actions: ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:ListStreams"],
          resources: [messages.streamArn],
        }),
      );
      new CfnEventSourceMapping(mappingStack, "HomePageMessageStreamMapping", {
        eventSourceArn: messages.streamArn,
        functionName: trigger.functionArn,
        startingPosition: "TRIM_HORIZON",
        batchSize: HOME_PAGE_STREAM_BATCH_SIZE,
        maximumBatchingWindowInSeconds: HOME_PAGE_MESSAGE_STREAM_BATCH_WINDOW_SECONDS,
        bisectBatchOnFunctionError: true,
        maximumRetryAttempts: HOME_PAGE_STREAM_RETRY_ATTEMPTS,
        filterCriteria: { filters: [{ pattern: homePageMessageStreamFilterPattern() }] },
      });
    }

    // The debounce item, the set of changed Reference ids, the Message counter and the full-read flag live in the shared projection lock table
    // (partition key `publication`), each under a key of its own. UpdateItem adds to the set and raises the counters.
    trigger.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:UpdateItem"],
        resources: [projectionLeaseTableArn(stack.region, stack.account)],
      }),
    );

    // Trailing-edge debounce, as reader-steering does it: the trigger creates one-off schedules that invoke content-actions as this role.
    const schedulerRole = new Role(stack, "HomePageSnapshotSchedulerRole", {
      assumedBy: new ServicePrincipal("scheduler.amazonaws.com"),
      description: "Lets one-off schedules created by the home-page trigger invoke the home-page snapshot run.",
    });
    contentActions.grantInvoke(schedulerRole);
    trigger.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["scheduler:CreateSchedule"],
        resources: [`arn:${stack.partition}:scheduler:${stack.region}:${stack.account}:schedule/default/${HOME_PAGE_SNAPSHOT_SCHEDULE_PREFIX}*`],
      }),
    );
    trigger.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["iam:PassRole"], resources: [schedulerRole.roleArn] }));
    trigger.addEnvironment("PAPYRUS_HOME_PAGE_SNAPSHOT_FUNCTION_ARN", contentActions.functionArn);
    trigger.addEnvironment("PAPYRUS_HOME_PAGE_SCHEDULER_ROLE_ARN", schedulerRole.roleArn);
    trigger.addEnvironment("PAPYRUS_HOME_PAGE_DEBOUNCE_SECONDS", String(config.debounceSeconds));
    if (config.threads) trigger.addEnvironment("PAPYRUS_HOME_PAGE_THREAD_DEBOUNCE_SECONDS", String(config.threadDebounceSeconds));
    trigger.addEnvironment("PAPYRUS_PROJECTION_LOCK_TABLE", PROJECTION_LOCK_TABLE_NAME);

    if (config.intervalHours !== null) {
      new Rule(context.createStack("home-page-schedule"), "HomePageSnapshotSchedule", {
        description: "Runs the home-page snapshot on an interval, as a safety net for changes the stream missed.",
        schedule: Schedule.rate(intervalRate(config.intervalHours)),
        targets: [
          new LambdaFunctionTarget(contentActions, { event: RuleTargetInput.fromObject(HOME_PAGE_SNAPSHOT_TASK), retryAttempts: 0 }),
        ],
      });
    }
  },
};

