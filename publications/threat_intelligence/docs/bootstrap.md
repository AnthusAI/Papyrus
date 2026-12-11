# Threat Intelligence Bootstrap

Anthus Threat Intelligence uses the standard Papyrus publication bootstrap path with TI-specific configuration under `corpora/`.

## Configuration files

| File | Purpose |
|------|---------|
| `corpora/example-publication-doctrine.yml` | Global mission and policy |
| `corpora/threat-intelligence-newsroom-sections.yml` | TI desk definitions (Mission, Cloud, Data & AI Assets, …) |
| `corpora/papyrus-steering.yml` | Canonical corpus `threat-intelligence` |
| `corpora/papyrus-public-topics.yml` | Public topic teasers |
| `corpora/papyrus-analysis-profiles.yml` | Biblicus re-index profiles for TI |
| `corpora/papyrus-required-procedures.json` | Required Tactus procedure seeds |

## Environment

```bash
PAPYRUS_SITE_BRAND=threat-intelligence
PAPYRUS_SEED_PROFILE=threat-intelligence
PAPYRUS_INBOUND_EMAIL_CORPUS_KEY=threat-intelligence
PAPYRUS_GRAPHQL_ENDPOINT=<from amplify_outputs.json>
```

Run the CLI with AWS credentials (no token to mint):

```bash
AWS_PROFILE=<profile> PYTHONPATH=src python -m papyrus.cli system config check-access
```

## Materialize newsroom config

```bash
PYTHONPATH=src python -m papyrus.cli knowledge doctrine import-from-file --config corpora/example-publication-doctrine.yml
PYTHONPATH=src python -m papyrus.cli knowledge sections import-from-file --config corpora/threat-intelligence-newsroom-sections.yml
PYTHONPATH=src python -m papyrus.cli ops categories import-config --config corpora/papyrus-steering.yml
PYTHONPATH=src python -m papyrus.cli knowledge concepts import-relation-types --config corpora/papyrus-semantic-relation-types.yml
PAPYRUS_SEED_PROFILE=threat-intelligence npm run seed:amplify
```

## Corpus accession

Canonical layout:

```text
corpora/threat-intelligence/
  metadata/
    config.json
    catalog.json
  imports/
```

Register references:

```bash
PYTHONPATH=src python -m papyrus.cli references prepare-catalog \
  --config corpora/papyrus-steering.yml \
  --corpus-key threat-intelligence \
  --catalog corpora/threat-intelligence/metadata/catalog.json \
  --output .papyrus-runs/ti-bootstrap/prepared-catalog.json

PYTHONPATH=src python -m papyrus.cli references create-from-catalog \
  --config corpora/papyrus-steering.yml \
  --corpus-key threat-intelligence \
  --catalog .papyrus-runs/ti-bootstrap/prepared-catalog.json \
  --status accepted
```

Sync accession to S3:

```bash
PYTHONPATH=src python -m papyrus.cli system corpora sync-to-cloud \
  --config corpora/papyrus-steering.yml \
  --corpus-key threat-intelligence
```

## Biblicus handoff

Analysis profiles reference these Biblicus configs:

- `configurations/topic-modeling/threat-intelligence-fine.yml` (global topic granularity)
- `configurations/topic-classifier.yml` (canonical classifier retrain)
- `configurations/graph/ner-entities.yml` (entity graph)

Seed manifest path: `corpora/threat-intelligence/metadata/topic-classifiers/threat-intelligence/seed-manifest.json`

After accepted references have extracted text, create re-index assignments:

```bash
PYTHONPATH=src python -m papyrus.cli analysis create-reindex-assignment \
  --profiles corpora/papyrus-analysis-profiles.yml \
  --profile global-topic-granularity \
  --corpus-key threat-intelligence
```

## Knowledge query smoke test

```bash
PYTHONPATH=src python -m papyrus_newsroom.cli knowledge-query \
  --query "AWS S3 sensitive data exposure" \
  --execution remote \
  --top-k 5
```

Vector index sync (after text attachments exist):

```bash
PYTHONPATH=src python -m papyrus.cli knowledge corpus update-vector-index --action sync
```

## Newsroom sections

| id | title |
|----|-------|
| `mission` | Mission |
| `cloud` | Cloud |
| `data-ai-assets` | Data & AI Assets |
| `identity-access` | Identity & Access |
| `incidents-research` | Incidents & Research |
| `controls-checks` | Controls & Checks |
| `supply-chain` | Supply Chain |
| `gaming-consumer` | Gaming & Consumer |

See also: [`docs/new-publication-from-corpus.md`](new-publication-from-corpus.md), [`.agents/skills/publication-bootstrap/SKILL.md`](../../../.agents/skills/publication-bootstrap/SKILL.md).
