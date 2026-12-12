import { NewsroomIssuePage } from "../../../components/newsroom-issue-page";

export const dynamic = "force-dynamic";

type IssuePageProps = { searchParams?: Promise<{ demo?: string | string[] }> };

/** A weekly issue as a Story (PPY-2c29e5): the panel beside the body. Until the console reads the issue from the site, only the demo (`?demo=1`) is served. */
export default async function NewsroomIssueRoute({ searchParams }: IssuePageProps) {
  const resolved = await searchParams;
  const demoValue = Array.isArray(resolved?.demo) ? resolved?.demo[0] : resolved?.demo;
  return <NewsroomIssuePage demo={demoValue === "1"} />;
}
