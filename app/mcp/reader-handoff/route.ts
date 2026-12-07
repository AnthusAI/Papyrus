import { readerHandoffRoute } from "@/lib/mcp/reader-handoff-site";
export const dynamic = "force-dynamic";
export const GET = (request: Request) => readerHandoffRoute(request);
