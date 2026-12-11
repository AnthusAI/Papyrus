#!/usr/bin/env python3
"""Build the AgentCore runtime's direct-code zip for arm64 and upload it, once per set of inputs. Run by the release (infra/pipeline/stack_deploy.py), never by hand.

  python3 infra/agent-runtime/build_package.py                  # prints "CodeKey papyrus-monitoring/agent-runtime-<hash>.zip"; builds nothing
  python3 infra/agent-runtime/build_package.py --upload BUCKET  # builds and uploads the zip unless that key is already in the bucket
  python3 infra/agent-runtime/build_package.py --build OUT.zip  # builds the zip locally and prints its sizes against the service's limits

The zip holds what the procedure runner image holds, as wheels for the runtime's architecture: Papyrus from this checkout with the same extra
requirements the Dockerfile installs (read from the Dockerfile, so the two cannot differ), Tactus with its AgentCore adapter, the corpora under
`papyrus/`, and a main.py that starts `papyrus_content.agentcore_runtime:app`. Only wheels are installed, so nothing is compiled on the build machine.

The key is a hash of everything that goes in (the files Git tracks, this script and the Dockerfile), not of the zip, so the key is known without
building: a pull request's plan prints it, and an unchanged tree reuses the zip already in the bucket. Asserts the account before an upload.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACCOUNT = "712236451410"
DOCKERFILE = "infra/procedures/Dockerfile"
SCRIPT = "infra/agent-runtime/build_package.py"
INPUTS = ("pyproject.toml", "README.md", "LICENSE", "src", "corpora", DOCKERFILE, SCRIPT)
KEY_PREFIX = "papyrus-monitoring/agent-runtime-"
PYTHON_VERSION = "3.13"
MACHINE = "aarch64"
PLATFORM_TAGS = (f"manylinux_2_28_{MACHINE}", f"manylinux2014_{MACHINE}", f"manylinux_2_17_{MACHINE}")
MAXIMUM_ZIP_BYTES = 250 * 1024 * 1024
MAXIMUM_UNPACKED_BYTES = 750 * 1024 * 1024
PAPYRUS_DIRECTORY_IN_PACKAGE = "papyrus"
MAIN_SOURCE = '''import os
from pathlib import Path

package_directory = Path(__file__).resolve().parent
os.environ.setdefault("PAPYRUS_ROOT", str(package_directory / "papyrus"))
os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")
os.environ.setdefault("HOME", "/tmp")

from papyrus_content.agentcore_runtime import app

if __name__ == "__main__":
    app.run()
'''


class BuildRefused(RuntimeError):
    pass


def tracked_inputs() -> list[str]:
    done = subprocess.run(["git", "ls-files", "-z", "--", *INPUTS], cwd=ROOT, capture_output=True, text=True, check=True)
    return sorted(name for name in done.stdout.split("\0") if name)


def code_key(files: list[str] | None = None) -> str:
    digest = hashlib.sha256()
    for name in files if files is not None else tracked_inputs():
        digest.update(name.encode() + b"\0" + hashlib.sha256((ROOT / name).read_bytes()).digest())
    return f"{KEY_PREFIX}{digest.hexdigest()}.zip"


def dockerfile_requirements(dockerfile_text: str) -> list[str]:
    """The quoted pip requirements of the runner image, without the checkout itself: what the image installs beside Papyrus."""
    install = re.search(r"pip install(.*?)&&", dockerfile_text, re.DOTALL)
    if install is None:
        raise BuildRefused(f"{DOCKERFILE} has no pip install line to read the requirements from")
    return [requirement for requirement in re.findall(r'"([^"]+)"', install.group(1)) if "LAMBDA_TASK_ROOT" not in requirement]


def package_requirements(dockerfile_text: str) -> list[str]:
    """The checkout with the image's extra, the image's other requirements, and Tactus with its AgentCore adapter at the image's Tactus range."""
    requirements = [f"{ROOT}[markus]"]
    for requirement in dockerfile_requirements(dockerfile_text):
        tactus_range = re.fullmatch(r"tactus\s*(.*)", requirement)
        requirements.append(f"tactus[agentcore] {tactus_range.group(1)}".strip() if tactus_range else requirement)
    if not any(requirement.startswith("tactus[agentcore]") for requirement in requirements):
        raise BuildRefused(f"{DOCKERFILE} installs no tactus requirement, so the runtime's Tactus version is not known")
    return requirements


def install_command(target: Path, requirements: list[str]) -> list[str]:
    platforms = [argument for tag in PLATFORM_TAGS for argument in ("--platform", tag)]
    return [sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir", "--target", str(target), *platforms,
            "--python-version", PYTHON_VERSION, "--implementation", "cp", "--only-binary=:all:", *requirements]


def copy_tracked(names: list[str], destination: Path) -> None:
    for name in names:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)


def wrong_architecture_binaries(package: Path) -> list[str]:
    return sorted(str(path.relative_to(package)) for path in package.rglob("*.so") if "x86_64" in path.name)


def build(out: Path, run=subprocess.run) -> tuple[int, int]:
    """Build the zip at `out`; returns its size and its unpacked size in bytes."""
    dockerfile_text = (ROOT / DOCKERFILE).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="papyrus-agent-runtime-") as scratch:
        package = Path(scratch) / "package"
        package.mkdir()
        done = run(install_command(package, package_requirements(dockerfile_text)), capture_output=True, text=True)
        if done.returncode != 0:
            raise BuildRefused(f"could not install arm64 wheels for Python {PYTHON_VERSION}; a dependency may publish none:\n{(done.stderr or done.stdout).strip()[-3000:]}")
        if not (package / "papyrus_content" / "agentcore_runtime.py").is_file() or not (package / "bedrock_agentcore").is_dir():
            raise BuildRefused("the package is missing papyrus_content.agentcore_runtime or bedrock_agentcore, so the runtime could not start")
        wrong = wrong_architecture_binaries(package)
        if wrong:
            raise BuildRefused(f"the arm64 package contains x86_64 binaries: {wrong[:5]}")
        for cache in list(package.rglob("__pycache__")):
            shutil.rmtree(cache, ignore_errors=True)
        copy_tracked([name for name in tracked_inputs() if name.startswith("corpora/") or name == "pyproject.toml"], package / PAPYRUS_DIRECTORY_IN_PACKAGE)
        (package / "main.py").write_text(MAIN_SOURCE, encoding="utf-8")
        unpacked = sum(path.stat().st_size for path in package.rglob("*") if path.is_file())
        if unpacked > MAXIMUM_UNPACKED_BYTES:
            raise BuildRefused(f"the package is {unpacked // 1_048_576} MB unpacked, over the service's {MAXIMUM_UNPACKED_BYTES // 1_048_576} MB limit")
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(package.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(package).as_posix())
    zipped = out.stat().st_size
    if zipped > MAXIMUM_ZIP_BYTES:
        out.unlink()
        raise BuildRefused(f"the zip is {zipped // 1_048_576} MB, over the service's {MAXIMUM_ZIP_BYTES // 1_048_576} MB limit")
    return zipped, unpacked


def already_uploaded(bucket: str, key: str, run=subprocess.run) -> bool:
    done = run(["aws", "s3api", "head-object", "--bucket", bucket, "--key", key], capture_output=True, text=True)
    if done.returncode == 0:
        return True
    if "404" in (done.stderr or "") or "Not Found" in (done.stderr or ""):
        return False
    raise BuildRefused(f"could not check s3://{bucket}/{key}: {(done.stderr or done.stdout).strip()[-500:]}")


def main(argv: list[str], run=subprocess.run) -> int:
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--upload", metavar="BUCKET")
    action.add_argument("--build", metavar="OUT", type=Path)
    args = parser.parse_args(argv)
    key = code_key()
    try:
        if args.build:
            zipped, unpacked = build(args.build, run)
            print(f"Size {zipped // 1_048_576} of {MAXIMUM_ZIP_BYTES // 1_048_576} MB zipped, {unpacked // 1_048_576} of {MAXIMUM_UNPACKED_BYTES // 1_048_576} MB unpacked", file=sys.stderr)
        if args.upload:
            account = run(["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"], check=True, capture_output=True, text=True).stdout.strip()
            if account != ACCOUNT:
                print(f"Refusing to upload: caller account is not {ACCOUNT}", file=sys.stderr)
                return 2
            if not already_uploaded(args.upload, key, run):
                with tempfile.TemporaryDirectory(prefix="papyrus-agent-runtime-zip-") as scratch:
                    out = Path(scratch) / "papyrus-agent-runtime.zip"
                    zipped, unpacked = build(out, run)
                    run(["aws", "s3", "cp", str(out), f"s3://{args.upload}/{key}", "--only-show-errors"], check=True)
                    print(f"Uploaded s3://{args.upload}/{key} ({zipped // 1_048_576} MB zipped, {unpacked // 1_048_576} MB unpacked)", file=sys.stderr)
    except BuildRefused as refused:
        print(str(refused), file=sys.stderr)
        return 1
    print(f"CodeKey {key}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
