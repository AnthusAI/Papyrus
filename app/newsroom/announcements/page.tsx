import { NewsroomAnnouncementsPage } from "../../../components/newsroom-announcements-page";

export const dynamic = "force-dynamic";

type AnnouncementsPageProps = { searchParams?: Promise<{ demo?: string | string[] }> };

/** The Announcements list (PPY-f36bb9): every announcement newest first, one row for each Delivery, and what is overdue, with the pause switch. */
export default async function NewsroomAnnouncementsRoute({ searchParams }: AnnouncementsPageProps) {
  const resolved = await searchParams;
  const demoValue = Array.isArray(resolved?.demo) ? resolved?.demo[0] : resolved?.demo;
  return <NewsroomAnnouncementsPage demo={demoValue === "1"} />;
}
