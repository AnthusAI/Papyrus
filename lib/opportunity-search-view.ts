/**
 * What the Opportunities search panel says when a search did not run or did not finish: a plain sentence and the next step for each code the function answers, never a
 * provider body or a transport exception. A code that is not listed shows the function's own message (it never carries provider text); with none, a general sentence.
 */
export function opportunityProblemText(code: string, serverMessage?: string): string {
  switch (code) {
    case "search_budget_exhausted": return "Not enough X search allowance remains this billing cycle. No X request was sent. Wait for the next cycle or ask an admin to review the allowance.";
    case "search_disabled": return "X search is off. Ask a newsroom admin to enable it.";
    case "search_cli_not_granted":
    case "person_only":
    case "forbidden": return "This sign-in is not authorized to search. Sign in as an editor or admin, or ask a newsroom admin to review access.";
    case "search_connection_unavailable":
    case "search_permission": return "X did not authorize this search. Ask a newsroom admin to check the connected account and its post and user read permissions.";
    case "search_provider_rate_limited": return "X is rate limiting searches. Wait before trying again, and check the remaining search allowance first. The search was not retried.";
    case "search_provider_billing": return "X refused this search for billing. Ask an admin to check the X account's credits before retrying.";
    case "search_provider_query":
    case "search_invalid_input": return "X could not use this query. Check the query and search operators before retrying.";
    case "not_configured":
    case "search_not_configured":
    case "search_ledger_unavailable": return "X search is not ready. Ask a newsroom admin to check the billing cycle and search setup. No X request was sent.";
    default: return serverMessage || "The X search did not finish. Check the connection and remaining search allowance before retrying. The app did not retry automatically.";
  }
}
