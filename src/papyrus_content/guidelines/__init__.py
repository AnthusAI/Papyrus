"""Guidelines as data (PPY-2a2a8a): versioned guideline documents per kind and scope, stored as a catalog row plus one S3 file, and one resolver."""
from .document import GuidelineError, KindSpec, Field, Problem, digest, kind_names, kind_spec, register_kind, slug_for, unregister_kind, validate_document
from .layering import resolve_guidelines
from .store import GuidelineStore
from . import agent_additions as _agent_additions, agent_instructions as _agent_instructions  # noqa: F401  (register the agent-instructions and agent-additions kinds)
from .writing import resolve_writing
from . import announcement as _announcement, byline as _byline, figure_rules as _figure_rules, procedure as _procedure, quality_rubric as _quality_rubric  # noqa: F401  (register the site-rule kinds)

__all__ = ["Field", "GuidelineError", "GuidelineStore", "KindSpec", "Problem", "digest", "kind_names", "kind_spec", "register_kind", "resolve_guidelines",
           "resolve_writing", "slug_for", "unregister_kind", "validate_document"]
