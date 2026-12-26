import { siteIdFromSiteJson } from "../cost-attribution";

/**
 * The site's knowledge run ledger belongs to another CloudFormation stack (infra/scheduled-jobs), which names the table when it creates it and publishes that name in one SSM
 * String parameter. The staff door reads the parameter when it is asked, so neither stack's deploy waits for the other and a site without that stack needs nothing: the backend
 * holds only names built from the site ID. Why this is not a CloudFormation export: docs/knowledge-cloud-run.md, "What a run costs".
 */
export type KnowledgeRunLedger = { publication: string };

const SITE_ID = /^[a-z0-9][a-z0-9-]{0,62}$/;

export function knowledgeRunLedgerParameterName(publication: string): string {
  return `/papyrus/${publication}/knowledge-run/ledger-table-name`;
}

/** The ledger's name as CloudFormation makes it: this site's stack, the table's logical ID, and an ending only CloudFormation knows. Site IDs are lower case, so no other site's ledger fits. */
export function knowledgeRunLedgerTableNamePattern(publication: string): string {
  return `papyrus-scheduled-job-knowledge-run-${publication}-JobLedgerTable*`;
}

export function resolveKnowledgeRunLedger(env: Record<string, string | undefined> = process.env, root = process.cwd()): KnowledgeRunLedger | undefined {
  const publication = siteIdFromSiteJson(root) ?? env.PAPYRUS_SITE_ID?.trim() ?? "";
  return SITE_ID.test(publication) ? { publication } : undefined;
}
