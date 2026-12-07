import importlib.util
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

folder = Path(__file__).parent
sys.path.insert(0, str(folder))
spec = importlib.util.spec_from_file_location('mcp_handler', folder / 'handler.py')
handler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(handler)


def test_invalid_token_and_storage_failure_are_distinct(monkeypatch):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    store = Mock()
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    request = {'operation': 'verify', 'token': 'bad.token', 'resource': 'https://cms.example/api/mcp'}
    assert handler.handler(request, None) == {'principal': None}
    store.get.assert_not_called()
    store.get.side_effect = RuntimeError('storage unavailable')
    request['token'] = 'a' * 43 + '.' + 'b' * 43
    with pytest.raises(RuntimeError, match='storage unavailable'):
        handler.handler(request, None)


def test_valid_request_does_not_mask_storage_type_or_key_errors(monkeypatch):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    store = Mock()
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    request = {'operation': 'refresh', 'token': 'a' * 43 + '.' + 'b' * 43, 'resource': 'https://cms.example/api/mcp', 'client': 'client'}
    for error in (TypeError('corrupt'), KeyError('corrupt')):
        store.get.side_effect = error
        with pytest.raises(type(error)): handler.handler(request, None)
    assert handler.handler({'operation': 'refresh'}, None) == {'error': 'invalid_request'}


def test_oversized_and_non_string_fields_are_refused_before_storage(monkeypatch):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    store = Mock()
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    good = {'operation': 'refresh', 'token': 'a' * 43 + '.' + 'b' * 43, 'resource': 'https://cms.example/api/mcp', 'client': 'client'}
    assert handler.handler(dict(good, token='a' * 5000), None) == {'error': 'invalid_request'}
    assert handler.handler(dict(good, client='c' * (handler.MAX_FIELD + 1)), None) == {'error': 'invalid_request'}
    issue = {'operation': 'issue', 'client': 'c', 'redirect': 'r', 'resource': 'x', 'challenge': 'c', 'transaction_id': 't',
             'principal': {'idToken': 'x' * handler.MAX_PRINCIPAL}, 'upstream_expiry': 1}
    assert handler.handler(issue, None) == {'error': 'invalid_request'}
    assert handler.handler(dict(issue, principal={}, upstream_expiry=True), None) == {'error': 'invalid_request'}
    store.get.assert_not_called()


def test_connection_operations_validate_input_and_map_outcomes(monkeypatch):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    store = Mock()
    store.query_owner.return_value = ([], None)
    store.get.return_value = None
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    assert handler.handler({'operation': 'list', 'kind': 'staff', 'subject': 's'}, None) == {'connections': [], 'next': None}
    assert handler.handler({'operation': 'list', 'kind': 'admin', 'subject': 's'}, None) == {'error': 'invalid_request'}
    assert handler.handler({'operation': 'list', 'kind': 'staff', 'subject': 's', 'cursor': 5}, None) == {'error': 'invalid_request'}
    assert handler.handler({'operation': 'list', 'kind': 'staff'}, None) == {'error': 'invalid_request'}
    assert handler.handler({'operation': 'disconnect', 'kind': 'staff', 'subject': 's', 'grant': 'a' * 43}, None) == {'error': 'not_found'}
    store.query_owner.side_effect = ValueError('Invalid cursor')
    assert handler.handler({'operation': 'list', 'kind': 'staff', 'subject': 's', 'cursor': 'x'}, None) == {'error': 'invalid_request'}
    store.query_owner.side_effect = ValueError('corrupt')
    with pytest.raises(ValueError): handler.handler({'operation': 'list', 'kind': 'staff', 'subject': 's'}, None)
