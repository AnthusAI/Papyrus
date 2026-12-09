import { connectionsRoute } from "@/lib/mcp/connections-site";
export const dynamic = "force-dynamic";
export const GET = (request: Request) => connectionsRoute("page", request);
export const POST = (request: Request) => connectionsRoute("disconnect", request);
