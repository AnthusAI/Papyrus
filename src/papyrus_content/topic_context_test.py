from . import topic_context


def topics():
    centre, extent = topic_context.centre_and_extent([[1.0, 0.0], [0.9, 0.1], [0.95, 0.05]])
    return [{"topicId": 0, "centre": centre, "extent": extent}, {"topicId": 1, "centre": [0.0, 1.0], "extent": 0.99}]


def test_a_cluster_extent_is_its_least_similar_members_cosine_to_its_centre():
    _, extent = topic_context.centre_and_extent([[1.0, 0.0], [0.0, 1.0]])
    assert round(extent, 3) == 0.707


def test_a_vector_is_inside_the_nearest_cluster_it_reaches_and_outside_when_it_reaches_none():
    assert topic_context.place([0.97, 0.03], topics())["topicId"] == 0 and topic_context.place([0.97, 0.03], topics())["inside"] is True
    far = topic_context.place([0.7, 0.7], topics())
    assert far["inside"] is False and far["topicId"] in (0, 1)


def test_published_stories_are_listed_best_rated_first_and_drafts_are_left_out():
    joined = {"stories": [{"storyLineageId": "a", "title": "A", "stars": 3, "published": True}, {"storyLineageId": "b", "title": "B", "stars": 5, "published": True},
                          {"storyLineageId": "c", "title": "C", "stars": 5, "published": False}, {"storyLineageId": "d", "title": "D", "stars": None, "published": True}]}
    assert [row["storyLineageId"] for row in topic_context.published_stories(joined)] == ["b", "a", "d"]
