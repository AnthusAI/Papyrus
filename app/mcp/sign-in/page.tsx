"use client";

import { signInWithRedirect } from "aws-amplify/auth";
import { useEffect, useState } from "react";
import { configureAmplifyClient } from "../../../components/amplify-client-provider";
import { MCP_RESUME_PATH, MCP_RESUME_STATE } from "../../../lib/mcp/sign-in-resume";

/** Starts the newsroom's normal Google sign-in in this tab and returns to MCP consent when it completes. */
export default function McpSignInPage() {
  const [failed, setFailed] = useState(false);
  const start = async () => {
    configureAmplifyClient();
    setFailed(false);
    try {
      await signInWithRedirect({ provider: "Google", customState: MCP_RESUME_STATE });
    } catch (error) {
      // Already signed in here: the consent page can use that session directly.
      if (error instanceof Error && error.name === "UserAlreadyAuthenticatedException") window.location.replace(MCP_RESUME_PATH);
      else setFailed(true);
    }
  };
  useEffect(() => { void start(); }, []);
  return (
    <main style={{ maxWidth: 480, margin: "4rem auto", padding: "0 16px" }}>
      <h1>Sign in to continue</h1>
      {failed
        ? <><p>Sign-in could not be started.</p><button onClick={() => void start()}>Try again</button></>
        : <p>Opening the newsroom sign-in. You will return to this connection in this tab.</p>}
    </main>
  );
}
