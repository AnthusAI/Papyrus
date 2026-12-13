"""The knowledge-query Lambda counts tokens with tiktoken, so its bundle has to carry tiktoken and the encoding file (PPY-252530).
Before this the requirements file was empty and the function failed live with "No module named 'tiktoken'"."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FUNCTION = ROOT / "amplify/functions/knowledge-query"
CACHE = ROOT / "src/papyrus_knowledge_query/tiktoken_cache"
O200K_URL = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
RESOURCE = (FUNCTION / "resource.ts").read_text()


def requirement_lines() -> list[str]:
    return [line.strip() for line in (FUNCTION / "requirements.txt").read_text().splitlines() if line.strip() and not line.startswith("#")]


def test_the_requirements_file_names_tiktoken_in_the_range_the_package_declares():
    declared = re.search(r'"(tiktoken >=[^"]+)"', (ROOT / "pyproject.toml").read_text()).group(1).replace(" ", "")
    assert requirement_lines() == [declared]


def test_the_bundle_installs_tiktoken_in_package_mode_checkout_mode_and_the_docker_bundle():
    assert 'knowledgeQueryRequirements = ["tiktoken>=0.12.0,<0.13.0"]' in RESOURCE
    assert "requirements: knowledgeQueryRequirements" in RESOURCE and "checkoutExtras: installRequirements" in RESOURCE
    assert "pip install -r amplify/functions/knowledge-query/requirements.txt" in RESOURCE


def test_the_encoding_file_is_in_the_package_the_bundle_copies():
    vendored = CACHE / hashlib.sha1(O200K_URL.encode()).hexdigest()   # tiktoken's cache key for the encoding's URL
    assert vendored.is_file() and vendored.stat().st_size > 1_000_000
    assert [path.name for path in CACHE.iterdir()] == [vendored.name]
    assert subprocess.run(["git", "check-ignore", "-q", str(vendored)], cwd=ROOT).returncode == 1   # not ignored: it is committed
    assert 'include = "papyrus_knowledge_query"' in (ROOT / "pyproject.toml").read_text()


def test_the_function_points_tiktoken_at_the_bundled_directory():
    assert 'TIKTOKEN_CACHE_DIR = "/var/task/papyrus_knowledge_query/tiktoken_cache"' in RESOURCE
    assert re.search(r"environment:\s*\{[^}]*\n\s+TIKTOKEN_CACHE_DIR,", RESOURCE)


def test_the_encoding_loads_from_that_directory_with_no_network():
    # A fresh interpreter, the cache variable the Lambda sets, and every outbound request refused.
    program = (
        "import requests\n"
        "def refuse(*a, **k): raise RuntimeError('network used')\n"
        "requests.get = refuse\n"
        "from papyrus_knowledge_query.tokens import TokenCounter\n"
        "counter = TokenCounter()\n"
        "assert counter.count('Production agents rely on human evaluation.') > 0\n"
        "assert counter.metadata()['encoding'] == 'o200k_base'\n"
    )
    environment = {**os.environ, "TIKTOKEN_CACHE_DIR": str(CACHE), "PYTHONPATH": str(ROOT / "src")}
    result = subprocess.run([sys.executable, "-c", program], env=environment, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
