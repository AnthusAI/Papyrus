import pytest

from papyrus_content import section_on_accept as engine


class Ssm:
    def __init__(self, value=None, error=None):
        self.value, self.error, self.asked = value, error, []

    def get_parameter(self, Name, WithDecryption):
        self.asked.append((Name, WithDecryption))
        if self.error:
            raise self.error
        return {"Parameter": {"Value": self.value}}


def test_the_derived_steering_is_the_sites_own_store_and_proof_under_its_tenant():
    steering = engine.derived_steering(tenant_id="alpha", bucket="alpha-media", local_path="/tmp/run", optimizer=False)
    site = steering["siteCyclotron"]
    assert site["cyclotronId"] == "site-sections-alpha"
    assert site["store"] == {"localPath": "/tmp/run", "s3Prefix": "s3://alpha-media/tenants/alpha/site/cyclotron"}
    assert site["autoSection"]["proofPath"] == "s3://alpha-media/tenants/alpha/site/cyclotron/section-proof.json"
    assert steering["relevanceCyclotron"]["optimizer"] is None


def test_two_sites_never_share_a_cyclotron_or_a_store():
    one = engine.derived_steering(tenant_id="alpha", bucket="a", local_path="/x")["siteCyclotron"]
    two = engine.derived_steering(tenant_id="beta", bucket="b", local_path="/x")["siteCyclotron"]
    assert one["cyclotronId"] != two["cyclotronId"] and one["store"]["s3Prefix"] != two["store"]["s3Prefix"]


def test_the_decision_model_key_is_the_processs_own_when_it_has_one():
    assert engine.decision_model_key({"TYPESAFE_API_KEY": " k "}, ssm=Ssm("never")) == "k"


def test_the_decision_model_key_is_read_from_the_shared_parameter_otherwise():
    ssm = Ssm(" shared ")
    assert engine.decision_model_key({}, ssm=ssm) == "shared"
    assert ssm.asked == [("/papyrus/shared/typesafe-api-key", True)]


def test_a_key_that_cannot_be_read_fails_the_run_and_says_where_it_looked():
    with pytest.raises(engine.SectionError, match="/papyrus/shared/typesafe-api-key"):
        engine.decision_model_key({}, ssm=Ssm(error=RuntimeError("denied")))
    with pytest.raises(engine.SectionError, match="empty"):
        engine.decision_model_key({}, ssm=Ssm(" "))


def test_a_run_without_a_site_refuses_to_look_for_a_store():
    with pytest.raises(engine.SectionError, match="PAPYRUS_TENANT_ID"):
        engine.site_identity({"PAPYRUS_TENANT_ID": "alpha"})
    assert engine.site_identity({"PAPYRUS_TENANT_ID": "alpha", "PAPYRUS_SITE_BUCKET": "b"}) == ("alpha", "b")


def test_only_an_accepted_reference_wakes_the_agent():
    assert engine.section_wake({"change": "accepted", "subjectKind": "Reference", "subjectId": "r"}) == engine.Wake("r")
    with pytest.raises(engine.SectionError):
        engine.section_wake({"change": "rated", "subjectKind": "Reference", "subjectId": "r"})
