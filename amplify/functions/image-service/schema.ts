import { a } from "@aws-amplify/backend";
import { imageService } from "./resource";
import { functionHandler } from "../../data/function-handler";

const editors = ["editor", "admin"];

/**
 * Core to every site's data API. The one door to the image operations (docs/images.md): `imageRead` runs an
 * operation that only reads, `imageWrite` one that writes or spends. Both admit editors and admins; the function
 * takes who is asking from the verified identity and never from `input`. `requestId` makes a write safe to repeat.
 * `actorKind` may declare the caller an agent, which can only make the call stricter.
 */
export const imageServiceSchemaDefinitions = {
  /**
   * The same door for guidelines (writing, image, video, any registered kind; docs/plans/guidelines-as-data.md). `guidelinesRead` runs an operation that
   * only reads, `guidelinesWrite` one that saves. Both admit editors and admins at the door; the function lets only an admin save, and only a person change
   * a binding constraint. Same arguments, same caller rules, same function and data source as the image fields.
   */
  guidelinesRead: a
    .query()
    .arguments({ op: a.string().required(), input: a.json(), actorKind: a.string() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(editors)])
    .handler(functionHandler("imageService", imageService)),
  guidelinesWrite: a
    .mutation()
    .arguments({ op: a.string().required(), input: a.json(), requestId: a.id().required(), actorKind: a.string() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(editors)])
    .handler(functionHandler("imageService", imageService)),
  /**
   * The announcements door (PPY-e4ae3a): reads only, for the Story drawer's lines and the Announcements list (`announcements_where`, `announcements_recent`). Editors and admins
   * at the door, the same function and data source; everything that changes an announcement stays on the command line and in the agents' tools.
   */
  announcementsRead: a
    .query()
    .arguments({ op: a.string().required(), input: a.json(), actorKind: a.string() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(editors)])
    .handler(functionHandler("imageService", imageService)),
  /**
   * The announcements write door: a person's decision about one Delivery (its review, which approves its words), which the person's own credential may not write. Editors and
   * admins at the door; the function takes who is asking from the verified identity, refuses an agent that names no person, and writes with its own role.
   */
  announcementsWrite: a
    .mutation()
    .arguments({ op: a.string().required(), input: a.json(), requestId: a.id().required(), actorKind: a.string() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(editors)])
    .handler(functionHandler("imageService", imageService)),
  /**
   * The topics write door (PPY-39cc01): a signed-in editor's own session records a topic analysis and places pending References. The function checks who is asking and what the
   * object is for, and answers with an upload address for that one object under `topics/`; the editor and admin sign-in roles keep read only there.
   */
  topicsWrite: a
    .mutation()
    .arguments({ op: a.string().required(), input: a.json(), requestId: a.id().required(), actorKind: a.string() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(editors)])
    .handler(functionHandler("imageService", imageService)),
  imageRead: a
    .query()
    .arguments({ op: a.string().required(), input: a.json(), actorKind: a.string() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(editors)])
    .handler(functionHandler("imageService", imageService)),
  imageWrite: a
    .mutation()
    .arguments({ op: a.string().required(), input: a.json(), requestId: a.id().required(), actorKind: a.string() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(editors)])
    .handler(functionHandler("imageService", imageService)),
};
