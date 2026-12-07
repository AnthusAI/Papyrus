"use client";

import "aws-amplify/auth/enable-oauth-listener";
import { fetchAuthSession } from "aws-amplify/auth";
import { cognitoUserPoolsTokenProvider } from "aws-amplify/auth/cognito";
import { Amplify, type ResourcesConfig } from "aws-amplify";
import { CookieStorage, Hub } from "aws-amplify/utils";
import { useEffect } from "react";
import { assertSandboxAmplifyOutputsForDev } from "../lib/amplify-outputs-guard";
import amplifyOutputs from "papyrus-amplify-outputs";
import { getPublicNewsroomBasePath } from "../lib/newsroom-base-path";
import { prioritizeRedirectUrlsForOrigin } from "../lib/oauth-redirect-priority";
import { mcpResumePath } from "../lib/mcp/sign-in-resume";

let configured = false;

export function configureAmplifyClient() {
  if (configured) return;
  if (typeof window === "undefined") return;
  assertSandboxAmplifyOutputsForDev(amplifyOutputs as Record<string, unknown>);
  Amplify.configure(prioritizeCurrentOrigin(amplifyOutputs as ResourcesConfig), { ssr: true });
  applyClientTokenStorageForCurrentProtocol();
  configured = true;
  redirectLoopbackToLocalhost();
}

export function AmplifyClientProvider({ children }: Readonly<{ children: React.ReactNode }>) {
  useEffect(() => {
    configureAmplifyClient();
    const unsubscribe = Hub.listen("auth", ({ payload }) => {
      if (payload.event === "customOAuthState") {
        // Sign-in started from an MCP connection returns to its consent page in this same tab.
        const resume = mcpResumePath(payload.data);
        if (resume) window.location.replace(resume);
        return;
      }
      if (payload.event !== "signInWithRedirect_failure") return;
      const detail = extractAuthFailureDetail(payload.data);
      if (detail) {
        console.error("[PapyrusAuth] Google sign-in failed:", detail);
      }
    });

    const params = new URLSearchParams(window.location.search);
    const hasOAuthCallback = params.has("code") && params.has("state");
    const hasOAuthError = params.has("error");
    if (!hasOAuthCallback && !hasOAuthError) {
      return unsubscribe;
    }

    let cancelled = false;
    const syncSession = async () => {
      for (let attempt = 0; attempt < 8; attempt += 1) {
        if (cancelled) return;
        try {
          const session = await fetchAuthSession({ forceRefresh: attempt > 0 });
          if (session.tokens?.accessToken) return;
        } catch {
          // OAuth listener may still be completing the code exchange.
        }
        await new Promise((resolve) => window.setTimeout(resolve, 250));
      }
    };
    void syncSession();

    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  configureAmplifyClient();
  return children;
}

if (typeof window !== "undefined") {
  configureAmplifyClient();
}

function prioritizeCurrentOrigin(config: ResourcesConfig): ResourcesConfig {
  if (typeof window === "undefined") return config;
  const auth = (config as { auth?: { oauth?: Record<string, unknown> } }).auth;
  const oauth = auth?.oauth;
  if (!auth || !oauth) return config;
  const reorder = (urls: unknown) => {
    if (!Array.isArray(urls)) return urls;
    const strings = urls.filter((value): value is string => typeof value === "string");
    return prioritizeRedirectUrlsForOrigin(strings, window.location.origin, getPublicNewsroomBasePath());
  };
  return {
    ...config,
    auth: {
      ...auth,
      oauth: {
        ...oauth,
        redirect_sign_in_uri: reorder(oauth.redirect_sign_in_uri),
        redirect_sign_out_uri: reorder(oauth.redirect_sign_out_uri),
      },
    },
  } as ResourcesConfig;
}

function applyClientTokenStorageForCurrentProtocol(): void {
  if (typeof window === "undefined") return;
  if (window.location.protocol !== "http:") return;
  // Amplify's default SSR cookie store sets secure cookies, which browsers reject on http://localhost.
  cognitoUserPoolsTokenProvider.setKeyValueStorage(
    new CookieStorage({ sameSite: "lax", secure: false }),
  );
}

function redirectLoopbackToLocalhost(): void {
  if (typeof window === "undefined") return;
  const { protocol, hostname, port, pathname, search, hash } = window.location;
  if (hostname !== "127.0.0.1" && hostname !== "::1") return;
  const target = `${protocol}//localhost${port ? `:${port}` : ""}${pathname}${search}${hash}`;
  window.location.replace(target);
}

function extractAuthFailureDetail(error: unknown): string | null {
  if (!error) return null;
  if (typeof error === "string") return error;
  if (typeof error !== "object") return null;
  const record = error as Record<string, unknown>;
  const message = record.message;
  if (typeof message === "string" && message.trim()) return message;
  const nested = record.error;
  if (nested && nested !== error) return extractAuthFailureDetail(nested);
  return null;
}
