from __future__ import annotations

import re
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
BACKEND_FEATURES_ROOT = REPOSITORY_ROOT / "features_backend"
DOCUMENTATION_ROOT = REPOSITORY_ROOT / "docs"
DOCUMENTATION_INDEX_PATH = DOCUMENTATION_ROOT / "README.md"
DIRECTORIES_THAT_HOLD_FEATURE_FILES = ("features_backend", "features", "infra", "amplify")
DIRECTORIES_THAT_ARE_NOT_OURS = {"node_modules", "cdk.out", ".amplify"}
DIRECTORIES_OF_RECORDS_THAT_ARE_NOT_KEPT_CURRENT = {"plans", "design", "archive", "handoffs"}
PAGES_THAT_NAME_A_FEATURE_OF_ANOTHER_REPOSITORY = {"distinctive-bump-plan.md"}
DIRECTORIES_THAT_ARE_NOT_PRODUCT_AREAS = {"steps", "fixtures", "__pycache__"}
FEATURE_CITED_BY_ITS_PATH = re.compile(r"(?<![\w/.-])((?:features_backend|features|infra/[\w-]+/features)/[\w./-]*?[\w-]+\.feature)\b")
FEATURE_CITED_BY_ITS_NAME = re.compile(r"(?<![\w/-])([a-z0-9][a-z0-9-]*\.feature)\b")


def feature_files() -> list[Path]:
    return [
        path
        for directory_name in DIRECTORIES_THAT_HOLD_FEATURE_FILES
        for path in (REPOSITORY_ROOT / directory_name).rglob("*.feature")
        if not DIRECTORIES_THAT_ARE_NOT_OURS.intersection(path.parts)
    ]


def pages_kept_current() -> list[Path]:
    pages = [REPOSITORY_ROOT / "AGENTS.md", REPOSITORY_ROOT / "README.md"]
    pages += [
        path
        for path in DOCUMENTATION_ROOT.rglob("*.md")
        if not DIRECTORIES_OF_RECORDS_THAT_ARE_NOT_KEPT_CURRENT.intersection(path.relative_to(DOCUMENTATION_ROOT).parts)
        and path.name not in PAGES_THAT_NAME_A_FEATURE_OF_ANOTHER_REPOSITORY
    ]
    pages += list((REPOSITORY_ROOT / "src" / "papyrus_content" / "data").rglob("*.md"))
    return pages


def product_area_names() -> list[str]:
    return sorted(
        entry.name
        for entry in BACKEND_FEATURES_ROOT.iterdir()
        if entry.is_dir() and entry.name not in DIRECTORIES_THAT_ARE_NOT_PRODUCT_AREAS
    )


def test_every_feature_a_page_cites_exists() -> None:
    names_of_features = {path.name for path in feature_files()}
    citations_of_features_that_do_not_exist = []
    for page in pages_kept_current():
        text = page.read_text(encoding="utf-8")
        page_name = str(page.relative_to(REPOSITORY_ROOT))
        for cited_path in FEATURE_CITED_BY_ITS_PATH.findall(text):
            if not (REPOSITORY_ROOT / cited_path).is_file():
                citations_of_features_that_do_not_exist.append(f"{page_name}: {cited_path}")
        for cited_name in FEATURE_CITED_BY_ITS_NAME.findall(text):
            if cited_name not in names_of_features:
                citations_of_features_that_do_not_exist.append(f"{page_name}: {cited_name}")
    assert sorted(set(citations_of_features_that_do_not_exist)) == [], "A page cites a feature that was moved, renamed or removed"


def test_the_documentation_index_maps_every_product_area_to_its_chapter() -> None:
    index = DOCUMENTATION_INDEX_PATH.read_text(encoding="utf-8")
    areas_the_index_leaves_out = [
        area_name for area_name in product_area_names() if f"](../features_backend/{area_name}/README.md)" not in index
    ]
    assert areas_the_index_leaves_out == [], "Add the area to the By product area table in docs/README.md"


def test_a_page_each_chapter_names_points_back_at_the_chapter() -> None:
    chapters_no_page_points_back_at = []
    for area_name in product_area_names():
        chapter_path = BACKEND_FEATURES_ROOT / area_name / "README.md"
        documentation_line = re.search(r"^Documentation: (.*)$", chapter_path.read_text(encoding="utf-8"), re.MULTILINE)
        pages_the_chapter_names = re.findall(r"\]\((\.\./\.\./docs/[^)#]+)", documentation_line.group(1))
        link_back = f"](../features_backend/{area_name}/README.md)"
        if not any(
            link_back in (chapter_path.parent / target).resolve().read_text(encoding="utf-8")
            for target in pages_the_chapter_names
            if (chapter_path.parent / target).resolve().parent == DOCUMENTATION_ROOT
        ):
            chapters_no_page_points_back_at.append(area_name)
    assert chapters_no_page_points_back_at == [], "One documentation page of each area links its chapter of specifications"
