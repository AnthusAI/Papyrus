import { NewsroomIssuePage } from "../../../../components/newsroom-issue-page";

export const dynamic = "force-dynamic";

type IssuePageProps = { searchParams?: Promise<{ demo?: string | string[]; issue?: string | string[] }> };

/** A weekly issue as a Story (PPY-2c29e5): the panel beside the body. `?issue=` reads the site's issue; `?demo=1` is the demo. */
export default async function NewsroomIssueRoute({ searchParams }: IssuePageProps) {
  const resolved = await searchParams;
  const demoValue = Array.isArray(resolved?.demo) ? resolved?.demo[0] : resolved?.demo;
  const issue = Array.isArray(resolved?.issue) ? resolved?.issue[0] : resolved?.issue;
  return <NewsroomIssuePage demo={demoValue === "1"} issue={issue ?? null} />;
}
