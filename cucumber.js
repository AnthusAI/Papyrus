function resolveTags() {
  const siteEnv = process.env.SITE_ENV;
  if (siteEnv === "staging") return "@staging";
  if (siteEnv === "production") return "not @live-agent and not @staging";
  return "not @live-agent and not @staging and not @production-guards";
}

const tags = resolveTags();

const defaultProfile = {
  paths: ["features/**/*.feature"],
  require: ["features/support/**/*.js", "features/step_definitions/**/*.js"],
  tags,
  format: ["progress", "summary"],
  publishQuiet: true,
};

const profiles = {
  default: defaultProfile,
  mcpOAuth: {
    paths: ["features/mcp/oauth.feature"],
    require: ["features/step_definitions/mcp-oauth.steps.js"],
    format: ["summary"],
  },
  mcpClientMetadata: {
    paths: ["features/mcp/client-metadata.feature"],
    require: ["features/step_definitions/mcp-client-metadata.steps.js"],
    format: ["summary"],
  },
  mcpConnections: {
    paths: ["features/mcp/connections.feature"],
    require: ["features/step_definitions/mcp-connections.steps.js"],
    format: ["summary"],
  },
  mcpSplitReader: {
    paths: ["features/mcp/split-origin-reader.feature"],
    require: ["features/step_definitions/mcp-split-reader.steps.js"],
    format: ["summary"],
  },
  mcpConsentSecret: {
    paths: ["features/mcp/consent-secret.feature"],
    require: ["features/step_definitions/mcp-consent-secret.steps.js"],
    format: ["summary"],
  },
  mcpOAuthDiagnostics: {
    paths: ["features/mcp/oauth-diagnostics.feature"],
    require: ["features/step_definitions/mcp-oauth-diagnostics.steps.js"],
    format: ["summary"],
  },
  mcpSiteIntegration: {
    paths: ["features/mcp/site-integration.feature"],
    require: ["features/step_definitions/mcp-site-integration.steps.js"],
    format: ["summary"],
  },
  mcpCards: {
    paths: ["features/mcp/cards.feature", "features/mcp-app-queue.feature", "features/mcp-app-preview.feature"],
    require: ["features/step_definitions/mcp-cards.steps.js", "features/step_definitions/mcp-app-queue.steps.js", "features/step_definitions/mcp-app-preview.steps.js"],
    format: ["summary"],
  },
  mcpUploadWidget: {
    paths: ["features/mcp/upload-widget.feature"],
    require: ["features/step_definitions/mcp-upload-widget.steps.js"],
  },
  mcpTransport: {
    paths: ["features/mcp/streamable-http.feature"],
    require: ["features/step_definitions/mcp-transport.steps.js"],
    format: ["summary"],
  },
  // Hermetic component/browser acceptance: no server, credentials or production reads.
  emailReceipt: {
    paths: ["features/newsroom-email-receipt.feature"],
    require: ["features/step_definitions/email-receipt.steps.js"],
    format: ["summary"],
  },
  // Editorial findings in the article editor (demo mode: no server or credentials). Needs `next dev` on PAPYRUS_BASE_URL.
  editorialPreview: {
    paths: ["features/newsroom-editorial-preview.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/articles.steps.js", "features/step_definitions/editorial-preview.steps.js"],
    tags: "",
    format: ["progress", "summary"],
  },
  bootstrapFirstDeploy: {
    paths: ["features/bootstrap-first-deploy.feature"],
    require: ["features/step_definitions/bootstrap-first-deploy.steps.js"],
    format: ["summary"],
  },
  adminEditorRights: {
    paths: ["features/newsroom-admin-editor-rights.feature"],
    require: ["features/step_definitions/admin-editor-rights.steps.js"],
    format: ["summary"],
  },
  referenceEditor: {
    paths: ["features/newsroom-reference-editor-review.feature"],
    require: ["features/step_definitions/reference-editor.steps.js"],
    format: ["summary"],
  },
  newsroomUxReview: {
    paths: ["features/newsroom-board-and-ideas.feature"],
    require: ["features/step_definitions/newsroom-ux-review.steps.js"],
    format: ["summary"],
  },
  decisionControl: {
    paths: ["features/newsroom-decision-control.feature"],
    require: ["features/step_definitions/decision-control.steps.js"],
    format: ["summary"],
  },
  boardRefresh: {
    paths: ["features/newsroom-board-refresh.feature"],
    require: ["features/step_definitions/board-refresh.steps.js"],
    format: ["summary"],
  },
  boardHeadIndex: {
    paths: ["features/newsroom-board-head-index.feature"],
    require: ["features/step_definitions/board-head-index.steps.js"],
    format: ["summary"],
  },
  boardLocalizations: {
    paths: ["features/newsroom-board-localizations.feature"],
    require: ["features/step_definitions/board-localizations.steps.js"],
    format: ["summary"],
  },
  storyOpenReads: {
    paths: ["features/story-open-reads.feature"],
    require: ["features/step_definitions/story-open-reads.steps.js"],
    format: ["summary"],
  },
  boardStoryTypes: {
    paths: ["features/newsroom-board-story-types.feature"],
    require: ["features/step_definitions/board-story-types.steps.js"],
    format: ["summary"],
  },
  notificationCenter: {
    paths: ["features/newsroom-notification-center.feature"],
    require: ["features/step_definitions/notification-center.steps.js"],
    format: ["summary"],
  },
  homeCyclotron: {
    paths: ["features/newsroom-home-cyclotron.feature"],
    require: ["features/step_definitions/home-cyclotron.steps.js"],
    format: ["summary"],
  },
  needsMeLinks: {
    paths: ["features/needs-me-link-suggestions.feature", "features/needs-me-phone-detail.feature"],
    require: ["features/step_definitions/needs-me-links.steps.js"],
    format: ["summary"],
  },
  connectCli: {
    paths: ["features/newsroom-connect-cli.feature"],
    require: ["features/step_definitions/connect-cli.steps.js"],
    format: ["summary"],
  },
  referenceFeed: {
    paths: ["features/newsroom-reference-feed.feature"],
    require: ["features/step_definitions/reference-feed.steps.js"],
    format: ["summary"],
  },
  referenceSearch: {
    paths: ["features/newsroom-reference-search.feature"],
    require: ["features/step_definitions/reference-search.steps.js"],
    format: ["summary"],
  },
  searchResults: {
    paths: ["features/newsroom-search-results.feature"],
    require: ["features/step_definitions/search-results.steps.js"],
    format: ["summary"],
  },
  referenceQuality: {
    paths: ["features/newsroom-reference-quality.feature"],
    require: ["features/step_definitions/reference-quality.steps.js"],
    format: ["summary"],
  },
  addReference: {
    paths: ["features/newsroom-add-reference.feature"],
    require: ["features/step_definitions/add-reference.steps.js"],
    format: ["summary"],
  },
  referenceMedium: {
    paths: ["features/newsroom-reference-medium.feature"],
    require: ["features/step_definitions/reference-medium.steps.js"],
    format: ["summary"],
  },
  referenceMediumFilter: {
    paths: ["features/newsroom-reference-medium-filter.feature"],
    require: ["features/step_definitions/reference-medium-filter.steps.js"],
    format: ["summary"],
  },
  referenceCaptureNeeded: {
    paths: ["features/newsroom-reference-capture-needed.feature"],
    require: ["features/step_definitions/reference-capture-needed.steps.js"],
    format: ["summary"],
  },
  conversations: {
    paths: ["features/newsroom-conversations.feature"],
    require: ["features/step_definitions/conversations.steps.js"],
    format: ["summary"],
  },
  sectionCoreConcepts: {
    paths: ["features/section-core-concepts.feature"],
    require: ["features/step_definitions/section-core-concepts.steps.js"],
    format: ["summary"],
  },
  referenceRelatedUi: {
    paths: ["features/reference-related-ui.feature"],
    require: ["features/step_definitions/reference-related-ui.steps.js"],
    format: ["summary"],
  },
  referenceVoteSaved: {
    paths: ["features/newsroom-reference-vote-saved.feature"],
    require: ["features/step_definitions/reference-vote-saved.steps.js"],
    format: ["summary"],
  },
  referenceRatingApproves: {
    paths: ["features/newsroom-reference-rating-approves.feature"],
    require: ["features/step_definitions/reference-rating-approves.steps.js"],
    format: ["summary"],
  },
  dataTableRecovery: {
    paths: ["features/data-table-point-in-time-recovery.feature"],
    require: ["features/step_definitions/data-table-point-in-time-recovery.steps.js"],
    format: ["summary"],
  },
  visualStyleAdmin: {
    paths: ["features/visual-style-admin.feature"],
    require: ["features/step_definitions/visual-style-admin.steps.js"],
    format: ["summary"],
  },
  editorialLanguagesAdmin: {
    paths: ["features/newsroom-editorial-languages-admin.feature"],
    require: ["features/step_definitions/newsroom-editorial-languages-admin.steps.js"],
    format: ["summary"],
  },
  writingGuidelinesAdmin: {
    paths: ["features/newsroom-writing-guidelines-admin.feature"],
    require: ["features/step_definitions/newsroom-writing-guidelines-admin.steps.js"],
    format: ["summary"],
  },
  opportunityReply: {
    paths: ["features/newsroom-opportunity-reply.feature"],
    require: ["features/step_definitions/opportunity-reply.steps.js"],
    format: ["summary"],
  },
  newsroomAnnouncements: {
    paths: ["features/newsroom-announcements.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-announcements.steps.js"],
    format: ["summary"],
  },
  newsroomAnnouncementsPage: {
    paths: ["features/newsroom-announcements-page.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-announcements.steps.js", "features/step_definitions/announcement-audit.steps.js"],
    format: ["summary"],
  },
  newsroomLearnedRules: {
    paths: ["features/newsroom-learned-rules.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-learned-rules.steps.js"],
    format: ["summary"],
  },
  newsroomDraftEditor: {
    paths: ["features/newsroom-draft-editor.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-announcements.steps.js", "features/step_definitions/newsroom-draft-editor.steps.js"],
    format: ["summary"],
  },
  newsroomThreadEditor: {
    paths: ["features/newsroom-thread-editor.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-announcements.steps.js", "features/step_definitions/newsroom-draft-editor.steps.js", "features/step_definitions/newsroom-thread-editor.steps.js"],
    format: ["summary"],
  },
  newsroomStoryXThread: {
    paths: ["features/newsroom-story-x-thread.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-announcements.steps.js", "features/step_definitions/newsroom-draft-editor.steps.js", "features/step_definitions/newsroom-thread-editor.steps.js", "features/step_definitions/newsroom-story-x-thread.steps.js"],
    format: ["summary"],
  },
  coverImagePicker: {
    paths: ["features/cover-image-picker.feature"],
    require: ["features/step_definitions/cover-image-picker.steps.js"],
    format: ["summary"],
  },
  storyDetailHeadlineImage: {
    paths: ["features/story-detail-headline-image.feature"],
    require: ["features/step_definitions/story-detail-headline-image.steps.js"],
    format: ["summary"],
  },
  storyPreviewHeading: {
    paths: ["features/story-preview-heading.feature"],
    require: ["features/step_definitions/story-preview-heading.steps.js"],
    format: ["summary"],
  },
  wakeKeyDuplicate: {
    paths: ["features/wake-key-duplicate.feature"],
    requireModule: ["tsx/cjs"],
    require: ["features/step_definitions/wake-key-duplicate.steps.ts"],
    format: ["summary"],
  },
  messageHashtags: {
    paths: ["features/message-hashtags.feature"],
    require: ["features/step_definitions/message-hashtags.steps.js"],
    format: ["summary"],
  },
  referenceLinkResolvers: {
    paths: ["features/reference-link-resolvers.feature"],
    require: ["features/step_definitions/reference-link-resolvers.steps.js"],
    format: ["summary"],
  },
  publicMachineFilesCors: {
    paths: ["features/public-machine-files-cors.feature"],
    require: ["features/step_definitions/public-machine-files-cors.steps.js"],
    format: ["summary"],
  },
  readerSecurityHeaders: {
    paths: ["features/reader-security-headers.feature"],
    require: ["features/step_definitions/reader-security-headers.steps.js"],
    format: ["summary"],
  },
  markdownTwinDisplay: {
    paths: ["features/markdown-twin-display.feature"],
    require: ["features/step_definitions/markdown-twin-display.steps.js"],
    format: ["summary"],
  },
  noFallbacks: {
    paths: ["features/no-fallbacks.feature"],
    require: ["features/step_definitions/no-fallbacks.steps.js"],
    format: ["summary"],
  },
  messageAuthorEnforced: {
    paths: ["features/message-author-enforced.feature"],
    require: ["features/step_definitions/message-author-enforced.steps.js"],
    format: ["summary"],
  },
  // The alexa plugin and the tasks that extend it: every features/alexa-*.feature with its features/step_definitions/alexa-*.steps.js.
  alexa: {
    paths: ["features/alexa-*.feature"],
    require: ["features/step_definitions/alexa-*.steps.js"],
    format: ["summary"],
  },
  storySectionPicker: {
    paths: ["features/newsroom-story-section-picker.feature"],
    require: ["features/step_definitions/story-section-picker.steps.js"],
    format: ["summary"],
  },
  storyTypeEditor: {
    paths: ["features/newsroom-story-type-editor.feature"],
    require: ["features/step_definitions/story-type-editor.steps.js"],
    format: ["summary"],
  },
  // The research assignment box and the Work section's packets (demo mode). Needs `next dev` on PAPYRUS_BASE_URL.
  assignResearch: {
    paths: ["features/newsroom-assign-research.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/story-references.steps.js", "features/step_definitions/assign-research.steps.js"],
    tags: "",
    format: ["summary"],
  },
  // AI agent notes in a story's Messages view (demo mode). Needs `next dev` on PAPYRUS_BASE_URL.
  storyAgentNotes: {
    paths: ["features/newsroom-story-agent-notes.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/story-references.steps.js", "features/step_definitions/assign-research.steps.js", "features/step_definitions/story-agent-notes.steps.js"],
    tags: "",
    format: ["summary"],
  },
  storyAddress: {
    paths: ["features/newsroom-story-address.feature"],
    require: ["features/step_definitions/story-address.steps.js"],
    format: ["summary"],
  },
  createStory: {
    paths: ["features/newsroom-create-story.feature"],
    require: ["features/step_definitions/create-story.steps.js"],
    format: ["summary"],
  },
  cardSuggestions: {
    paths: ["features/newsroom-card-suggestions.feature"],
    require: ["features/step_definitions/card-suggestions.steps.js"],
    format: ["summary"],
  },
  referenceStars: {
    paths: ["features/newsroom-reference-stars.feature"],
    require: ["features/step_definitions/reference-stars.steps.js"],
    format: ["summary"],
  },
  storyStars: {
    paths: ["features/newsroom-story-stars.feature"],
    require: ["features/step_definitions/story-stars.steps.js"],
    format: ["summary"],
  },
  storyUnsavedChanges: {
    paths: ["features/newsroom-story-unsaved-changes.feature"],
    require: ["features/step_definitions/story-unsaved-changes.steps.js"],
    format: ["summary"],
  },
  storySchedule: {
    paths: ["features/newsroom-story-schedule.feature"],
    require: ["features/step_definitions/story-schedule.steps.js"],
    format: ["summary"],
  },
  // The Story drawer's "where it was announced" and the Announcements list, on the local preview's seeded data (demo mode: no server credentials). Needs `npm run dev:preview`
  // and PAPYRUS_BASE_URL pointing at it.
  storyAnnouncements: {
    paths: ["features/newsroom-story-announcements.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/story-announcements.steps.js", "features/step_definitions/announcement-audit.steps.js"],
    tags: "",
    format: ["summary"],
  },
  announcementsLinkedIn: {
    paths: ["features/newsroom-announcements-linkedin.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-announcements.steps.js", "features/step_definitions/newsroom-announcements-linkedin.steps.js"],
    tags: "",
    format: ["summary"],
  },
  announcementsPage: {
    paths: ["features/newsroom-announcements.feature"],
    require: ["features/support/**/*.js", "features/step_definitions/newsroom-announcements.steps.js"],
    tags: "",
    format: ["summary"],
  },
  autoAcceptedList: {
    paths: ["features/newsroom-auto-accepted-list.feature"],
    require: ["features/step_definitions/auto-accepted-list.steps.js"],
    format: ["summary"],
  },
  messagesPage: {
    paths: ["features/newsroom-messages-page.feature"],
    require: ["features/step_definitions/messages-page.steps.js"],
    format: ["summary"],
  },
  cliLoginDiscovery: {
    paths: ["features/cli-login-discovery.feature"],
    require: ["features/step_definitions/cli-login-discovery.steps.js"],
    format: ["summary"],
  },
  cliRemoteLoginSite: {
    paths: ["features/cli-remote-login-site.feature"],
    require: ["features/step_definitions/cli-remote-login-site.steps.js"],
    format: ["summary"],
  },
  cliEnrollRoute: {
    paths: ["features/cli-enroll-route.feature"],
    require: ["features/step_definitions/cli-enroll-route.steps.js"],
    format: ["summary"],
  },
  referenceEditorLayout: {
    paths: ["features/newsroom-reference-editor-layout.feature"],
    require: ["features/step_definitions/reference-editor.steps.js"],
    format: ["summary"],
  },
};

const LIMITS = "features/support/limits.js";
// Each focused profile loads only its own steps, so it is given the step limit here, first: a step file that sets its own limit still wins.
module.exports = Object.fromEntries(Object.entries(profiles).map(([name, profile]) => [
  name, name === "default" ? profile : { ...profile, require: [LIMITS, ...profile.require] },
]));
