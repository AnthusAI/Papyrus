from . import topic_context_text as text

DOCUMENT = {"topics": [
    {"topicId": 0, "label": "Agent security", "centre": [1.0, 0.0], "extent": 0.9, "accepted": 12, "pending": 3,
     "stories": [{"title": "Prompt injection, explained", "stars": 4}, {"title": "A note", "stars": None}]},
    {"topicId": 1, "label": "Chips", "centre": [0.0, 1.0], "extent": 0.95, "accepted": 8, "pending": 0, "stories": []}]}


def test_an_item_inside_a_cluster_gets_its_label_stories_with_stars_and_counts():
    assert text.describe(DOCUMENT, [0.99, 0.05]) == ("nearest cluster: Agent security; published Stories in it: Prompt injection, explained (4 stars), A note (unrated); "
                                                     "accepted References in it: 12; pending in it: 3")


def test_an_item_that_reaches_no_cluster_is_said_to_be_outside_every_cluster():
    answer = text.describe(DOCUMENT, [0.7, 0.7])
    assert answer.startswith("outside every cluster of our accepted References (nearest: ") and "published Stories in it:" in answer


def test_a_cluster_with_no_published_story_says_none():
    assert "published Stories in it: none" in text.describe(DOCUMENT, [0.0, 1.0])


def test_the_story_list_is_cut_to_the_budget_and_says_how_many_more():
    many = {"topics": [{**DOCUMENT["topics"][0], "stories": [{"title": f"Story number {n}", "stars": 3} for n in range(200)]}]}
    answer = text.describe(many, [1.0, 0.0], limit=400)
    assert len(answer.encode()) <= 400 and "more; accepted References in it" in answer


def test_the_same_document_and_vector_give_the_same_text_and_a_site_with_no_document_carries_none():
    reads = []
    context = text.ClusterContext(lambda publication: reads.append(publication) or (DOCUMENT if publication == "mom" else None), lambda summary: [1.0, 0.0])
    first = context.contexts("A summary", ["mom", "ti"])
    assert list(first) == ["context_mom"] and context.contexts("A summary", ["mom", "ti"]) == first
    assert reads == ["mom", "ti"]   # each document is read once
    assert context.contexts("  ", ["mom"]) == {}
