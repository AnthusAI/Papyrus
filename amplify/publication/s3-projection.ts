import { Annotations, Duration, RemovalPolicy, Stack } from "aws-cdk-lib";
import * as acm from "aws-cdk-lib/aws-certificatemanager";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import type { Code } from "aws-cdk-lib/aws-lambda";
import * as origins from "aws-cdk-lib/aws-cloudfront-origins";
import { Effect, Policy, PolicyStatement, ServicePrincipal } from "aws-cdk-lib/aws-iam";
import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { SqsDestination } from "aws-cdk-lib/aws-lambda-destinations";
import * as route53 from "aws-cdk-lib/aws-route53";
import * as route53Targets from "aws-cdk-lib/aws-route53-targets";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as sqs from "aws-cdk-lib/aws-sqs";
import type { Construct } from "constructs";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { assertValidPublicationConfig, type PapyrusPublicationConfig } from "../site-backend-config";
import { addRenditionsFunction, type RenditionsFunction } from "./renditions-function";
import { RENDITIONS_FUNCTION_NAME_ENV, type RenditionsPlan } from "./renditions-settings";
import { compileRedirectFunctionSource, readEdgeConfig, stripFunctionComments } from "./redirect-rules";
import { addInvalidationPathAlarm } from "./invalidation-alarm";
import { frameAncestorOrigins, securityHeaderProps } from "./reader-security-headers";
import { distributionIdFromArn, s3ProjectionEnvironment, s3ProjectionPolicyStatements } from "./s3-projection-settings";

const redirectFunctionSourcePath = resolve(dirname(fileURLToPath(import.meta.url)), "redirect-and-index.js");
const markdownContentTypeSourcePath = resolve(dirname(fileURLToPath(import.meta.url)), "markdown-content-type.js");

export type S3ProjectionPublicationProps = Omit<PapyrusPublicationConfig, "kind"> & { kind?: "s3-projection" };

/**
 * What the backend knows about the site's public host that the publication cannot work out itself. A site behind the shared edge (`edgeDistributionArn`) has no
 * distribution here to name its host, so the backend passes the origin the site declares as its production address (`site.productionUrl`).
 */
export type S3ProjectionPublicOrigin = {
  /** An https origin with no path, for example `https://machines-on-machines.anth.us`. Used only when the site has an `edgeDistributionArn`. */
  sharedEdgeOrigin?: string;
  /** The origins the site's sign-in returns to (its newsroom among them). They may frame the site when the site lists no `headers.frameAncestors` of its own. */
  signInOrigins?: string[];
};

export type S3ProjectionMedia = {
  mediaBucket: s3.IBucket;
  renditions: RenditionsPlan;
  renditionsCode?: Code;
};

export type S3ProjectionPublication = {
  bucket: s3.Bucket;
  redirectFunction: cloudfront.Function;
  /** On a distribution this construct creates: the viewer-response function that shows a Markdown twin in a browser (text/plain) and keeps text/markdown for a client that prefers it. A site with its own edge stack gets the same function from that stack's template. */
  markdownContentTypeFunction?: cloudfront.Function;
  deadLetterQueue: sqs.Queue;
  distribution?: cloudfront.Distribution;
  distributionId?: string;
  renditions?: RenditionsFunction;
  environment: Record<string, string>;
  policyStatements: PolicyStatement[];
};

function createSiteBucket(scope: Construct, retainBucketOnDelete: boolean): s3.Bucket {
  return new s3.Bucket(scope, "SiteBucket", {
    versioned: true,
    blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
    enforceSSL: true,
    encryption: s3.BucketEncryption.S3_MANAGED,
    lifecycleRules: [{ noncurrentVersionExpiration: Duration.days(90) }],
    removalPolicy: retainBucketOnDelete ? RemovalPolicy.RETAIN : RemovalPolicy.DESTROY,
    autoDeleteObjects: !retainBucketOnDelete,
  });
}

export const HOSTED_ZONE_ID_ENVIRONMENT_VARIABLE = "PAPYRUS_ROUTE53_HOSTED_ZONE_ID";

/**
 * The id of the hosted zone `publication.distribution.acm` names: the `hostedZoneId` literal when a (legacy) site still writes one, otherwise the
 * environment variable the app shell sets on the Amplify branches from the deploy environment. No zone is guessed or searched for: with neither,
 * the synth stops and says where the id comes from.
 */
export function resolveAcmHostedZone(
  acmConfig: { hostedZoneId?: string; hostedZoneName: string },
  environment: Record<string, string | undefined> = process.env,
): { hostedZoneId: string; hostedZoneName: string } {
  const hostedZoneId = acmConfig.hostedZoneId?.trim() || environment[HOSTED_ZONE_ID_ENVIRONMENT_VARIABLE]?.trim();
  if (!hostedZoneId) {
    throw new Error(
      `publication.distribution.acm names the hosted zone ${JSON.stringify(acmConfig.hostedZoneName)} but its id is not known: set ${HOSTED_ZONE_ID_ENVIRONMENT_VARIABLE} ` +
        `(the id of that Route 53 zone, from the deploy environment; it is not written in Git). No zone is looked up or assumed.`,
    );
  }
  if (!/^Z[A-Z0-9]+$/.test(hostedZoneId)) {
    throw new Error(`The hosted zone id ${JSON.stringify(hostedZoneId)} for ${acmConfig.hostedZoneName} is not a Route 53 zone id (Z followed by capital letters and digits)`);
  }
  return { hostedZoneId, hostedZoneName: acmConfig.hostedZoneName };
}

function createDnsValidatedCertificate(
  scope: Construct,
  aliases: string[],
  hostedZone: { hostedZoneId: string; hostedZoneName: string },
): acm.ICertificate {
  const zone = route53.HostedZone.fromHostedZoneAttributes(scope, "SiteHostedZone", {
    hostedZoneId: hostedZone.hostedZoneId,
    zoneName: hostedZone.hostedZoneName,
  });
  return new acm.DnsValidatedCertificate(scope, "SiteCertificate", {
    domainName: aliases[0],
    subjectAlternativeNames: aliases.slice(1),
    hostedZone: zone,
    region: "us-east-1",
  });
}

function addAliasRecords(scope: Construct, aliases: string[], zone: { hostedZoneId: string; hostedZoneName: string }, distribution: cloudfront.Distribution): void {
  const hostedZone = route53.HostedZone.fromHostedZoneAttributes(scope, "SiteAliasHostedZone", {
    hostedZoneId: zone.hostedZoneId,
    zoneName: zone.hostedZoneName,
  });
  const target = route53.RecordTarget.fromAlias(new route53Targets.CloudFrontTarget(distribution));
  aliases.forEach((alias, index) => {
    new route53.ARecord(scope, `SiteAliasA${index}`, { zone: hostedZone, recordName: alias, target });
    new route53.AaaaRecord(scope, `SiteAliasAaaa${index}`, { zone: hostedZone, recordName: alias, target });
  });
}

/** Public, read-only machine files that any origin may read in a browser (feeds, llms.txt, Markdown twins). `*.md` matches at any depth, so it covers `/x/index.md`. HTML, `/api`, `/newsroom` and authenticated paths are not listed. */
export const PUBLIC_MACHINE_FILE_PATH_PATTERNS = ["/feed.xml", "/atom.xml", "/llms.txt", "/llms-full.txt", "*.md"] as const;

function createDistribution(
  scope: Construct,
  props: S3ProjectionPublicationProps,
  bucket: s3.Bucket,
  redirectFunction: cloudfront.Function,
  markdownContentTypeFunction: cloudfront.Function,
  publicOrigin: S3ProjectionPublicOrigin,
): cloudfront.Distribution {
  const aliases = props.distribution?.aliases ?? [];
  let certificate: acm.ICertificate | undefined;
  if (aliases.length > 0) {
    certificate = props.distribution?.acm !== undefined
      ? createDnsValidatedCertificate(scope, aliases, resolveAcmHostedZone(props.distribution.acm))
      : acm.Certificate.fromCertificateArn(scope, "SiteCertificate", props.distribution?.certificateArn ?? "");
  }
  // Every page carries the same response headers; the machine-file behaviors below have their own policy (a behavior takes one), with the same headers added.
  const frameOrigins = frameAncestorOrigins(props.headers, publicOrigin.signInOrigins);
  if (frameOrigins.length === 0) {
    Annotations.of(scope).addWarning("No origin is listed to frame this site's pages (publication.headers.frameAncestors, or sign-in return addresses), so the response headers send no frame-ancestors and newsroom previews are unaffected. Name the newsroom origin to send it.");
  }
  const readerSecurityHeaders = new cloudfront.ResponseHeadersPolicy(scope, "ReaderSecurityHeadersPolicy", {
    comment: "Security headers for every reader page",
    ...securityHeaderProps(props.headers, frameOrigins),
  });
  const defaultBehavior: cloudfront.BehaviorOptions = {
    origin: origins.S3BucketOrigin.withOriginAccessControl(bucket),
    viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
    compress: true,
    functionAssociations: [
      { function: redirectFunction, eventType: cloudfront.FunctionEventType.VIEWER_REQUEST },
      { function: markdownContentTypeFunction, eventType: cloudfront.FunctionEventType.VIEWER_RESPONSE },
    ],
    responseHeadersPolicy: readerSecurityHeaders,
  };
  // Any origin may GET or HEAD the public machine files, without credentials. The header is the same for every origin, so no Vary: Origin is needed.
  const machineFilesCors = new cloudfront.ResponseHeadersPolicy(scope, "PublicMachineFilesCorsPolicy", {
    comment: "Public machine files (feeds, llms.txt, Markdown twins) are readable cross-origin: GET and HEAD, any origin, no credentials",
    corsBehavior: {
      accessControlAllowOrigins: ["*"],
      accessControlAllowMethods: ["GET", "HEAD"],
      accessControlAllowHeaders: ["*"],
      accessControlAllowCredentials: false,
      accessControlMaxAge: Duration.days(1),
      originOverride: false,
    },
    ...securityHeaderProps(props.headers, frameOrigins),
  });
  const additionalBehaviors: Record<string, cloudfront.BehaviorOptions> = {};
  for (const pattern of PUBLIC_MACHINE_FILE_PATH_PATTERNS) {
    additionalBehaviors[pattern] = {
      ...defaultBehavior,
      allowedMethods: cloudfront.AllowedMethods.ALLOW_GET_HEAD,
      responseHeadersPolicy: machineFilesCors,
    };
  }
  return new cloudfront.Distribution(scope, "SiteDistribution", {
    defaultRootObject: "index.html",
    httpVersion: cloudfront.HttpVersion.HTTP2_AND_3,
    enableLogging: false,
    domainNames: aliases.length > 0 ? aliases : undefined,
    certificate,
    defaultBehavior,
    additionalBehaviors,
    errorResponses: [
      { httpStatus: 404, responseHttpStatus: 404, responsePagePath: "/404.html" },
      { httpStatus: 403, responseHttpStatus: 404, responsePagePath: "/404.html" },
    ],
  });
}

/** The public host of a site behind the shared edge: the origin the site declares, as a host name. Nothing for a site with no edge distribution or no declared origin. */
function sharedEdgeHostName(props: S3ProjectionPublicationProps, publicOrigin: S3ProjectionPublicOrigin): string | undefined {
  if (props.edgeDistributionArn === undefined || publicOrigin.sharedEdgeOrigin === undefined) return undefined;
  if (!/^https:\/\/[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/.test(publicOrigin.sharedEdgeOrigin)) {
    throw new Error(`site.productionUrl must be an https origin with no path (for example "https://example.org") for a site behind edgeDistributionArn, got ${JSON.stringify(publicOrigin.sharedEdgeOrigin)}`);
  }
  return publicOrigin.sharedEdgeOrigin.slice("https://".length);
}

export function addS3ProjectionPublication(
  scope: Construct,
  props: S3ProjectionPublicationProps,
  media?: S3ProjectionMedia,
  publicOrigin: S3ProjectionPublicOrigin = {},
): S3ProjectionPublication {
  assertValidPublicationConfig({ kind: "s3-projection", ...props });
  const bucket = createSiteBucket(scope, props.retainBucketOnDelete !== false);

  const edgeConfig = readEdgeConfig(props.staticDir);
  const redirectFunction = new cloudfront.Function(scope, "RedirectAndIndexFunction", {
    runtime: cloudfront.FunctionRuntime.JS_2_0,
    code: cloudfront.FunctionCode.fromInline(
      stripFunctionComments(compileRedirectFunctionSource(readFileSync(redirectFunctionSourcePath, "utf8"), edgeConfig.rules, {
        negotiateMarkdown: edgeConfig.negotiateMarkdown,
        directoryTwins: edgeConfig.directoryTwins,
        storyAddressId: edgeConfig.storyAddressId,
        wwwRedirect: props.distribution?.wwwRedirect === true,
      })),
    ),
  });
  const deadLetterQueue = new sqs.Queue(scope, "ProjectionDeadLetterQueue", {
    encryption: sqs.QueueEncryption.SQS_MANAGED,
    retentionPeriod: Duration.days(14),
    enforceSSL: true,
  });

  const createsDistribution = props.distribution?.create === true;
  const markdownContentTypeFunction = createsDistribution
    ? new cloudfront.Function(scope, "MarkdownContentTypeFunction", {
        runtime: cloudfront.FunctionRuntime.JS_2_0,
        code: cloudfront.FunctionCode.fromInline(readFileSync(markdownContentTypeSourcePath, "utf8")),
        comment: "Show a Markdown twin in a browser as text/plain; keep text/markdown for a client that prefers it",
      })
    : undefined;
  const distribution = markdownContentTypeFunction !== undefined
    ? createDistribution(scope, props, bucket, redirectFunction, markdownContentTypeFunction, publicOrigin)
    : undefined;

  if (distribution !== undefined && props.distribution?.dnsRecords === true && props.distribution.acm !== undefined) {
    addAliasRecords(scope, props.distribution.aliases ?? [], resolveAcmHostedZone(props.distribution.acm), distribution);
  }

  let distributionArn: string | undefined;
  if (distribution !== undefined) {
    distributionArn = distribution.distributionArn;
  } else if (props.edgeDistributionArn !== undefined) {
    distributionArn = props.edgeDistributionArn;
    bucket.addToResourcePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        principals: [new ServicePrincipal("cloudfront.amazonaws.com")],
        actions: ["s3:GetObject"],
        resources: [bucket.arnForObjects("*")],
        conditions: { StringEquals: { "aws:SourceArn": props.edgeDistributionArn } },
      }),
    );
  }

  const renditions = media?.renditions.enabled === true
    ? addRenditionsFunction(scope, { siteBucket: bucket, mediaBucket: media.mediaBucket, siteFiles: media.renditions.siteFiles, code: media.renditionsCode })
    : undefined;

  const settingsInput = {
    bucketName: bucket.bucketName,
    bucketArn: bucket.bucketArn,
    deadLetterQueueUrl: deadLetterQueue.queueUrl,
    deadLetterQueueArn: deadLetterQueue.queueArn,
    distributionArn,
    distributionId: distribution?.distributionId,
    publicHostName: distribution !== undefined
      ? (props.distribution?.publicOrigin?.slice("https://".length) ?? props.distribution?.aliases?.[0] ?? distribution.distributionDomainName)
      : sharedEdgeHostName(props, publicOrigin),
    cache: props.cache,
    projector: props.projector,
    staticDir: props.staticDir,
  };
  const invalidatedDistributionId = distribution?.distributionId
    ?? (props.edgeDistributionArn !== undefined ? distributionIdFromArn(props.edgeDistributionArn) : undefined);
  if (invalidatedDistributionId !== undefined) {   // explicit page refreshes purge even when saves do not (PPY-105508), so the path alarm stays
    addInvalidationPathAlarm(scope, "EdgeInvalidationPaths", invalidatedDistributionId);
  }
  return {
    bucket,
    redirectFunction,
    markdownContentTypeFunction,
    deadLetterQueue,
    distribution,
    distributionId: distribution?.distributionId,
    renditions,
    environment: {
      ...s3ProjectionEnvironment(settingsInput),
      ...(renditions !== undefined ? { [RENDITIONS_FUNCTION_NAME_ENV]: renditions.function.functionName } : {}),
    },
    policyStatements: s3ProjectionPolicyStatements(settingsInput).map(
      (statement) => new PolicyStatement({ effect: Effect.ALLOW, actions: statement.actions, resources: statement.resources }),
    ),
  };
}

/**
 * The content-actions function runs a failed or follow-up projection again as an asynchronous
 * invocation of itself: one retry, and an on-failure destination (the dead letter queue) for
 * what still fails. The self-invoke permission is a separate policy on the role so that the
 * function does not depend on a policy that refers to the function.
 */
export function addProjectionRetries(lambda: LambdaFunction, deadLetterQueue: sqs.IQueue): void {
  lambda.configureAsyncInvoke({
    retryAttempts: 1,
    maxEventAge: Duration.hours(1),
    onFailure: new SqsDestination(deadLetterQueue),
  });
  new Policy(Stack.of(lambda), "ContentActionsProjectionSelfInvoke", {
    statements: [new PolicyStatement({ actions: ["lambda:InvokeFunction"], resources: [lambda.functionArn] })],
    roles: [lambda.role!],
  });
}
