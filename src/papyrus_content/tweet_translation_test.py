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
