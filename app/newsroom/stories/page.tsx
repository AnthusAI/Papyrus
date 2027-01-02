import { notFound } from "next/navigation";
import { contentItemBoardPathSegment } from "../../../lib/newsroom-board";
import { NewsroomBoardView } from "../../../components/newsroom-board-view";

export const dynamic = "force-dynamic";

/** `/newsroom/stories` is the Story board on a site whose content item is called a Story; on any other site only a Story's own address lives under it. */
export default function NewsroomStoriesPage() {
  if (contentItemBoardPathSegment() !== "stories") notFound();
  return <NewsroomBoardView subject="contentItem" />;
}
