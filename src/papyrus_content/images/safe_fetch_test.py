"""The safe fetch's address rules, and that bringing a picture in through the image-service door imports only what that function carries (PPY-24a00d).

The fetch itself, against a local https server and a fake resolver, is features_backend/stories/image-candidate-from-url.feature.
"""
from __future__ import annotations

import importlib.metadata
import subprocess
import sys
from pathlib import Path

import pytest

import papyrus_content

from papyrus_content.images import safe_fetch
from papyrus_content.images.safe_fetch import FetchRefused, SafeFetcher, check_address_text, refused_range

SOURCE = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("address", [
    "0.0.0.0", "0.255.255.255", "10.0.0.5", "10.255.255.255", "100.64.0.1", "100.127.255.255", "127.0.0.1", "127.255.255.254", "169.254.169.254", "169.254.0.1", "172.16.0.1", "172.31.255.255",
    "192.0.0.1", "192.0.2.7", "192.88.99.1", "192.168.1.1", "198.18.0.1", "198.19.255.255", "198.51.100.1", "203.0.113.9", "224.0.0.1", "239.255.255.255", "240.0.0.1", "255.255.255.255",
    "::", "::1", "::ffff:127.0.0.1", "::ffff:10.0.0.5", "::ffff:169.254.169.254", "64:ff9b::7f00:1", "64:ff9b::808:808", "100::1", "2001::1", "2001:db8::1", "2002:7f00:1::1", "fc00::1", "fd00::1",
    "fe80::1", "fe80::1%eth0", "fec0::1", "ff02::1",
])
def test_an_address_that_is_not_public_is_refused(address):
    assert refused_range(address) is not None


@pytest.mark.parametrize("address", ["93.184.216.34", "8.8.8.8", "1.1.1.1", "172.15.255.255", "172.32.0.1", "100.63.255.255", "100.128.0.1", "2606:2800:220:1::1", "::ffff:8.8.8.8"])
def test_a_public_address_is_fetched(address):
    assert refused_range(address) is None


@pytest.mark.parametrize("address", [
    "http://images.example/a.jpg", "ftp://images.example/a.jpg", "images.example/a.jpg", "//images.example/a.jpg", "https:///a.jpg", "https://user@images.example/a.jpg",
    "https://user:secret@images.example/a.jpg", "https://images.example:8443/a.jpg", "https://127.0.0.1/a.jpg", "https://[::1]/a.jpg", "https://[::ffff:10.0.0.5]/a.jpg",
    "https://169.254.169.254/latest/meta-data/", "https://images.example:notaport/a.jpg",
])
def test_an_address_that_cannot_be_fetched_is_refused_before_the_network_is_asked(address):
    with pytest.raises(FetchRefused):
        check_address_text(address)


def test_an_https_address_with_a_name_or_a_public_number_passes_the_text_check():
    assert check_address_text("https://images.example/a.jpg?size=large").hostname == "images.example"
    assert check_address_text("https://93.184.216.34:443/a.jpg").hostname == "93.184.216.34"


def test_a_name_with_any_private_address_is_refused_and_nothing_is_connected():
    connected = []
    fetcher = SafeFetcher(resolve=lambda host: ["93.184.216.34", "10.0.0.6"], connect=lambda *arguments: connected.append(arguments))
    with pytest.raises(FetchRefused, match="resolves to 10.0.0.6"):
        fetcher.fetch("https://mixed.example/a.jpg")
    assert not connected


def test_the_client_name_carries_the_installed_version_and_a_contact_address():
    assert safe_fetch.CLIENT_NAME == f"PapyrusPictureFetch/{importlib.metadata.version('papyrus-newsroom')} (+https://p.apyr.us/)"


def test_a_bundle_without_the_installed_distribution_names_the_source_version(monkeypatch):
    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)
    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert safe_fetch.client_name() == f"PapyrusPictureFetch/{papyrus_content.__version__} (+https://p.apyr.us/)"


class _Answers:
    def __init__(self, status, reason):
        self.status, self.reason = status, reason

    def getheader(self, name):
        return None

    def read(self, count=-1):
        return b""


class _Connection:
    def __init__(self, status, reason):
        self._answer = _Answers(status, reason)

    def request(self, *arguments, **keywords):
        pass

    def getresponse(self):
        return self._answer

    def close(self):
        pass


@pytest.mark.parametrize("status, reason", [(429, "Too Many Requests"), (403, "Forbidden")])
def test_a_host_that_refuses_the_fetch_says_how_to_add_the_picture_instead(status, reason):
    fetcher = SafeFetcher(resolve=lambda host: ["93.184.216.34"])
    fetcher._connection = lambda host, addresses: _Connection(status, reason)
    with pytest.raises(FetchRefused) as refusal:
        fetcher.fetch("https://upload.example/a.jpg")
    text = str(refusal.value)
    assert f"host refused the server's fetch (it answered {status} {reason})" in text
    assert "papyrus images candidates create ... --file <path>" in text and "`files request`" in text


def test_another_failing_status_keeps_the_plain_message():
    fetcher = SafeFetcher(resolve=lambda host: ["93.184.216.34"])
    fetcher._connection = lambda host, addresses: _Connection(404, "Not Found")
    with pytest.raises(FetchRefused, match="The server answered 404 Not Found, not the picture."):
        fetcher.fetch("https://upload.example/a.jpg")


DOOR_PROBE = r'''
import io, json, sys
ALLOWED = set(sys.stdlib_module_names) | {"boto3", "botocore", "s3transfer", "jmespath", "dateutil", "urllib3", "six", "papyrus_content", "yaml", "PIL"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in ALLOWED and not name.startswith("_"):
            raise ModuleNotFoundError(f"No module named '{name}'", name=name)
sys.meta_path.insert(0, Block())
import papyrus_content.image_service as service
from papyrus_content.images.profile_fakes import FakeBackend, profile_copy
from papyrus_content.images.safe_fetch import Fetched
from PIL import Image
buffer = io.BytesIO()
Image.new("RGB", (160, 90), (30, 60, 90)).save(buffer, "JPEG")
class Fetcher:
    def fetch(self, address):
        return Fetched(buffer.getvalue(), "image/jpeg", address, address)
backend = FakeBackend("ours", profile=profile_copy(), tenant_id="ours")
backend.add_story("story-1")
event = {"fieldName": "imageWrite", "identity": {"claims": {"name": "Edie Editor"}, "groups": ["editor"]},
         "arguments": {"op": "image_candidate_add", "requestId": "r1", "actorKind": "agent",
                       "input": json.dumps({"target": {"kind": "story", "lineageId": "story-1"}, "imageType": "cover-photo", "url": "https://images.example/a.jpg", "credit": "Photo: A. Person",
                                            "declared": {"through": "mcp", "provenance": {"actorKind": "agent", "agentProduct": "Fixture client"}}})}}
print(json.dumps(service.handle(event, env={}, client_factory=lambda: backend, files_factory=lambda built: built.document_files, picture_fetcher=Fetcher())))
'''


def test_bringing_a_picture_in_through_the_door_imports_only_what_the_image_service_carries():
    completed = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SOURCE)!r}); exec({DOOR_PROBE!r})"], capture_output=True, text=True, timeout=60)
    assert '"ok": true' in completed.stdout and '"origin": "url"' in completed.stdout, completed.stdout + completed.stderr
