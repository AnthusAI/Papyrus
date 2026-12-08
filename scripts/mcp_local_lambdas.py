"""Local stand-ins for the two private Lambdas behind the hosted MCP server, for `npm run mcp:dev`.

The site's Next app talks to AWS in exactly three places: it invokes the grant function, it invokes the tools function, and it reads the
consent-sealing secret from SSM. The AWS SDK honours AWS_ENDPOINT_URL_LAMBDA and AWS_ENDPOINT_URL_SSM, so this one process answers all three on
a loopback port and the Next routes run unchanged.

The handlers are the deployed ones, not copies: amplify/functions/mcp-oauth/handler.py (real Grants logic) with an in-memory store in place of
DynamoDB and KMS, and amplify/functions/mcp-tools/handler.py (the same `papyrus` grammar the CLI runs) against the site's GraphQL API with the
ID token the grant carries. Nothing here creates or changes an AWS resource.

POST /dev/token mints a connected agent's access token without a browser, so a script can call the MCP endpoint in seconds.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
import json
import os
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
OAUTH_DIR = ROOT / "amplify" / "functions" / "mcp-oauth"
TOOLS_DIR = ROOT / "amplify" / "functions" / "mcp-tools"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(OAUTH_DIR))

import grants as g  # noqa: E402  (the deployed grant logic)


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MemoryStore:
    """The grant store's contract (grants.Store) with the same compare-and-swap rules, held in memory. A restart forgets every grant."""

    def __init__(self):
        self.rows, self.spent, self.lock = {}, set(), threading.Lock()

    def create(self, key, value):
        with self.lock:
            if key in self.rows:
                return False
            self.rows[key] = copy.deepcopy(value)
            return True

    def get(self, key):
        with self.lock:
            return copy.deepcopy(self.rows.get(key))

    def replace(self, key, version, value):
        with self.lock:
            if key not in self.rows or self.rows[key]["version"] != version:
                return False
            self.rows[key] = copy.deepcopy(value)
            return True

    def rotate(self, key, version, value, spent):
        with self.lock:
            if self.rows[key]["version"] != version or (key, spent) in self.spent:
                return False
            self.rows[key] = copy.deepcopy(value)
            self.spent.add((key, spent))
            return True

    def is_spent(self, key, spent):
        return (key, spent) in self.spent

    def query_owner(self, owner, limit, cursor):
        with self.lock:
            rows = sorted(((k, copy.deepcopy(v)) for k, v in self.rows.items() if v.get("owner") == owner), key=lambda kv: -kv[1]["approved"])
        return rows[:limit], None


def dev_id_token(subject: str) -> str:
    """An unsigned stand-in for a Cognito ID token. The tools function reads its claims and never checks the signature (the CMS does that), so
    it is enough for the commands that do not need the site's API. A real backend needs a real token: PAPYRUS_MCP_DEV_SITE or PAPYRUS_MCP_DEV_ID_TOKEN."""
    part = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()
    return f"{part({'alg': 'none'})}.{part({'sub': subject, 'cognito:groups': ['admin', 'editor'], 'exp': int(time.time()) + 86400})}."


def signed_in_site(host: str):
    """The site this developer is signed in to with `papyrus login <host>`: its GraphQL endpoint and a current ID token, so the tools run as them."""
    from papyrus_content.cli_user_auth import load_registry, session_for, site_host
    config = next((site for site in load_registry() if host in (site_host(site), site.publication)), None)
    if config is None:
        raise SystemExit(f"PAPYRUS_MCP_DEV_SITE={host}: no signed-in site by that name. Run `papyrus login {host}` first.")
    return config, lambda: session_for(config).headers(config.graphql_endpoint)["Authorization"].removeprefix("Bearer ").strip()


class StandIns:
    def __init__(self, origin: str, sealing_secret: str):
        self.origin, self.sealing_secret = origin, sealing_secret
        self.store = MemoryStore()
        # Real backend: tools run against this site's API as the signed-in developer. Otherwise the endpoint is a placeholder and only commands that need no data run.
        self.site_token = None
        if os.environ.get("PAPYRUS_MCP_DEV_SITE"):
            config, self.site_token = signed_in_site(os.environ["PAPYRUS_MCP_DEV_SITE"])
            os.environ["PAPYRUS_GRAPHQL_ENDPOINT"] = config.graphql_endpoint
        self.oauth = load(OAUTH_DIR / "handler.py", "mcp_oauth_handler")
        self.oauth.DynamoGrantStore = lambda *args: self.store          # the deployed handler, with memory for DynamoDB and KMS
        self.oauth.boto3 = SimpleNamespace(client=lambda *args, **kwargs: None)   # this module's name only: never the shared boto3
        self.tools = load(TOOLS_DIR / "handler.py", "mcp_tools_handler")
        for key, value in {"MCP_ORIGIN": origin, "MCP_GRANT_TABLE": "local", "MCP_KMS_KEY": "local"}.items():
            os.environ.setdefault(key, value)

    def mint(self) -> dict:
        """What a connected agent holds after approving: a real grant issued and exchanged through the deployed Grants code."""
        client, redirect, resource = "mcp-dev", "http://127.0.0.1:1/callback", f"{self.origin}/api/mcp"
        verifier = g.token()
        subject = os.environ.get("PAPYRUS_MCP_DEV_SUBJECT", "local-dev-editor")
        id_token = os.environ.get("PAPYRUS_MCP_DEV_ID_TOKEN") or (self.site_token and self.site_token()) or dev_id_token(subject)
        grants = g.Grants(self.store, self.origin)
        code = grants.issue_code(client=client, redirect=redirect, resource=resource, challenge=g.pkce(verifier),
                                 principal={"kind": "staff", "subject": subject, "accessToken": "local-access", "idToken": id_token},
                                 upstream_expiry=int(time.time()) + 3600, transaction_id=g.token())
        return grants.exchange(code, client=client, redirect=redirect, resource=resource, verifier=verifier)


def serve(port: int, origin: str, secret: str) -> None:
    stand_ins = StandIns(origin, secret)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            print("[mcp-local] " + fmt % args, flush=True)

        def reply(self, status: int, body: object, headers: dict[str, str] | None = None, content_type="application/json"):
            data = json.dumps(body, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.reply(200, {"ok": True}) if self.path == "/health" else self.reply(404, {})

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            path = urllib.parse.unquote(self.path)
            if path == "/dev/token":
                return self.reply(200, stand_ins.mint())
            if self.headers.get("X-Amz-Target") == "AmazonSSM.GetParameter":
                name = json.loads(body).get("Name", "")
                return self.reply(200, {"Parameter": {"Name": name, "Type": "SecureString", "Value": secret}}, content_type="application/x-amz-json-1.1")
            if path.startswith("/2015-03-31/functions/") and path.endswith("/invocations"):
                function = path.split("/")[3]
                handler = stand_ins.oauth.handler if function.endswith("mcp-oauth") else stand_ins.tools.handler if function.endswith("mcp-tools") else None
                if handler is None:
                    return self.reply(404, {"message": f"Function not found: {function}"})
                try:
                    return self.reply(200, handler(json.loads(body), None))
                except Exception as error:   # the deployed function would report FunctionError; show why here
                    print(f"[mcp-local] {function} raised {type(error).__name__}: {error}", flush=True)
                    return self.reply(200, {"errorType": type(error).__name__, "errorMessage": str(error)}, {"X-Amz-Function-Error": "Unhandled"})
            self.reply(404, {"message": "not found"})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"[mcp-local] grant, tools and SSM stand-ins on http://127.0.0.1:{port} for {origin}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    serve(int(sys.argv[1]), sys.argv[2], sys.argv[3])
