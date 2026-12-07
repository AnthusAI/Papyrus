import assert from "node:assert/strict";
import { ORGANIZER_NAV_GROUPS, ORGANIZER_PRIMARY_NAV } from "../lib/newsroom-organizer-nav";
import { getContentItemName } from "../lib/site-brand";
const all = ORGANIZER_NAV_GROUPS.flatMap(group => group.items);
assert.deepEqual(all.slice(0, 3).map(item => item.label), [getContentItemName().plural, "Assignments", "Messages"]);
assert(!all.some(item => item.key === "search" || item.key === "topics"), "search and topic proposals are not navigation entries");
assert.deepEqual(all.filter(item => item.path.startsWith("/newsroom/administration")).map(item => item.key).sort(), ["administration", "sections"]);
assert.deepEqual(ORGANIZER_NAV_GROUPS[0].items.map(item => item.key).slice(0, 3), ["articles", "assignments", "messages"], "ideas live in the Stories board Idea column, not a separate sidebar entry");
assert.equal(new Set(all.map(item => item.key)).size, all.length);
assert(all.every(item => item.description.length > 15 && item.path.startsWith("/newsroom")));
const announcements = all.find(item => item.key === "announcements");
assert.equal(announcements?.path, "/newsroom/announcements", "the Announcements list is a navigation entry");
assert(ORGANIZER_NAV_GROUPS[0].items.includes(announcements!), "it sits with the editorial work, beside Schedule");
for (const key of ["desks", "concepts", "sections", "administration", "references"])
  assert(all.some(item => item.key === key), key);
assert.deepEqual(ORGANIZER_PRIMARY_NAV.map(item => item.key), ["articles", "references", "messages"]);
assert(!all.some(item => item.label === "Needs me" || item.path === "/newsroom"), "the newsroom home is reached by the wordmark, not a navigation entry");
console.log("PASS complete grouped organizer navigation and concise primary destination metadata");
