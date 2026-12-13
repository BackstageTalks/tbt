from tbt.services.tiers import tier_of, BY_ID, EDITIONS


def test_tiers():
    assert len(BY_ID) == sum(map(len, EDITIONS.values()))
    assert tier_of({"provider_context_json": '{"tournament":{"id":172137},"_tbt_source_category_id":6}'}) == "WTA 500"
    assert tier_of({"tour": "atp", "tournament_level": "grand slam"}) == "ATP Grand Slam"
    assert tier_of({"tour": "atp", "tournament_id": 172137}) == "unclassified"
    assert tier_of({"tournament_level": "ATP", "tournament": "Paris"}) == "unclassified"
    assert tier_of({"is_doubles": True, "tournament_level": "WTA 125"}) == "doubles"
