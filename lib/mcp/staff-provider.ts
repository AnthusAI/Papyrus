import type { StaffProvider } from "./oauth-http";

export type CognitoStaffProviderOptions = {
  /** Hosted UI host name, for example the `auth.oauth.domain` value in the Amplify outputs. */
  domain: string;
  /** The dedicated MCP app client; it is never the browser console's client. */
  clientId: string; redirectUri: string;
};

/**
 * Renewable staff sign-in: authorization code with PKCE at the Google-only hosted UI, using the reviewed `papyrus-mcp-staff` client and
 * `/mcp/callback`. The CMS only builds the authorization URL; the private grant service exchanges the code and verifies the tokens.
 * Off unless the site opts in.
 *
 * `prompt=login` asks Cognito for a fresh sign-in. Pools on managed login honour it (and pass it to Google); the classic hosted UI ignores it
 * and reuses its one-hour browser session, which the grant service's freshness window allows for.
 */
export function cognitoStaffProvider(config: CognitoStaffProviderOptions): StaffProvider {
  const base = `https://${config.domain}`;
  return {
    start({ state, nonce, challenge }) {
      const url = new URL("/oauth2/authorize", base);
      for (const [key, value] of Object.entries({ response_type: "code", client_id: config.clientId, redirect_uri: config.redirectUri, scope: "openid email profile",
        identity_provider: "Google", prompt: "login", state, nonce, code_challenge: challenge, code_challenge_method: "S256" })) url.searchParams.set(key, value);
      return url.href;
    },
  };
}
