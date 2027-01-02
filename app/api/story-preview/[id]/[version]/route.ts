import type { NextRequest } from "next/server";
import { servePendingStoryReview } from "@/lib/server-pending-story-preview";

export const dynamic = "force-dynamic";
export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string; version: string }> }) {
  return servePendingStoryReview(request, await params, "publication");
}
