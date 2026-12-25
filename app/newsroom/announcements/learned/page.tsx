import { NewsroomLearnedRulesPage } from "../../../../components/newsroom-learned-rules-page";

export const dynamic = "force-dynamic";

type LearnedRulesPageProps = { searchParams?: Promise<{ demo?: string | string[] }> };

/** What the drafter learned from people's edits (PPY-e705a8): the rules and examples it reads, how each is doing, and the switch for each. */
export default async function NewsroomLearnedRulesRoute({ searchParams }: LearnedRulesPageProps) {
  const resolved = await searchParams;
  const demoValue = Array.isArray(resolved?.demo) ? resolved?.demo[0] : resolved?.demo;
  return <NewsroomLearnedRulesPage demo={demoValue === "1"} />;
}
