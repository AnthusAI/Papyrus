// Component rules only (no reset, no theme): the Cyclotron review control and status widget.
import "cyclotron/styles/components.css";
import { NewsroomClientShell } from "../../components/newsroom-client-shell";
import { loadStoryFixtureJson } from "../../lib/local-preview-feed-fixture";
import { storyFixtureScript } from "../../lib/local-preview-story-fixture";

export default function NewsroomLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const shell = <NewsroomClientShell>{children}</NewsroomClientShell>;
  const storyFixture = loadStoryFixtureJson();   // null except in the local preview
  return storyFixture ? <><script dangerouslySetInnerHTML={{ __html: storyFixtureScript(storyFixture) }} />{shell}</> : shell;
}
