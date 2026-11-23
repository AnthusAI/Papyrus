import assert from "node:assert/strict";
import React from "react";

import { renderToStaticMarkup } from "react-dom/server";
import { OpportunitySearchResults, type OpportunityCapture } from "../components/opportunity-search-results";
import { opportunityProblemText } from "../lib/opportunity-search-view";

const capture: OpportunityCapture = { capture: { "query": { data: [
  { id: "1234", text: "<script>content from X</script>" },
] } }, receipt: { publicPosts: 1, estimatedUsd: "0.015", reservedUsd: "0.15",
                 reservedThisCycleUsd: "0.45", postsReturnedByX: 1, usersReturnedByX: 1 } };
const screen = (searchProblem: string | null, received = capture) => renderToStaticMarkup(<OpportunitySearchResults
  searching={false} searchProblem={searchProblem} capture={received} downloadOpportunityCapture={() => {}} />);
const success = screen(null);
assert.match(success, /https:\/\/x\.com\/i\/web\/status\/1234/);
assert.match(success, /&lt;script&gt;content from X/);
assert.doesNotMatch(success, /<script>/);
assert.match(success, /not an X bill/);
const exhausted = screen(opportunityProblemText("search_budget_exhausted"));
assert.match(exhausted, /role="alert"/);
assert.match(exhausted, /No X request was sent/);
assert.match(exhausted, /Previous search results are still shown below/);
assert.match(exhausted, /https:\/\/x\.com\/i\/web\/status\/1234/);
const empty = screen(null, { ...capture, capture: {}, receipt: { ...capture.receipt, publicPosts: 0 } });
assert.match(empty, /No public posts matched/);
assert.doesNotMatch(empty, /Open on X/);
