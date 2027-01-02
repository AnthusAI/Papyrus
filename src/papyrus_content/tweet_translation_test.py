"""The model key of the post translation: from the process, else from the SSM parameter the hosted tools are given; every failure names its reason and never the key."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from papyrus_content.tweet_translation import TranslationFailed, model_key

SECRET_VALUE = "sk-test-secret-value"


class FakeParameterStore:
    def __init__(self, value=SECRET_VALUE, error=None):
        self.value, self.error, self.asked = value, error, []

    def get_parameter(self, Name, WithDecryption):
        self.asked.append((Name, WithDecryption))
        if self.error:
            raise self.error
        return {"Parameter": {"Value": self.value}}


class ModelKey(unittest.TestCase):
    def test_the_process_key_wins(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": SECRET_VALUE, "PAPYRUS_OPENAI_KEY_PARAMETER": "/p"}, clear=True):
            self.assertEqual(model_key(ssm=FakeParameterStore(value="other")), SECRET_VALUE)

    def test_the_named_parameter_is_read_decrypted(self):
        store = FakeParameterStore()
        with mock.patch.dict(os.environ, {"PAPYRUS_OPENAI_KEY_PARAMETER": "/amplify/shared/app/OPENAI_API_KEY"}, clear=True):
            self.assertEqual(model_key(ssm=store), SECRET_VALUE)
        self.assertEqual(store.asked, [("/amplify/shared/app/OPENAI_API_KEY", True)])

    def test_no_key_and_no_parameter_says_so(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(TranslationFailed, "no model key here"):
            model_key(ssm=FakeParameterStore())

    def test_a_refused_read_names_the_parameter_and_the_error_kind_but_not_the_key(self):
        with mock.patch.dict(os.environ, {"PAPYRUS_OPENAI_KEY_PARAMETER": "/p"}, clear=True), self.assertRaises(TranslationFailed) as caught:
            model_key(ssm=FakeParameterStore(error=PermissionError(SECRET_VALUE)))
        self.assertIn("/p", str(caught.exception))
        self.assertIn("PermissionError", str(caught.exception))
        self.assertNotIn(SECRET_VALUE, str(caught.exception))


class EveryFunctionThatSavesStoriesCanReadTheModelKey(unittest.TestCase):
    FUNCTIONS_THAT_SAVE_STORIES = ("contentActionsLambda", "mcpTools.fn")

    def test_each_has_the_parameter_name_and_the_right_to_read_it(self):
        from pathlib import Path

        source = (Path(__file__).resolve().parents[2] / "amplify" / "site-backend.ts").read_text()
        for function in self.FUNCTIONS_THAT_SAVE_STORIES:
            self.assertIn(f'{function}.addEnvironment("PAPYRUS_OPENAI_KEY_PARAMETER"', source, function)
        self.assertIn("contentActionsLambda.addToRolePolicy", source[source.index('contentActionsLambda.addEnvironment("PAPYRUS_OPENAI_KEY_PARAMETER"'):][:400])
        self.assertIn("ssm:GetParameter", source[source.index('contentActionsLambda.addEnvironment("PAPYRUS_OPENAI_KEY_PARAMETER"'):][:400])

    def test_the_model_call_fits_the_functions_time(self):
        import re
        from pathlib import Path

        from papyrus_content.tweet_translation import MAXIMUM_SECONDS_BEFORE_ASKING_ABOUT_ANOTHER_POST, MODEL_REQUEST_TIMEOUT_SECONDS

        resource = (Path(__file__).resolve().parents[2] / "amplify" / "functions" / "content-actions" / "resource.ts").read_text()
        seconds = int(re.search(r"timeout: Duration\.seconds\((\d+)\)", resource).group(1))
        worst_case_for_the_last_post = 2 * MODEL_REQUEST_TIMEOUT_SECONDS + 3
        self.assertLess(MAXIMUM_SECONDS_BEFORE_ASKING_ABOUT_ANOTHER_POST + worst_case_for_the_last_post, seconds)
