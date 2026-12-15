"""A published Story is named where the live site names it, and a Delivery whose words link elsewhere is noticed."""
from __future__ import annotations

from papyrus_content.announcements import public_paths
from papyrus_content.announcements.x_announce import links_elsewhere

ORIGIN = "https://news.example"
SITEMAP = ("<urlset><url><loc>https://news.example/posts/4bbdcb65/slow-water/</loc></url><url><loc>https://news.example/posts/slow-water/</loc></url>"
           "<url><loc>https://news.example/about/</loc></url></urlset>")


def test_the_sitemap_names_the_story_by_its_id_and_not_by_the_old_slug_only_page():
    public_paths._cache.clear()
    assert public_paths.live_path_by_id(ORIGIN, "4bbdcb65", "slow-water", fetch=lambda url: SITEMAP) == "/posts/4bbdcb65/slow-water/"


def test_a_story_that_is_not_in_the_sitemap_or_a_sitemap_that_cannot_be_read_gives_nothing():
    public_paths._cache.clear()
    assert public_paths.live_path_by_id(ORIGIN, "deadbeef", "x", fetch=lambda url: SITEMAP) is None
    public_paths._cache.clear()

    def broken(url):
        raise OSError("down")

    assert public_paths.live_path_by_id(ORIGIN, "4bbdcb65", "slow-water", fetch=broken) is None
    assert public_paths.live_path_by_id("", "4bbdcb65", "slow-water") is None


def test_words_that_link_another_address_than_the_storys_are_noticed_and_a_changed_slug_is_not():
    path = "/posts/4bbdcb65/slow-water/"
    assert links_elsewhere(f"Words {ORIGIN}/ai-safety/slow-water.html?utm_source=x", ORIGIN, path)
    assert links_elsewhere(f"Words {ORIGIN}/posts/slow-water/?utm_source=x", ORIGIN, path)
    assert not links_elsewhere(f"Words {ORIGIN}/posts/4bbdcb65/slow-water/?utm_source=x", ORIGIN, path)
    assert not links_elsewhere(f"Words {ORIGIN}/posts/4bbdcb65/an-older-slug/?utm_source=x", ORIGIN, path), "the slug after the id is decoration"
    assert not links_elsewhere("Words with no link of the site https://elsewhere.example/a", ORIGIN, path)
