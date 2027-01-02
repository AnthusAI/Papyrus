import base64
import json

from .staff_groups import id_token_claims, is_site_admin


def token(claims: dict) -> str:
    part = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")   # noqa: E731
    return f"{part({'alg': 'none'})}.{part(claims)}.signature"


def test_site_admin_needs_the_admin_group():
    assert is_site_admin({"cognito:groups": ["admin"]}, None)
    assert is_site_admin({"cognito:groups": "[Admin editor]"}, "news")
    assert not is_site_admin({"cognito:groups": ["editor"]}, None)
    assert not is_site_admin({}, None)


def test_a_token_naming_another_tenant_is_not_this_sites_admin():
    claims = {"cognito:groups": ["admin"], "papyrus_tenant_admin": "other-site"}
    assert not is_site_admin(claims, "news")
    assert is_site_admin(claims, "other-site")
    assert is_site_admin(claims, None)


def test_id_token_claims_decodes_the_payload_and_tolerates_garbage():
    assert id_token_claims(token({"cognito:groups": ["admin"]}))["cognito:groups"] == ["admin"]
    assert id_token_claims("Bearer " + token({"a": 1})) == {"a": 1}
    for garbage in ("", "not-a-token", "a.b.c", "a.e30.c.d", None):
        assert id_token_claims(garbage) == {} or isinstance(id_token_claims(garbage), dict)
