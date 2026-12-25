import { siteIdFromSiteJson } from "../cost-attribution";

/**
 * The site's knowledge run ledger belongs to another CloudFormation stack (infra/scheduled-jobs), which names the table when it creates it. The backend cannot look that name
 * up without a right it does not have, so an operator copies the stack's `LedgerTableName` output into the site's `cms.environment` under this variable. Unset, the staff door
 * is given no right on any ledger and `knowledge.runs` answers that it is not available. A name that is not this site's own ledger stops the deploy.
 */
export const KNOWLEDGE_RUN_LEDGER_TABLE_ENV = "PAPYRUS_KNOWLEDGE_RUN_LEDGER_TABLE";
export type KnowledgeRunLedger = { tableName: string; publication: string };

const SITE_ID = /^[a-z0-9][a-z0-9-]{0,62}$/;
const NAME_GIVEN_BY_CLOUDFORMATION = /^[0-9A-F]{8}-[A-Z0-9]+$/;

export function knowledgeRunLedgerNamePrefix(publication: string): string {
  return `papyrus-scheduled-job-knowledge-run-${publication}-JobLedgerTable`;
}

export function resolveKnowledgeRunLedger(env: Record<string, string | undefined> = process.env, root = process.cwd()): KnowledgeRunLedger | undefined {
  const tableName = env[KNOWLEDGE_RUN_LEDGER_TABLE_ENV]?.trim();
  if (!tableName) return undefined;
  const publication = siteIdFromSiteJson(root) ?? env.PAPYRUS_SITE_ID?.trim() ?? "";
  if (!SITE_ID.test(publication)) throw new Error(`${KNOWLEDGE_RUN_LEDGER_TABLE_ENV} is set, but the site ID is not known: it is the siteId of infra/site.json, or PAPYRUS_SITE_ID.`);
  const prefix = knowledgeRunLedgerNamePrefix(publication);
  if (!tableName.startsWith(prefix) || !NAME_GIVEN_BY_CLOUDFORMATION.test(tableName.slice(prefix.length))) {
    throw new Error(`${KNOWLEDGE_RUN_LEDGER_TABLE_ENV} is not the run ledger of ${publication}. Use the LedgerTableName output of the stack papyrus-scheduled-job-knowledge-run-${publication}.`);
  }
  return { tableName, publication };
}
