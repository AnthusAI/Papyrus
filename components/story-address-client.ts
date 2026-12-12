"use client";

import { generateClient } from "aws-amplify/data";
import type { Schema } from "../amplify/data/resource";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { createLocalPreviewContentItemVersions, createLocalPreviewReportingTrail, localPreviewCreatedStories } from "../lib/local-preview-seed";
import { storyAddressPath, storyNewsroomPath, type StoryAddress } from "../lib/story-newsroom-address";
import { configureAmplifyClient } from "./amplify-client-provider";
import type { GraphqlClient } from "./story-reporting-trail-client";

/** What a newsroom Story address opens: the Story's lineage, the version shown, and its newest version (so a version page can say a newer one exists). */
export type ResolvedStoryAddress = { lineageId: string; versionId: string; versionNumber: number; newestVersionNumber: number };

/** Why an address opens nothing, in words an editor can act on. */
export class StoryAddressNotFound extends Error {}

const USER_POOL = "userPool";

type Response = { data?: Record<string, unknown> | null; errors?: { message?: string }[] | null };

async function query(client: GraphqlClient, text: string, variables: Record<string, unknown>): Promise<Record<string, unknown>> {
  const response = (await client.graphql({ query: text, variables, authMode: USER_POOL })) as Response;
  if (response.errors?.length) throw new Error(response.errors.map((error) => error.message ?? "GraphQL error").join("; "));
  return response.data ?? {};
}

type VersionRow = { id: string; versionNumber: number; versionState?: string | null };

async function lineageVersions(client: GraphqlClient, lineageId: string): Promise<VersionRow[]> {
  const rows: VersionRow[] = [];
  let nextToken: string | null = null;
  do {
    const data = await query(client, "query ($lineageId: ID!, $nextToken: String) { listItemsByLineageAndVersion(lineageId: $lineageId, sortDirection: DESC, limit: 200, nextToken: $nextToken) { items { id versionNumber versionState } nextToken } }",
      { lineageId, nextToken });
    const page = data.listItemsByLineageAndVersion as { items?: (VersionRow | null)[]; nextToken?: string | null } | undefined;
    rows.push(...(page?.items ?? []).filter((row): row is VersionRow => Boolean(row)));
    nextToken = page?.nextToken ?? null;
  } while (nextToken);
  return rows.map((row) => ({ ...row, versionNumber: Number(row.versionNumber ?? 0) }));
}

function choose(address: StoryAddress, lineageId: string, versions: VersionRow[]): ResolvedStoryAddress {
  const sorted = [...versions].sort((left, right) => right.versionNumber - left.versionNumber);
  const newest = sorted[0];
  if (!newest) throw new StoryAddressNotFound(`The Story with the id ${address.publicId} has no versions.`);
  const shown = address.version === null ? newest : sorted.find((row) => row.versionNumber === address.version);
  if (!shown) throw new StoryAddressNotFound(`This Story has no version ${address.version} (its newest is version ${newest.versionNumber}).`);
  return { lineageId, versionId: shown.id, versionNumber: shown.versionNumber, newestVersionNumber: newest.versionNumber };
}

/** The local preview's seeded Stories, found by the same address the console builds for them. */
function resolveInPreview(address: StoryAddress): ResolvedStoryAddress {
  const wanted = storyAddressPath(address);
  const rows: { id: string; lineageId: string; versionNumber: number; language?: string | null; languageGroupId?: string | null; metadata?: unknown }[] = [
    ...createLocalPreviewContentItemVersions(), ...localPreviewCreatedStories().map((lineageId) => ({ id: lineageId, lineageId, versionNumber: 1 })),
  ];
  const match = rows.find((row) => storyNewsroomPath(row) === wanted);
  if (!match) throw new StoryAddressNotFound(`No Story has the id ${address.publicId}.`);
  const saved = createLocalPreviewReportingTrail(match.lineageId).versions.map((version) => ({ id: version.id, versionNumber: version.versionNumber }));
  const first = saved.some((version) => version.versionNumber === match.versionNumber) ? [] : [{ id: match.id, versionNumber: match.versionNumber }];
  return choose(address, match.lineageId, [...saved, ...first]);   // the seeded row plus every version saved in this session
}

/**
 * Opens a newsroom Story address: the claim row of the public id names the Story (claims are made when a Story is created), a language picks the
 * group's translation in that language, and the version is the newest unless the address names one. Three indexed reads; nothing is scanned.
 * `claimId` and `tenantId` come from the server, which knows the site's tenant (a claim's id and a group key are tenant-prefixed on a shared backend).
 */
export async function resolveStoryAddress(address: StoryAddress, claimId: string, tenantId: string | null, injected?: GraphqlClient): Promise<ResolvedStoryAddress> {
  if (!injected && isLocalPreviewEnabled()) return resolveInPreview(address);
  if (!injected) configureAmplifyClient();
  const client = injected ?? (generateClient<Schema>() as unknown as GraphqlClient);
  const data = await query(client, "query ($id: ID!) { getPublicIdClaim(id: $id) { itemLineageId languageGroupId } }", { id: claimId });
  const claim = data.getPublicIdClaim as { itemLineageId?: string | null; languageGroupId?: string | null } | null | undefined;
  if (!claim) throw new StoryAddressNotFound(`No Story has the id ${address.publicId}. Check the link; a Story made before ids were claimed has one once the site's claims are backfilled.`);
  let lineageId = claim.itemLineageId || claim.languageGroupId || "";
  if (address.language) {
    const group = tenantId ? `${tenantId}#${claim.languageGroupId}` : String(claim.languageGroupId);
    const members = await query(client, "query ($group: String!, $language: ModelStringKeyConditionInput) { listItemsByLanguageGroupAndLanguage(languageGroupId: $group, language: $language, limit: 50) { items { lineageId versionState } } }",
      { group, language: { eq: address.language } });
    const rows = ((members.listItemsByLanguageGroupAndLanguage as { items?: ({ lineageId?: string; versionState?: string } | null)[] } | undefined)?.items ?? []).filter(Boolean);
    const found = rows.find((row) => row?.versionState !== "superseded") ?? rows[0];
    if (!found?.lineageId) throw new StoryAddressNotFound(`This Story has no ${address.language} translation.`);
    lineageId = found.lineageId;
  }
  return choose(address, lineageId, await lineageVersions(client, lineageId));
}
