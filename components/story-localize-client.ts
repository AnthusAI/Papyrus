import { isLocalPreviewEnabled } from "../lib/local-preview";
import { listStoryLanguages, localizeStory, type ListStoryLanguagesResult, type LocalizeStoryResult } from "../lib/content-actions-client";
import { createLocalPreviewContentItemVersions } from "../lib/local-preview-seed";

/** The languages the sample site translates into, and the requests this session has made (the preview keeps no records). */
const PREVIEW_LANGUAGES = ["es-419", "zh-Hans", "ja"];
const previewRequests = new Map<string, string>();

function previewLanguages(lineageId: string): ListStoryLanguagesResult {
  const versions = createLocalPreviewContentItemVersions();
  const published = versions.some(version => version.lineageId === lineageId && version.stage === "published");
  return {
    ok: true, lineageId, published,
    languages: PREVIEW_LANGUAGES.map(language => {
      const translation = versions.find(version => version.languageGroupId === lineageId && version.lineageId !== lineageId && version.language === language);
      const asked = previewRequests.get(`${lineageId}#${language}`);
      return {
        language, request: asked ? { state: asked } : null,
        translation: translation ? { lineageId: translation.lineageId, versionId: translation.id, status: translation.status } : null,
        upToDate: Boolean(translation && translation.status === "published"),
      };
    }),
  };
}

/** The enabled languages of a Story and where each translation stands, from the Stories operation table's `list_localizations` (the CLI's `stories localizations list`). */
export async function loadStoryLanguages(lineageId: string): Promise<ListStoryLanguagesResult> {
  return isLocalPreviewEnabled() ? previewLanguages(lineageId) : listStoryLanguages(lineageId);
}

/** Asks for a translation through the Stories operation table's `localize` (the CLI's and MCP's `stories localizations create`): the site's checks refuse an unpublished Story or a language it does not translate into. */
export async function requestStoryTranslation(lineageId: string, language: string): Promise<LocalizeStoryResult> {
  if (isLocalPreviewEnabled()) {
    const languages = previewLanguages(lineageId);
    if (!languages.published) throw new Error(`Story '${lineageId}' is not published. Only a published Story can be translated.`);
    if (!PREVIEW_LANGUAGES.includes(language)) throw new Error(`'${language}' is not a language this site translates into. Enabled: ${PREVIEW_LANGUAGES.join(", ")}.`);
    previewRequests.set(`${lineageId}#${language}`, "wanted");
    return { ok: true, lineageId, language, request: { id: `${lineageId}#${language}`, state: "wanted", sourceVersionId: lineageId, sourceVersionNumber: 1, automation: "preview.story-localize" } };
  }
  return localizeStory(lineageId, language);
}
