import importlib
from dataclasses import replace

import pytest

from papyrus import site_build

from ..command_registry import BY_PATH


def function_the_site_build_would_call(task):
    verb = BY_PATH[task.path]
    return replace(verb, cli_function=task.function).cli_function if task.function else verb.cli_function


@pytest.mark.parametrize("task_name", sorted(site_build.TASKS))
def test_every_verb_the_site_build_calls_still_has_a_function_to_run(task_name):
    named = function_the_site_build_would_call(site_build.TASKS[task_name])
    assert named, f"papyrus.site_build runs `papyrus {' '.join(site_build.TASKS[task_name].path)}` through its wrapped function, and the verb has none: name it in the Task's function."
    module, _, name = named.partition(":")
    target = module if module.startswith(("papyrus_content.", "papyrus.")) else f"papyrus_content.{module}"
    assert callable(getattr(importlib.import_module(target), name))
