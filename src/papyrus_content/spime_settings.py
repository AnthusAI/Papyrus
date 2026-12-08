"""A publication opts into detailed history at a recorded instant."""
def spime_rollout_at(client) -> str | None:
    row = client.get_record("EditorialCheckSettings", "settings")
    return (row or {}).get("spimesRolloutAt")
