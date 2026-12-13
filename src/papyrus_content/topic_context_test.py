from . import topic_context


def topics():
    centre, extent = topic_context.centre_and_extent([[1.0, 0.0], [0.9, 0.1], [0.95, 0.05]])
    return [{"topicId": 0, "centre": centre, "extent": extent}, {"topicId": 1, "centre": [0.0, 1.0], "extent": 0.99}]


def test_a_cluster_of_two_reaches_its_least_similar_member():
    _, extent = topic_context.centre_and_extent([[1.0, 0.0], [0.0, 1.0]])
    assert round(extent, 3) == 0.707


def test_one_outlier_member_does_not_set_the_reach():
    close = [[1.0, 0.0], [0.95, 0.05], [0.9, 0.1], [0.97, 0.03], [0.99, 0.01]]
    centre, extent = topic_context.centre_and_extent(close + [[0.2, 1.0]])
    least = min(topic_context._cosine(vector, centre) for vector in close + [[0.2, 1.0]])
    assert least < 0.5 and extent > 0.95 and extent > least


def test_the_reach_is_the_lower_tukey_fence_clipped_to_the_least_similar_member():
    similarities = [0.9, 0.92, 0.94, 0.96, 0.98]   # Q1 0.92, Q3 0.96: fence 0.86, below the least similar 0.9
    assert topic_context.extent_of(similarities) == 0.9
    assert round(topic_context.extent_of([0.1, 0.9, 0.92, 0.94, 0.96, 0.98]), 4) == 0.83   # Q1 0.905, Q3 0.955: the 0.1 outlier is below the fence and does not set the reach


def test_a_single_member_reaches_itself():
    assert topic_context.extent_of([0.8]) == 0.8


def test_a_vector_is_inside_the_nearest_cluster_it_reaches_and_outside_when_it_reaches_none():
    assert topic_context.place([0.97, 0.03], topics())["topicId"] == 0 and topic_context.place([0.97, 0.03], topics())["inside"] is True
    far = topic_context.place([0.7, 0.7], topics())
    assert far["inside"] is False and far["topicId"] in (0, 1)


def test_published_stories_are_listed_best_rated_first_and_drafts_are_left_out():
    joined = {"stories": [{"storyLineageId": "a", "title": "A", "stars": 3, "published": True}, {"storyLineageId": "b", "title": "B", "stars": 5, "published": True},
                          {"storyLineageId": "c", "title": "C", "stars": 5, "published": False}, {"storyLineageId": "d", "title": "D", "stars": None, "published": True}]}
    assert [row["storyLineageId"] for row in topic_context.published_stories(joined)] == ["b", "a", "d"]
