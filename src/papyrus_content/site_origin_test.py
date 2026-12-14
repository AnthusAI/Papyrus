from papyrus_content import site_origin


def test_only_a_plain_https_origin_is_the_sites_public_address():
    assert site_origin.from_environment({"PAPYRUS_SITE_ORIGIN": "https://machines-on-machines.anth.us"}) == "https://machines-on-machines.anth.us"
    for bad in ("", "machines.example", "http://machines.example", "https://machines.example/", "https://machines.example/posts"):
        assert site_origin.from_environment({"PAPYRUS_SITE_ORIGIN": bad}) is None
    assert site_origin.from_environment({}) is None
