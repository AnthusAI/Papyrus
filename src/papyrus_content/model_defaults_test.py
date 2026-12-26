from __future__ import annotations

import re
from pathlib import Path

from papyrus_content import model_defaults
from papyrus_knowledge_query import services as knowledge_query_services

SOURCE_ROOT = Path(__file__).resolve().parents[1]
MODULES_ALLOWED_TO_ASSIGN_A_MODEL_NAME = {
    "papyrus_content/model_defaults.py",
    "papyrus_knowledge_query/services.py",
}
ASSIGNMENT_OF_A_MODEL_NAME = re.compile(
    r"""^[A-Z_]*MODEL[A-Z_]*\s*(?::[^=]+)?=\s*["'](?:gpt-|text-embedding-)""", re.MULTILINE
)


def test_the_knowledge_query_package_names_the_same_embedding_model() -> None:
    assert knowledge_query_services.DEFAULT_EMBEDDING_MODEL == model_defaults.DEFAULT_EMBEDDING_MODEL


def test_no_other_module_assigns_a_model_name_to_a_constant() -> None:
    modules_assigning_a_model_name = sorted(
        str(path.relative_to(SOURCE_ROOT))
        for path in SOURCE_ROOT.rglob("*.py")
        if not path.name.endswith("_test.py")
        and not path.name.startswith("test_")
        and str(path.relative_to(SOURCE_ROOT)) not in MODULES_ALLOWED_TO_ASSIGN_A_MODEL_NAME
        and ASSIGNMENT_OF_A_MODEL_NAME.search(path.read_text(encoding="utf-8"))
    )
    assert modules_assigning_a_model_name == []
