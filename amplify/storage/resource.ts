import { defineStorage } from "@aws-amplify/backend";

export const storage = defineStorage({
  name: "papyrusMedia",
  isDefault: true,
  access: (allow) => ({
    "media/*": [
      allow.guest.to(["read"]),
      allow.authenticated.to(["read"]),
      allow.groups(["editor", "admin"]).to(["read", "write", "delete"]),
    ],
    "corpora/*": [
      allow.groups(["editor", "admin"]).to(["read"]),
    ],
    "preview/*": [
      allow.groups(["editor", "admin"]).to(["read"]),
    ],
    // The search document (PPY-388a28): derived data the signed-in command line reads with its identity-pool credentials; only the stream consumer and the tools function write it.
    "search/*": [
      allow.groups(["editor", "admin"]).to(["read"]),
    ],
    // The day's story leads (PPY-92e946): one file the router writes; the signed-in command line reads it with its identity-pool credentials.
    "ideas/*": [
      allow.groups(["editor", "admin"]).to(["read"]),
    ],
    // Topic analyses (PPY-db5dfc): the signed-in command line reads a run and its analysis; the tools function, the image-service function (the `topicsWrite` door, which signs an upload address for a signed-in editor's own request and placement, PPY-39cc01) and an operator's fit write them.
    "topics/*": [
      allow.groups(["editor", "admin"]).to(["read"]),
    ],
    "newsroom/*": [
      allow.groups(["editor", "admin"]).to(["read", "write", "delete"]),
    ],
  }),
});
