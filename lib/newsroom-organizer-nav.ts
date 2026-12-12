import { contentItemBoardPathSegment } from "./newsroom-board";
import { getContentItemName } from "./site-brand";

const contentItemPluralLowercase = getContentItemName().plural.toLowerCase();
export type OrganizerDestination = {
  key: string; label: string; description: string; path: string;
  access?: "admin"; primary?: boolean; unavailable?: string; alsoActiveOnPaths?: readonly string[];
};
/** The Schedule page. A site that has not turned scheduling on gets a page that says so. */
export const SCHEDULE_DESTINATION: OrganizerDestination = { key: "schedule", label: "Schedule", description: "See what is scheduled to publish, and when, by day, week or month.", path: "/newsroom/schedule" };
/** The Announcements list: every announcement newest first, one row for each Delivery, with the pause switch. */
export const ANNOUNCEMENTS_DESTINATION: OrganizerDestination = { key: "announcements", label: "Announcements", description: "See what was announced and what goes out next, and pause or resume announcements.", path: "/newsroom/announcements" };
export const ORGANIZER_NAV_GROUPS: readonly { title: string; items: readonly OrganizerDestination[] }[] = [
  { title: "Editorial work", items: [
    { key: "articles", label: getContentItemName().plural, description: `Follow ${contentItemPluralLowercase} across their stages, from the Idea column on, and open one to write or revise it.`, path: `/newsroom/${contentItemBoardPathSegment()}`, alsoActiveOnPaths: ["/newsroom/articles", "/newsroom/administration/proposals"], primary: true },
    { key: "assignments", label: "Assignments", description: "Follow research and reporting work across its statuses and claim it.", path: "/newsroom/assignments" },
    { key: "messages", label: "Messages", description: "Read and reply to newsroom conversations.", path: "/newsroom/messages", primary: true },
    SCHEDULE_DESTINATION,
    ANNOUNCEMENTS_DESTINATION,
  ] },
  { title: "Research & knowledge", items: [
    { key: "references", label: "References", description: "Inspect sources and make editorial inclusion decisions.", path: "/newsroom/references", primary: true },
    { key: "concepts", label: "Concepts", description: "A wiki of the entities in the knowledge graph.", path: "/newsroom/concepts" },
    { key: "sections", label: "Sections", description: "Organize the publication’s sections and its ontology.", path: "/newsroom/administration/sections" },
    { key: "desks", label: "Taxonomy", description: "Maintain topic sets and category versions, and review topic proposals.", path: "/newsroom/desks", alsoActiveOnPaths: ["/newsroom/topics"] },
  ] },
  { title: "Administration", items: [
    { key: "administration", label: "Administration", description: "Policies, procedures, users and settings.", path: "/newsroom/administration", alsoActiveOnPaths: ["/newsroom/administration/policies", "/newsroom/administration/procedures", "/newsroom/administration/users"] },
  ] },
];
const all = ORGANIZER_NAV_GROUPS.flatMap(group => group.items);
export const ORGANIZER_PRIMARY_NAV = ["articles", "references", "messages"].map(key => all.find(item => item.key === key)!);

export const ORGANIZER_SETTINGS_DESTINATION = {
  label: "Settings", path: "/newsroom/settings", description: "Theme, motion and interface preferences.",
} as const;
