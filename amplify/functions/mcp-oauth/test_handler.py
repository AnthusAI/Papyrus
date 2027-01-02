import importlib.util
import time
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


def test_pending_operations_are_validated_before_storage(monkeypatch):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    store = Mock()
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    handle = 'a' * 43 + '.' + 'b' * 43
    assert handler.handler({'operation': 'pending_read'}, None) == {'error': 'invalid_request'}
    assert handler.handler({'operation': 'pending_approve', 'handle': handle}, None) == {'error': 'invalid_request'}
    assert handler.handler({'operation': 'pending_approve', 'handle': handle, 'kind': 'staff', 'upstream_expiry': True}, None) == {'error': 'invalid_request'}
    assert handler.handler({'operation': 'pending_provider_complete', 'handle': handle, 'provider_state': 's', 'upstream_code': 7}, None) == {'error': 'invalid_request'}
    assert handler.handler({'operation': 'pending_create', 'client': 'c', 'redirect': 'r', 'resource': 'x', 'challenge': 'c', 'host_state': 's' * (handler.MAX_FIELD + 1), 'client_name': 'App'}, None) == {'error': 'invalid_request'}
    store.get.assert_not_called()
    store.create.assert_not_called()


def test_pending_round_trip_through_the_handler(monkeypatch):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    rows = {}
    store = Mock()
    store.create.side_effect = lambda key, value: rows.setdefault(key, value) is value
    store.get.side_effect = lambda key: rows.get(key)
    store.replace.side_effect = lambda key, version, value: rows.__setitem__(key, value) or True
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    created = handler.handler({'operation': 'pending_create', 'client': 'c', 'redirect': 'https://c.example/cb', 'resource': 'https://cms.example/api/mcp',
                               'challenge': 'A' * 43, 'host_state': 'abc', 'client_name': 'App'}, None)
    read = handler.handler({'operation': 'pending_read', 'handle': created['handle']}, None)
    assert read['redirect'] == 'https://c.example/cb' and read['host_state'] == 'abc' and read['identity'] is None
    assert handler.handler({'operation': 'pending_read', 'handle': 'a' * 43 + '.' + 'b' * 43}, None) == {'error': 'invalid_grant'}
    assert handler.handler({'operation': 'pending_deny', 'handle': created['handle']}, None) == {}
    assert handler.handler({'operation': 'pending_read', 'handle': created['handle']}, None) == {'error': 'invalid_grant'}


def test_grant_decisions_are_logged_as_json_lines_without_secrets(monkeypatch, capsys):
    import json
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    rows = {}
    store = Mock()
    store.create.side_effect = lambda key, value: rows.setdefault(key, value) is value
    store.get.side_effect = lambda key: rows.get(key)
    store.replace.side_effect = lambda key, version, value: rows.__setitem__(key, value) or True
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    created = handler.handler({'operation': 'pending_create', 'client': 'c', 'redirect': 'https://c.example/cb', 'resource': 'https://cms.example/api/mcp',
                               'challenge': 'A' * 43, 'host_state': 'abc', 'client_name': 'App'}, None)
    principal = {'kind': 'staff', 'subject': 'staff-subject', 'accessToken': 'secret-access-fixture', 'idToken': 'secret-id-fixture'}
    expiry = int(time.time()) + 3000
    issued = handler.handler({'operation': 'pending_approve', 'handle': created['handle'], 'kind': 'staff', 'principal': principal, 'upstream_expiry': expiry}, None)
    assert 'code' in issued
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(line['stage'], line['outcome']) for line in lines] == [('pending_create', 'ok'), ('issue', 'ok'), ('pending_approve', 'ok')]
    assert all(line['event'] == 'papyrus_mcp_grant' and set(line) <= {'event', 'stage', 'outcome', 'grant', 'kind', 'expires'} for line in lines)
    issue = lines[1]
    assert issue['kind'] == 'short' and issue['expires'] == expiry
    text = json.dumps(lines)
    for secret in (issued['code'], issued['code'].split('.')[0], created['handle'], 'secret-access-fixture', 'secret-id-fixture', 'A' * 43):
        assert secret not in text


def test_approving_a_renewable_staff_sign_in_reaches_the_staff_provider(monkeypatch):
    """pending_approve redeems the escrowed provider code, so the handler must start it with the staff provider, as it does verify and refresh."""
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: Mock())
    seen = {}

    class Recorder:
        def __init__(self, store, origin, *, audit, staff):
            seen['staff'] = staff

        def pending_approve(self, handle, *, kind, principal, upstream_expiry):
            return {'code': 'issued'}

    upstream = object()
    monkeypatch.setattr(handler, 'staff_upstream', lambda: upstream)
    monkeypatch.setattr(handler, 'Grants', Recorder)
    assert handler.handler({'operation': 'pending_approve', 'handle': 'a' * 43 + '.' + 'b' * 43, 'kind': 'staff'}, None) == {'code': 'issued'}
    assert seen['staff'] is upstream
    assert set(handler.STAFF_OPERATIONS) >= {'verify', 'refresh', 'revoke', 'issue_staff', 'pending_approve'}


def test_a_client_other_than_the_grants_gets_invalid_client_for_code_and_refresh(monkeypatch):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    rows = {}
    store = Mock()
    store.create.side_effect = lambda key, value: rows.setdefault(key, value) is value
    store.get.side_effect = lambda key: rows.get(key)
    store.replace.side_effect = lambda key, version, value: rows.__setitem__(key, value) or True
    store.rotate.side_effect = lambda key, version, value, spent: rows.__setitem__(key, value) or True
    store.is_spent.return_value = False
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: store)
    resource, redirect, client = 'https://cms.example/api/mcp', 'https://c.example/cb', 'https://c.example/client.json'
    verifier = 'v' * 43
    created = handler.handler({'operation': 'pending_create', 'client': client, 'redirect': redirect, 'resource': resource,
                               'challenge': __import__('grants').pkce(verifier), 'host_state': 'abc', 'client_name': 'App'}, None)
    principal = {'kind': 'staff', 'subject': 'staff-subject', 'accessToken': 'access-fixture', 'idToken': 'id-fixture'}
    code = handler.handler({'operation': 'pending_approve', 'handle': created['handle'], 'kind': 'staff', 'principal': principal, 'upstream_expiry': int(time.time()) + 3000}, None)['code']
    exchange = {'operation': 'exchange', 'code': code, 'redirect': redirect, 'resource': resource, 'verifier': verifier}
    assert handler.handler(dict(exchange, client='https://other.example/client.json'), None) == {'error': 'invalid_client'}
    assert handler.handler(dict(exchange, client='not-a-url'), None) == {'error': 'invalid_client'}
    tokens = handler.handler(dict(exchange, client=client), None)
    assert tokens['token_type'] == 'Bearer'
    refresh = {'operation': 'refresh', 'token': tokens['refresh_token'], 'resource': resource}
    assert handler.handler(dict(refresh, client='https://other.example/client.json'), None) == {'error': 'invalid_client'}
    assert handler.handler(dict(refresh, client=client, token='a' * 43 + '.' + 'b' * 43), None) == {'error': 'invalid_grant'}
    assert 'access_token' in handler.handler(dict(refresh, client=client), None)


def test_a_refused_staff_approval_is_told_apart_and_the_audit_line_carries_the_reason(monkeypatch, capsys):
    for key, value in {'MCP_ORIGIN': 'https://cms.example', 'MCP_GRANT_TABLE': 'table', 'MCP_KMS_KEY': 'key'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(handler.boto3, 'client', lambda service: Mock())
    monkeypatch.setattr(handler, 'DynamoGrantStore', lambda *args: Mock())
    monkeypatch.setattr(handler, 'staff_upstream', lambda: object())
    raised = {}

    class Service:
        def __init__(self, *args, **kwargs): pass
        def pending_approve(self, *args, **kwargs): raise raised['error']

    monkeypatch.setattr(handler, 'Grants', Service)
    request = {'operation': 'pending_approve', 'handle': 'a' * 43 + '.' + 'b' * 43, 'kind': 'staff'}
    raised['error'] = handler.SignInRefused('authentication_is_not_fresh')
    assert handler.handler(request, None) == {'error': 'sign_in_refused'}
    raised['error'] = handler.NotPermitted()
    assert handler.handler(request, None) == {'error': 'not_permitted'}
    handler.audit_line({'stage': 'issue_staff', 'outcome': 'refused', 'grant': 'g', 'reason': 'authentication_is_not_fresh', 'token': 'secret'})
    printed = capsys.readouterr().out
    assert '"reason":"authentication_is_not_fresh"' in printed and 'secret' not in printed
