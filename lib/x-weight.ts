/** How X weighs words: every link counts the same, whatever its length (the demo workspace's rule; the backend's own is `post.py`). */
export const X_LIMIT = 280;
export const LINK_WEIGHT = 23;
export const LINK = /https?:\/\/\S+/g;

export function xWeight(text: string): number {
  return [...text.replace(LINK, "")].length + (text.match(LINK) ?? []).length * LINK_WEIGHT;
}
