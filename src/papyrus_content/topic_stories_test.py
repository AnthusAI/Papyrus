from .topic_stories import join_topics, reference_links


class Client:
    """Relations by object and Story versions by lineage, counting every request."""

    def __init__(self, relations, versions):
        self.relations, self.versions, self.asked = relations, versions, []

    def index_many(self, index, keys, *, limit=100):
        self.asked.append((index, len(keys)))
        if index == "semanticRelationsByObjectState":
            return {key: self.relations.get(key, []) for key in keys}
        return {key: self.versions.get(key, []) for key in keys}


def link(story, role="cited", predicate="uses_evidence"):
    return {"predicate": predicate, "subjectKind": "item", "subjectLineageId": story, "metadata": f'{{"role": "{role}"}}'}


def topic(topic_id, members):
    return {"topicId": topic_id, "members": [{"lineageId": lineage, "sourcePublishedAt": day, "topicDate": day, "datedBy": "source"} for lineage, day in members]}


def test_a_topic_with_linked_stories_is_covered_and_one_without_is_not():
    client = Client({"reference#a#current": [link("story-1")], "reference#c#current": [link("story-1", predicate="mentions")]},
                    {"story-1": [{"versionNumber": 1, "stage": "reporting", "status": "draft", "headline": "One", "versionCreatedAt": "2026-05-01T00:00:00Z"}]})
    joined = join_topics(client, [topic(0, [("a", "2026-04-01"), ("b", "2026-04-02")]), topic(1, [("c", "2026-04-03")])])
    assert [story["storyLineageId"] for story in joined[0]["stories"]] == ["story-1"] and joined[0]["stories"][0]["stage"] == "reporting" and joined[0]["stories"][0]["roles"] == ["cited"]
    assert joined[1]["stories"] == []   # another predicate is not a story link


def test_members_dated_after_the_stories_last_version_are_new_evidence_and_linked_ones_are_not():
    client = Client({"reference#a#current": [link("story-1", "based_on")]}, {"story-1": [{"versionNumber": 1, "versionCreatedAt": "2026-04-01T00:00:00Z"}, {"versionNumber": 2, "stage": "reporting", "versionCreatedAt": "2026-05-01T00:00:00Z"}]})
    joined = join_topics(client, [topic(0, [("a", "2026-06-01"), ("b", "2026-06-02"), ("c", "2026-04-20")])])
    assert [item["referenceLineageId"] for item in joined[0]["newEvidence"]] == ["b"]   # a is linked already; c came before the Story's last version


def test_a_spiked_story_still_covers_its_topic():
    client = Client({"reference#a#current": [link("story-1")]}, {"story-1": [{"versionNumber": 3, "stage": "idea", "status": "declined", "versionCreatedAt": "2026-05-01T00:00:00Z"}]})
    story = join_topics(client, [topic(0, [("a", "2026-04-01")])])[0]["stories"][0]
    assert story["status"] == "declined" and story["stage"] == "idea"


def test_the_reads_grow_with_the_members_not_with_the_site():
    members = [(f"m{n}", "2026-04-01") for n in range(60)]
    client = Client({}, {})
    join_topics(client, [topic(0, members)])
    assert client.asked == [("semanticRelationsByObjectState", 60)]   # 60 keys in one call (the client sends 25 to a request); no Story read when nothing is linked
    assert reference_links(Client({}, {}), ["a", "a"]) == {}
