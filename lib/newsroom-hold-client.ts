import { generateClient } from "aws-amplify/data";
import type { Schema } from "../amplify/data/resource";
import { parseNewsroomHoldState, type NewsroomHoldState } from "./newsroom-hold";

type HoldQuery = (args: Record<string, never>, options: { authMode: "userPool" }) => Promise<{ data?: unknown; errors?: unknown[] | null }>;

export async function fetchNewsroomHold(): Promise<NewsroomHoldState> {
  const query = generateClient<Schema>().queries.newsroomHold as unknown as HoldQuery;
  const response = await query({}, { authMode: "userPool" });
  if (response.errors?.length) throw new Error(`The newsroom hold could not be read: ${JSON.stringify(response.errors)}`);
  return parseNewsroomHoldState(response.data);
}
