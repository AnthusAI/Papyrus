# The scheduled knowledge run (docs/knowledge-cloud-run.md): Papyrus + Biblicus + BERTopic on CPU, the embedder baked in.
# Papyrus and Biblicus are pinned (build args PAPYRUS_VERSION, BIBLICUS_VERSION). Build for arm64 (Fargate Graviton): infra/knowledge-run/build_image.sh
FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/hf TOKENIZERS_PARALLELISM=false

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates build-essential \
    && rm -rf /var/lib/apt/lists/*

# awscrt was added for the CloudFront KeyValueStore (SigV4a); that redirect store is gone (PPY-461dbb) and nothing here needs awscrt now.
# Pinned science stack: the versions of the 2026-10-22 workstation runs (torch is the CPU build on aarch64).
COPY infra/knowledge-run/constraints.txt /tmp/constraints.txt
# PyPI's aarch64 torch pulls the CUDA libraries (gigabytes, no GPU here), so torch comes from the CPU index first.
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.14.1"
ARG BIBLICUS_VERSION=1.17.0
RUN pip install -c /tmp/constraints.txt \
        "biblicus[topic-modeling]==${BIBLICUS_VERSION}" boto3 awscrt requests \
    && rm -rf /root/.cache

# The models come before the Papyrus source, so a code change rebuilds only the last small layer.
COPY infra/knowledge-run/bake_models.py /tmp/bake_models.py
RUN python /tmp/bake_models.py && rm /tmp/bake_models.py

# Papyrus is the release from PyPI (it carries the data files the run needs), not a source tree.
ARG PAPYRUS_VERSION
RUN test -n "${PAPYRUS_VERSION}" || { echo "Pass PAPYRUS_VERSION: the image carries the Papyrus release the state machine commands come from" >&2; exit 1; }
RUN pip install -c /tmp/constraints.txt "papyrus-newsroom[markus]==${PAPYRUS_VERSION}" && rm -rf /root/.cache

# Temporary: a release before the one that carries the document types of a site (its projection.json listing types, passed as --types to every command that reads items) gets them from a patch. A release that has them skips the patch. Delete this layer and the patch file once no image is built from 6.59.1.
COPY infra/knowledge-run/export-types-6.59.1.patch /tmp/export-types-6.59.1.patch
RUN cd /usr/local/lib/python3.12/site-packages \
    && if python -c "import papyrus_content.knowledge_snapshot.corpus_export as e; e.NOT_DOCUMENTS" 2> /dev/null; then echo "this release already carries the document types"; else git apply -p2 /tmp/export-types-6.59.1.patch; fi \
    && rm /tmp/export-types-6.59.1.patch \
    && python -c "import papyrus_content.knowledge_cloud.config as c; import papyrus_content.knowledge_snapshot.corpus_export as e; assert hasattr(e, 'NOT_DOCUMENTS')"

# The build fails when the release lacks the command the state machine runs for every stage.
RUN papyrus knowledge runs run-cloud-stage --help > /dev/null

# The optional trend-drafts step that runs after the knowledge run (docs/knowledge-cloud-run.md).
COPY infra/knowledge-run/trend_drafts.py /opt/papyrus-jobs/trend_drafts.py
# The optional monitor-stories step that runs after trend-drafts.
COPY infra/knowledge-run/monitor_stories.py /opt/papyrus-jobs/monitor_stories.py

ENV PAPYRUS_ALLOW_CROSS_ROOT=1 PAPYRUS_GRAPHQL_AUTH=iam HOME=/tmp
WORKDIR /work
ENTRYPOINT []
CMD ["papyrus", "knowledge", "runs", "run-cloud-stage", "--help"]
