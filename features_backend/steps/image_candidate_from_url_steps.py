"""Steps for features_backend/stories/image-candidate-from-url.feature.

The command line runs through ``grammar_cli.run`` and the hosted tools through the tools function's handler (``call_unified_tool`` underneath), both against one in-memory site. The
fetch is the real ``SafeFetcher``: a real TLS handshake and real HTTP to a local test server, with a fake resolver that names public addresses and a connection that goes to the test
server whatever address was checked. Nothing here calls the internet: a lookup of a name the resolver was not given fails the scenario. The image function is the real door
(``image_service.handle``) behind a fake of the site's GraphQL ``imageWrite`` field, so a fetch that ran anywhere else would fail the scenario.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import ipaddress
import json
import os
import shlex
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when
from PIL import Image

from features_backend.fixtures.tool_session import AGENT, connection_arguments
from papyrus_content import grammar_cli, user_auth_mode
from papyrus_content.image_service import handle
from papyrus_content.images.candidate_store import ItemCandidateStore
from papyrus_content.images.image_function import IMAGE_WRITE
from papyrus_content.images.profile_fakes import FakeBackend, profile_copy
from papyrus_content.images.safe_fetch import CLIENT_NAME, FetchRefused, SafeFetcher
from papyrus_content.picture_limits import MAX_PICTURE_BYTES

STAMP = "2026-12-11T18:00:00Z"
EDITOR = {"claims": {"name": "Edie Editor"}, "groups": ["editor"]}
CREDIT = "Photo: A. Person"
FIRST = "https://images.example/a.jpg"
ENVIRONMENT = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_SITE_HOST")
ALLOWED_REQUEST_HEADERS = {"host", "user-agent", "accept", "accept-encoding", "connection"}
CREATE = "images candidates create --story story-1 --image-type cover-photo"


def picture(width=160, height=90, *, fmt="JPEG", seed=1) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (30 + seed, 60, 90)).save(buffer, fmt)
    return buffer.getvalue()


class PictureServer:
    """A local https server that answers the paths its routes name, and keeps every request it received."""

    def __init__(self, directory: Path, names: list[str]):
        if shutil.which("openssl") is None:
            raise RuntimeError("These scenarios make a test certificate with the openssl command, which is not installed.")
        key, certificate = directory / "key.pem", directory / "certificate.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(certificate), "-days", "1", "-subj", "/CN=test",
                        "-addext", "subjectAltName=" + ",".join(f"DNS:{name}" for name in names)], check=True, capture_output=True)
        self.requests: list[dict] = []
        self.routes: dict = {}
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_GET(self):
                server.requests.append({"path": self.path, "headers": {name.lower(): value for name, value in self.headers.items()}})
                route = server.routes.get(self.path.split("?", 1)[0])
                try:
                    if route is None:
                        self.send_response(404)
                        self.send_header("Content-Type", "text/plain")
                        self.end_headers()
                        self.wfile.write(b"There is no such picture.")
                    else:
                        route(self)
                except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                    pass

            def log_message(self, *arguments):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(certificate), str(key))
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.client_context = ssl.create_default_context(cafile=str(certificate))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def answer(status: int, content_type: str, body: bytes):
    def route(handler):
        handler.send_response(status)
        handler.send_header("Content-Type", content_type)
        handler.end_headers()
        for start in range(0, len(body), 65536):
            handler.wfile.write(body[start:start + 65536])
    return route


def redirect(location: str):
    def route(handler):
        handler.send_response(302)
        handler.send_header("Location", location)
        handler.end_headers()
    return route


def silence(seconds: float):
    def route(handler):
        time.sleep(seconds)
    return route


class Site(FakeBackend):
    """The site's data API. ``imageWrite`` is answered by the real image-service door, which runs with this same data as its own role would."""

    def __init__(self, world, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.world = world

    def graphql(self, query, variables=None):
        assert query == IMAGE_WRITE, "the only GraphQL call these commands make is imageWrite"
        world = self.world
        world.door_calls.append({"op": variables["op"], "input": json.loads(variables["input"]), "actorKind": variables["actorKind"]})
        world.in_door = True
        try:
            envelope = handle({"fieldName": "imageWrite", "identity": EDITOR, "arguments": variables}, env={}, client_factory=lambda: self, files_factory=lambda built: built.document_files,
                              picture_fetcher=DoorFetcher(world))
        finally:
            world.in_door = False
        world.door_answers.append(envelope)
        return {"imageWrite": json.dumps(envelope)}


class DoorFetcher:
    """The image function's fetcher: the real one, wired to the test server. It refuses to run outside the image function."""

    def __init__(self, world):
        self.world = world

    def fetch(self, address):
        world = self.world
        assert world.in_door, "the fetch ran outside the image function"
        world.fetch_log.append(address)
        return SafeFetcher(resolve=world.resolve, connect=world.connect, tls_context=world.server.client_context, socket_seconds=world.socket_seconds, deadline_seconds=8).fetch(address)


def _world(context):
    if getattr(context, "url_world", None) is not None:
        return context.url_world
    directory = tempfile.TemporaryDirectory()
    context.add_cleanup(directory.cleanup)
    world = type("World", (), {})()
    world.directory = Path(directory.name)
    world.names, world.sequences, world.resolver_calls, world.connections = {}, {}, [], []
    world.door_calls, world.door_answers, world.fetch_log, world.in_door, world.socket_seconds = [], [], [], False, 3.0
    world.served, world.answer, world.status, world.out, world.err, world.handler = {}, None, None, "", "", None
    world.backend = Site(world, "ours", profile=profile_copy(), tenant_id="ours")
    world.store = ItemCandidateStore(world.backend, world.backend.document_files, now=lambda: STAMP)
    world.server = PictureServer(world.directory, ["images.example", "cdn.example", "flaky.example", "mixed.example", "intranet.example"])
    context.add_cleanup(world.server.stop)

    def resolve(host):
        world.resolver_calls.append(host)
        try:
            return [str(ipaddress.ip_address(host))]
        except ValueError:
            pass
        if host in world.sequences:
            answers = world.sequences[host]
            return list(answers.pop(0) if len(answers) > 1 else answers[0])
        if host not in world.names:
            raise FetchRefused(f"The host {host} could not be found.")
        return list(world.names[host])

    def connect(address, port, timeout):
        world.connections.append(address)
        return socket.create_connection(("127.0.0.1", world.server.port), timeout=timeout)

    world.resolve, world.connect = resolve, connect
    world.baseline_writes = len(world.backend.writes)
    context.url_world = world
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("PAPYRUS_", "AWS_"))}
    environment["PAPYRUS_PROVENANCE"] = json.dumps({"actorKind": "person"})
    patcher = patch.dict(os.environ, environment, clear=True)
    patcher.start()
    context.add_cleanup(patcher.stop)
    real_getaddrinfo = socket.getaddrinfo

    def numeric_only(host, *arguments, **keywords):
        try:
            ipaddress.ip_address(host)
        except ValueError:
            raise AssertionError(f"No scenario calls the internet: {host!r} was looked up.") from None
        return real_getaddrinfo(host, *arguments, **keywords)

    for target, name, value in ((user_auth_mode, "iam_requested", lambda: False), (socket, "getaddrinfo", numeric_only)):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)
    return world


def _hosted(context):
    world = _world(context)
    if world.handler is None:
        saved = {key: os.environ.get(key) for key in ENVIRONMENT}
        for key in ENVIRONMENT:
            os.environ.pop(key, None)
        os.environ.update({"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", "PAPYRUS_SITE_HOST": "news.example"})
        context.add_cleanup(lambda: [os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value) for key, value in saved.items()])
        path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"
        spec = importlib.util.spec_from_file_location("papyrus_mcp_handler_from_url", path)
        world.handler = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(world.handler)
        world.handler.UserPoolClient = lambda endpoint, token, tenant: world.backend
    return world


def ask(context, command):
    world = _hosted(context)
    tokens = shlex.split(command)
    world.last_address = tokens[tokens.index("--url") + 1] if "--url" in tokens else None
    principal = {"kind": "staff", "subject": "cli", "idToken": "token"}
    result = world.handler.handler({"operation": "call", "principal": principal, "name": "papyrus_write", "arguments": connection_arguments({"command": command}, AGENT)}, None)
    world.answer = result["structuredContent"]
    return world.answer


def run_cli(context, line, backend=None):
    world = _world(context)
    out, err = io.StringIO(), io.StringIO()
    here = os.getcwd()
    os.chdir(world.directory)
    try:
        with redirect_stderr(err):
            status = grammar_cli.run([*shlex.split(line)[1:], "--json"], client=backend or world.backend, out=out, err=err)
    finally:
        os.chdir(here)
    try:
        answer_ = json.loads(out.getvalue())
    except ValueError:
        answer_ = {"ok": False, "error": {"message": err.getvalue()}}
    if backend is None:
        world.status, world.out, world.err, world.answer = status, out.getvalue(), err.getvalue(), answer_
    return status, answer_


def candidates(world, backend=None, store=None):
    backend = backend or world.backend
    store = store or world.store
    return [store.get_candidate(row["slug"].removeprefix("image-candidate-")) for row in backend.items if row.get("type") == "image-candidate" and row.get("versionState") == "current"]


def stored_pictures(world):
    return [path for path in world.backend.document_bodies if "/image-candidate-file/" in path]


def nothing_fetched_or_stored(world):
    assert not world.server.requests and not world.connections, (world.server.requests, world.connections)
    assert not stored_pictures(world) and not candidates(world) and not world.backend.media_assets and len(world.backend.writes) == world.baseline_writes


def command_for(address, *, credit=True, extra=""):
    return f"{CREATE} --url {address}" + (f" --credit '{CREDIT}'" if credit else "") + (f" {extra}" if extra else "")


@given("an editor signed in to the site, with no AWS credentials")
def signed_in(context):
    _world(context)
    assert not [key for key in os.environ if key.startswith("AWS_")], "the scenarios run with no AWS credentials in the environment"


@given('the site has a Story "{lineage}"')
def site_story(context, lineage):
    _world(context).backend.add_story(lineage)


@given('another site has a Story "{lineage}"')
def other_story(context, lineage):
    _world(context).backend.add_story(lineage)["tenantId"] = "theirs"


@given("these names resolve")
def names_resolve(context):
    world = _world(context)
    for row in context.table:
        world.names[row["name"]] = [address.strip() for address in row["addresses"].split(",")]


@given('the picture server serves a JPEG at "{path}"')
def serves_jpeg(context, path):
    world = _world(context)
    world.served[path] = picture(seed=1)
    world.server.routes[path] = answer(200, "image/jpeg", world.served[path])


@given('the picture server serves a JPEG labelled "{label}" at "{path}"')
def serves_labelled(context, label, path):
    world = _world(context)
    world.served[path] = picture(seed=1)
    world.server.routes[path] = answer(200, label, world.served[path])


@given('the picture server serves a darker JPEG of the same shape at "{path}"')
def serves_darker(context, path):
    world = _world(context)
    world.served[path] = picture(seed=9)
    world.server.routes[path] = answer(200, "image/jpeg", world.served[path])


@given('the picture server answers with {kind} at "{path}"')
def serves_kind(context, kind, path):
    world = _world(context)
    bodies = {"a body larger than the limit": ("image/png", b"\x89PNG\r\n\x1a\n" + b"0" * (MAX_PICTURE_BYTES + 1)),
              "an HTML page": ("text/html", b"<!doctype html><html><body>Not a picture.</body></html>"),
              'an HTML page labelled "image/jpeg"': ("image/jpeg", b"<!doctype html><html><body>Not a picture.</body></html>"),
              "an SVG": ("image/svg+xml", b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><script>alert(1)</script></svg>'),
              "an empty body": ("image/jpeg", b""),
              "a PNG that is cut short": ("image/png", picture(fmt="PNG")[:60]),
              "a picture wider than 16383 pixels": ("image/png", picture(16384, 1, fmt="PNG"))}
    content_type, body = bodies[kind]
    world.server.routes[path] = answer(200, content_type, body)


@given('the picture server answers {status:d} at "{path}"')
def answers_status(context, status, path):
    _world(context).server.routes[path] = answer(status, "text/plain", b"Please respect our User-Agent policy.")


@given('the picture server does not answer at "{path}"')
def does_not_answer(context, path):
    world = _world(context)
    world.server.routes[path] = silence(2.0)
    world.socket_seconds = 0.4


@given('"{source}" redirects to "{target}"')
def redirects(context, source, target):
    _world(context).server.routes["/" + source.split("/", 3)[3]] = redirect(target)


@given('the resolver answers a public address first and a private address afterwards for "{host}"')
def resolver_changes(context, host):
    _world(context).sequences[host] = [["93.184.217.1"], ["10.0.0.9"]]


@given('an agent has brought in "{address}" on the hosted tools')
def brought_in_already(context, address):
    world = _hosted(context)
    ask(context, command_for(address))
    assert world.answer["ok"], world.answer
    world.first_command = command_for(address)
    [world.hosted_candidate] = candidates(world)


@when('an agent runs "{line}" on the hosted tools')
def agent_runs(context, line):
    _hosted(context)
    ask(context, line)


@when("I give the address {address}")
def give_address(context, address):
    _hosted(context)
    ask(context, command_for(address))


@when("I give the first address")
def give_first(context):
    _hosted(context)
    ask(context, command_for(FIRST))


@when("I give an address with no --credit")
def give_no_credit(context):
    _hosted(context)
    ask(context, command_for(FIRST, credit=False))


@when("I add --dry-run")
def add_dry_run(context):
    _hosted(context)
    ask(context, command_for(FIRST, extra="--dry-run"))


@when('I run the same command with "papyrus"')
def same_command_with_papyrus(context):
    world = _world(context)
    other = Site(world, "ours", profile=profile_copy(), tenant_id="ours")
    other.add_story("story-1")
    world.cli_backend = other
    world.cli_store = ItemCandidateStore(other, other.document_files, now=lambda: STAMP)
    world.cli_status, world.cli_answer = run_cli(context, "papyrus " + world.first_command, backend=other)


def refusal_text(world):
    return json.dumps(world.answer)


@then('a candidate with origin "{origin}" exists with that credit and source address')
def candidate_exists(context, origin):
    world = _world(context)
    assert world.answer["ok"], world.answer
    [candidate] = candidates(world)
    provenance = candidate["provenance"]
    assert candidate["origin"] == origin == provenance["origin"], candidate
    assert provenance["credit"] == CREDIT and provenance["sourceUrl"] == world.last_address and provenance["ours"] is False, provenance
    assert candidate["sha256"] == provenance["sha256"] and candidate["sha256"] in {hashlib.sha256(body).hexdigest() for body in world.served.values()}, candidate


@then('its file is under the private candidate prefix and nothing was written under "{prefix}"')
def private_file(context, prefix):
    world = _world(context)
    paths = list(world.backend.document_bodies)
    assert len(stored_pictures(world)) == 1 and all(path.startswith("newsroom/payloads/") for path in paths) and not any(path.startswith(prefix) for path in paths), paths
    assert not world.backend.media_assets and not [write for write in world.backend.writes if write[1] == "MediaAsset"]


@then('it records the person, "{through}" and the agent\'s name')
def records_person(context, through):
    world = _world(context)
    [candidate] = candidates(world)
    provenance = candidate["provenance"]
    assert provenance["addedBy"] == "Edie Editor" and provenance["addedByKind"] == "agent" and provenance["through"] == through, provenance
    assert provenance["agent"]["agentProduct"] == AGENT["agentProduct"] and provenance["agent"]["modelName"] == AGENT["modelName"], provenance


@then("the fetch was made by the image function and not by the tools function")
def made_by_image_function(context):
    world = _world(context)
    assert [call["op"] for call in world.door_calls] == ["image_candidate_add"] and world.fetch_log == [FIRST], (world.door_calls, world.fetch_log)
    assert world.door_calls[0]["input"]["url"] == FIRST and world.door_calls[0]["actorKind"] == "agent" and world.door_answers[0]["ok"], world.door_calls


@then("the server saw no cookie, credential or forwarded header and a plain client name")
def plain_requests(context):
    world = _world(context)
    assert world.server.requests, "the server was asked"
    for request in world.server.requests:
        headers = request["headers"]
        assert set(headers) <= ALLOWED_REQUEST_HEADERS, headers
        assert headers["user-agent"] == CLIENT_NAME and not any(name in headers for name in ("cookie", "authorization", "referer", "x-forwarded-for", "forwarded")), headers


@then("the candidate is the same one")
def same_candidate(context):
    world = _world(context)
    assert world.cli_status == 0 and world.cli_answer["ok"], (world.cli_status, world.cli_answer)
    [made] = candidates(world, world.cli_backend, world.cli_store)

    def comparable(candidate):
        copy = json.loads(json.dumps(candidate))
        copy.pop("createdAt", None)
        for name in ("addedAt", "addedBy", "addedByKind", "agent", "through"):
            copy["provenance"].pop(name, None)
        return copy
    assert made["id"] == world.hosted_candidate["id"] and comparable(made) == comparable(world.hosted_candidate), (made, world.hosted_candidate)
    assert made["provenance"]["through"] == "cli" and world.hosted_candidate["provenance"]["through"] == "mcp"
    assert made["provenance"]["addedByKind"] == "person" and made["provenance"]["addedBy"] == "Edie Editor", made["provenance"]


@then('the candidate has a dark twin that was fetched from "{address}"')
def dark_twin(context, address):
    world = _world(context)
    assert world.answer["ok"], world.answer
    [candidate] = candidates(world)
    assert candidate["darkFilePath"] and candidate["provenance"]["darkSourceUrl"] == address and len(stored_pictures(world)) == 2, candidate
    assert candidate["darkSha256"] == hashlib.sha256(world.served["/a.dark.jpg"]).hexdigest() and world.answer["result"]["darkTwin"] is True, candidate


@then('it is refused with "{code}" and nothing is fetched or stored')
def refused_nothing(context, code):
    world = _world(context)
    assert not world.answer["ok"] and world.answer["error"]["code"] == code, world.answer
    nothing_fetched_or_stored(world)


@then("it is refused and the second address is never requested")
def second_never_requested(context):
    world = _world(context)
    assert not world.answer["ok"] and world.answer["error"]["code"] == "invalid_argument", world.answer
    assert [request["path"] for request in world.server.requests] == ["/a.jpg"] and world.connections == ["93.184.216.34"], (world.server.requests, world.connections)
    assert not stored_pictures(world) and not candidates(world)


@then("it is refused naming a loop and the server was asked once for each address")
def loop_refused(context):
    world = _world(context)
    assert not world.answer["ok"] and "loop" in refusal_text(world), world.answer
    assert [request["path"] for request in world.server.requests] == ["/a.jpg", "/b.jpg"], world.server.requests
    assert not stored_pictures(world) and not candidates(world)


@then("it is refused naming the limit of {limit:d} redirects and no candidate exists")
def too_many_redirects(context, limit):
    world = _world(context)
    assert not world.answer["ok"] and f"more than {limit} times" in refusal_text(world), world.answer
    assert len(world.server.requests) == limit + 1 and "/e.jpg" not in [request["path"] for request in world.server.requests], world.server.requests
    assert not stored_pictures(world) and not candidates(world)


@then('the connections went to "{first}" and then "{second}"')
def connections_went(context, first, second):
    assert _world(context).connections == [first, second], _world(context).connections


@then("the connection goes to the first address only")
def first_address_only(context):
    world = _world(context)
    assert world.answer["ok"], world.answer
    assert world.connections == ["93.184.217.1"] and world.resolver_calls.count("flaky.example") == 1, (world.connections, world.resolver_calls)
    assert len(candidates(world)) == 1


@then("it is refused naming {reason}, nothing was stored and no candidate exists")
def refused_naming(context, reason):
    world = _world(context)
    words = {"the size limit": "larger than the size limit", "the type read from the bytes": "read from the bytes", "SVG": "SVG is not taken from a web address", "an empty body": "no body",
             "a picture that does not decode": "does not decode", "the side limit": "a side may be at most 16383", "a timeout": "timed out", "the status 404": "404"}[reason]
    assert not world.answer["ok"] and world.answer["error"]["code"] == "invalid_argument" and words in refusal_text(world), (words, world.answer)
    assert not stored_pictures(world) and not [row for row in world.backend.document_attachments if row.get("role") == "image_candidate_file"]
    assert not candidates(world) and not world.backend.media_assets
    assert world.door_answers and world.door_answers[-1]["error"]["code"] == "invalid_input", world.door_answers


@then('it is refused saying the host refused the fetch and naming "{command}" with "{file_flag}" and "{request}", with nothing stored and no candidate')
def host_refused(context, command, file_flag, request):
    world = _world(context)
    text = refusal_text(world)
    assert not world.answer["ok"] and "host refused the server's fetch" in text and command in text and file_flag in text and request in text, world.answer
    assert not stored_pictures(world) and not candidates(world) and not world.backend.media_assets


@then("it is refused saying a picture from the web needs a credit, and nothing is fetched or stored")
def credit_needed(context):
    world = _world(context)
    assert not world.answer["ok"] and "A picture from the web needs a credit" in refusal_text(world), world.answer
    nothing_fetched_or_stored(world)


@then("it is refused saying the picture cannot be marked ours, and nothing is fetched or stored")
def not_ours(context):
    world = _world(context)
    assert not world.answer["ok"] and "cannot be marked ours" in refusal_text(world), world.answer
    nothing_fetched_or_stored(world)


@then('the hosted tools answer "{code}" and nothing is fetched or stored')
def answer_and_nothing(context, code):
    world = _world(context)
    assert not world.answer["ok"] and world.answer["error"]["code"] == code, world.answer
    assert not world.server.requests and not world.connections and not world.fetch_log and not stored_pictures(world) and not candidates(world)


@then("there is one stored picture and one candidate for {lineage}")
def one_and_one(context, lineage):
    world = _world(context)
    assert world.answer["ok"], world.answer
    assert len(stored_pictures(world)) == 1 and len(candidates(world)) == 1 and len(world.server.requests) == 2, (stored_pictures(world), world.server.requests)
    [candidate] = candidates(world)
    assert world.store.get_round(candidate["roundId"])["target"] == {"kind": "story", "lineageId": lineage}


@then("nothing is fetched and the answer names the address and the candidate prefix")
def dry_run_answer(context):
    world = _world(context)
    assert world.answer["ok"], world.answer
    result = world.answer["result"]
    assert result["dryRun"] is True and result["wouldFetch"] == [FIRST] and result["candidatePrefix"] == "newsroom/image-candidates/uploads/story/story-1/", result
    assert not world.door_calls and not world.server.requests and not world.connections and not world.resolver_calls
    assert not stored_pictures(world) and not candidates(world) and len(world.backend.writes) == world.baseline_writes
