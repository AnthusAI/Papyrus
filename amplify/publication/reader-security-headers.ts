import { Duration } from "aws-cdk-lib";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";

/**
 * Response headers every reader page and machine file of a site carries (publication.headers in the site's backend definition).
 * `frameAncestors` are the extra origins that may draw the site in a frame (the newsroom draws reader pages for previews);
 * `contentPolicySources` are extra hosts the content policy allows; `contentPolicy` is `report-only` (default: the browser reports, nothing is blocked) or `enforce`.
 */
export type PapyrusPublicationHeadersConfig = {
  frameAncestors?: string[];
  contentPolicySources?: string[];
  contentPolicy?: "report-only" | "enforce";
};

const HTTPS_ORIGIN = /^https:\/\/[a-z0-9*]([a-z0-9.-]*[a-z0-9])?(:\d{1,5})?$/;
const SOURCE_HOST = /^(https:\/\/)?(\*\.)?[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:\d{1,5})?$/;

export function validateHeadersConfig(headers: unknown): string[] {
  if (headers === undefined) return [];
  if (typeof headers !== "object" || headers === null || Array.isArray(headers)) return ["publication.headers must be an object"];
  const config = headers as PapyrusPublicationHeadersConfig;
  const problems: string[] = [];
  if (config.frameAncestors !== undefined
    && (!Array.isArray(config.frameAncestors) || config.frameAncestors.some((origin) => typeof origin !== "string" || !HTTPS_ORIGIN.test(origin)))) {
    problems.push("publication.headers.frameAncestors must be a list of https origins with no path, for example \"https://newsroom.example.org\"");
  }
  if (config.contentPolicySources !== undefined
    && (!Array.isArray(config.contentPolicySources) || config.contentPolicySources.some((host) => typeof host !== "string" || !SOURCE_HOST.test(host)))) {
    problems.push("publication.headers.contentPolicySources must be a list of hosts such as \"https://cdn.example.org\" or \"*.example.org\"");
  }
  if (config.contentPolicy !== undefined && config.contentPolicy !== "report-only" && config.contentPolicy !== "enforce") {
    problems.push('publication.headers.contentPolicy must be "report-only" (the default) or "enforce"');
  }
  return problems;
}

/** What the content policy allows before a site adds to it: the site itself, its images and media, the embedded X posts and the analytics the sites load. */
const BASE_SOURCES: Record<string, string[]> = {
  "default-src": ["'self'"],
  "script-src": ["'self'", "'unsafe-inline'", "https://platform.twitter.com", "https://cdn.syndication.twimg.com", "https://www.googletagmanager.com"],
  "style-src": ["'self'", "'unsafe-inline'", "https://platform.twitter.com"],
  "img-src": ["'self'", "data:", "https:"],
  "media-src": ["'self'", "https:"],
  "font-src": ["'self'", "data:"],
  "connect-src": ["'self'", "https://www.google-analytics.com", "https://region1.google-analytics.com", "https://*.analytics.google.com"],
  // The video frames the projector writes to _config/content-security-policy.txt are youtube-nocookie and vimeo today; a site lists more in contentPolicySources.
  "frame-src": ["https://platform.twitter.com", "https://syndication.twitter.com", "https://www.youtube-nocookie.com", "https://player.vimeo.com"],
  "object-src": ["'none'"],
  "base-uri": ["'self'"],
  "form-action": ["'self'", "https:"],
};

/** The https origins of a list of sign-in return addresses (an address with no parseable https origin, and localhost, are left out). */
export function signInOrigins(urls: readonly string[]): string[] {
  const origins = new Set<string>();
  for (const value of urls) {
    try {
      const parsed = new URL(value);
      if (parsed.protocol === "https:" && parsed.hostname !== "localhost") origins.add(parsed.origin);
    } catch {
      // not an address: nothing to frame
    }
  }
  return [...origins];
}

/** The directives a site's own `contentPolicySources` extend. */
const EXTENDABLE = new Set(["default-src", "script-src", "style-src", "img-src", "media-src", "connect-src", "frame-src"]);

/**
 * The origins that may frame the site: the site's own `headers.frameAncestors` when it lists any, else the https origins of its sign-in return addresses (the
 * newsroom is one of them; localhost is left out). Empty when there is neither: the site then sends no frame-ancestors, so its previews keep working.
 */
export function frameAncestorOrigins(config: PapyrusPublicationHeadersConfig | undefined, signInOrigins: readonly string[] = []): string[] {
  if (config?.frameAncestors !== undefined && config.frameAncestors.length > 0) return [...config.frameAncestors];
  return [...new Set(signInOrigins.filter((origin) => HTTPS_ORIGIN.test(origin)))];
}

export function frameAncestorsDirective(origins: readonly string[]): string | undefined {
  return origins.length === 0 ? undefined : `frame-ancestors 'self' ${origins.join(" ")}`;
}

/** The content policy text, without frame-ancestors (that one is always enforced, see ``readerResponseHeadersPolicyProps``). */
export function contentPolicyText(config: PapyrusPublicationHeadersConfig | undefined): string {
  const extra = config?.contentPolicySources ?? [];
  return Object.entries(BASE_SOURCES)
    .map(([directive, sources]) => {
      const added = EXTENDABLE.has(directive) ? extra : [];
      return `${directive} ${[...sources, ...added].join(" ")}`;
    })
    .join("; ");
}

/**
 * The properties of the response headers policy for the default behavior. The machine-file behaviors take one policy only, so the same security headers are
 * added to that policy (see ``securityHeaderProps``).
 */
export function securityHeaderProps(config: PapyrusPublicationHeadersConfig | undefined, frameOrigins: readonly string[] = []): Pick<cloudfront.ResponseHeadersPolicyProps, "securityHeadersBehavior" | "customHeadersBehavior"> {
  const enforce = config?.contentPolicy === "enforce";
  const frame = frameAncestorsDirective(frameOrigins);
  const enforcedPolicy = enforce ? [contentPolicyText(config), frame].filter((part) => part !== undefined).join("; ") : frame;
  return {
    securityHeadersBehavior: {
      strictTransportSecurity: { accessControlMaxAge: Duration.seconds(31536000), includeSubdomains: false, preload: false, override: true },
      contentTypeOptions: { override: true },
      referrerPolicy: { referrerPolicy: cloudfront.HeadersReferrerPolicy.STRICT_ORIGIN_WHEN_CROSS_ORIGIN, override: true },
      ...(enforcedPolicy === undefined ? {} : { contentSecurityPolicy: { contentSecurityPolicy: enforcedPolicy, override: true } }),
    },
    customHeadersBehavior: {
      customHeaders: [
        { header: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()", override: true },
        ...(enforce ? [] : [{ header: "Content-Security-Policy-Report-Only", value: contentPolicyText(config), override: true }]),
      ],
    },
  };
}
