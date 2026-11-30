/** A user-opened browser composer, not an X API request or an Announcement. */
export function opportunityXPostUrl(targetPostId: string): string | null {
  return /^[0-9]{1,20}$/.test(targetPostId) ? `https://x.com/i/web/status/${targetPostId}` : null;
}

export function opportunityXReplyIntent(targetPostId: string, draft: string): string | null {
  if (!opportunityXPostUrl(targetPostId) || !draft.trim()) return null;
  const url = new URL("https://x.com/intent/tweet");
  url.searchParams.set("in_reply_to", targetPostId);
  url.searchParams.set("text", draft);
  return url.toString();
}
