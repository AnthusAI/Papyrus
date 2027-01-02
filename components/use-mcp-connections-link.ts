"use client";

import amplifyOutputs from "papyrus-amplify-outputs";
import { useEffect, useState } from "react";
import { mcpConnectionsLinkVisible } from "../lib/mcp/connections-link";

/** True once the browser is on the origin that hosts MCP connection management; false while rendering on the server. */
export function useMcpConnectionsLink(): boolean {
  const [visible, setVisible] = useState(false);
  useEffect(() => { setVisible(mcpConnectionsLinkVisible(amplifyOutputs as Parameters<typeof mcpConnectionsLinkVisible>[0], window.location.origin)); }, []);
  return visible;
}
