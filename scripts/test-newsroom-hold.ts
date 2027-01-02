import assert from "node:assert/strict";
import test from "node:test";
import {
  explainFailedWrite,
  isNewsroomHoldRefusal,
  newsroomHoldBannerText,
  newsroomHoldMessage,
  parseNewsroomHoldState,
  plainWriteFailure,
} from "../lib/newsroom-hold";

const DYNAMODB_REFUSAL =
  "User: arn:aws:sts::ACCOUNT:assumed-role/data-role/session is not authorized to perform: dynamodb:UpdateItem on resource: arn:aws:dynamodb:us-east-1:ACCOUNT:table/Item-example with an explicit deny in a resource-based policy";
const S3_REFUSAL =
  "User: arn:aws:sts::ACCOUNT:assumed-role/identity/session is not authorized to perform: s3:PutObject on resource: arn:aws:s3:::example-storage/media/a.png with an explicit deny in a resource-based policy";

test("a write refused by an explicit deny in a table or bucket policy is the hold", () => {
  assert.equal(isNewsroomHoldRefusal(DYNAMODB_REFUSAL), true);
  assert.equal(isNewsroomHoldRefusal(S3_REFUSAL), true);
  assert.equal(isNewsroomHoldRefusal(`DynamoDB:AccessDeniedException ${DYNAMODB_REFUSAL}`), true);
});

test("other refusals are not taken for the hold", () => {
  assert.equal(isNewsroomHoldRefusal("User: x is not authorized to perform: dynamodb:PutItem because no identity-based policy allows it"), false);
  assert.equal(isNewsroomHoldRefusal("User: x is not authorized to perform: ses:SendEmail with an explicit deny in a resource-based policy"), false);
  assert.equal(isNewsroomHoldRefusal("Network error"), false);
});

test("the message says the newsroom is being moved, reading works and saving is refused", () => {
  const withoutTime = newsroomHoldMessage();
  assert.equal(withoutTime, "This newsroom is on hold for a move. Reading works; saving is refused until the hold is lifted.");
  const withTime = newsroomHoldMessage("2026-12-10T15:30:00+00:00");
  assert.match(withTime, /^This newsroom is on hold for a move since .*2026.*\. Reading works; saving is refused until the hold is lifted\.$/);
});

test("the banner says the newsroom is on hold and since when", () => {
  assert.match(newsroomHoldBannerText("2026-12-10T15:30:00+00:00"), /^This newsroom is on hold for a move since .*2026.*\.$/);
  assert.equal(newsroomHoldBannerText(null), "This newsroom is on hold for a move.");
});

test("a refused write is shown as the plain message and any other error is left alone", () => {
  assert.equal(plainWriteFailure(DYNAMODB_REFUSAL), newsroomHoldMessage());
  assert.equal(plainWriteFailure(`GraphQL content request failed: ${newsroomHoldMessage("2026-12-10T15:30:00+00:00")}`), newsroomHoldMessage("2026-12-10T15:30:00+00:00"));
  assert.equal(plainWriteFailure("Network error"), "Network error");
});

test("a bare access denied from storage is explained by the hold when the newsroom is held", async () => {
  const denied = Object.assign(new Error("Access Denied"), { name: "AccessDenied" });
  const held = await explainFailedWrite(denied, async () => ({ held: true, since: "2026-12-10T15:30:00+00:00" }));
  assert.match(held.message, /^This newsroom is on hold for a move since /);
  const notHeld = await explainFailedWrite(denied, async () => ({ held: false, since: null }));
  assert.equal(notHeld, denied);
});

test("a storage error that names the hold needs no second question, and a different error is returned as it was", async () => {
  const neverAsked = async () => {
    throw new Error("the hold must not be read");
  };
  const refused = await explainFailedWrite(new Error(S3_REFUSAL), neverAsked);
  assert.equal(refused.message, newsroomHoldMessage());
  const other = new Error("Network error");
  assert.equal(await explainFailedWrite(other, neverAsked), other);
});

test("the hold answer from the data API is read as held and since", () => {
  assert.deepEqual(parseNewsroomHoldState({ held: true, since: "2026-12-10T15:30:00+00:00" }), { held: true, since: "2026-12-10T15:30:00+00:00" });
  assert.deepEqual(parseNewsroomHoldState('{"held":false,"since":null}'), { held: false, since: null });
  assert.throws(() => parseNewsroomHoldState(null));
});
