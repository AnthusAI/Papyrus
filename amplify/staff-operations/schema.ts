import { a } from "@aws-amplify/backend";
import { functionHandler } from "../data/function-handler";
import { adminOperations, staffOperations } from "./resource";

/** `op` names an operation of src/papyrus_content/door_ops, `input` is its fields as JSON, and one `requestId` runs once. The tenant is the token's and is never an argument. */
const doorArguments = () => ({
  op: a.string().required(),
  input: a.json(),
  requestId: a.string().required(),
  onInstructionOf: a.string(),
  quote: a.string(),
  actorKind: a.string(),
});

/**
 * The two server doors. The rule here is the outer check; each function checks the token's role again for the operation asked for (an operation is admin only unless it
 * says otherwise) and refuses an IAM caller, which AppSync admits whatever the group rule says.
 */
export const staffOperationsSchemaDefinitions = {
  staffOperation: a
    .mutation()
    .arguments(doorArguments())
    .returns(a.json())
    .authorization((allow) => [allow.groups(["editor", "admin"])])
    .handler(functionHandler("staffOperations", staffOperations)),
  adminOperation: a
    .mutation()
    .arguments(doorArguments())
    .returns(a.json())
    .authorization((allow) => [allow.group("admin")])
    .handler(functionHandler("adminOperations", adminOperations)),
};
