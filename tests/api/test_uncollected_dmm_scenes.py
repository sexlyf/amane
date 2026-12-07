from amane.api.routes.uncollected_dmm_scenes import (
    _delivery_date,
    _graphql_query,
    _number_from_dmm_id,
    _tag_expression,
)


def test_dmm_content_id_is_normalized_to_standard_number() -> None:
    assert _number_from_dmm_id("jufe00590") == "JUFE-590"
    assert _number_from_dmm_id("mism00095") == "MISM-095"
    assert _number_from_dmm_id("abc00123") == "ABC-123"
    assert _number_from_dmm_id("abc12345") == "ABC-12345"
    assert _number_from_dmm_id("invalid") is None


def test_delivery_start_at_is_saved_as_date_only() -> None:
    assert _delivery_date("2025-10-31T00:00:50+09:00") == "2025-10-31"
    assert _delivery_date("2025-05-06T00:00:00.000Z") == "2025-05-06"
    assert _delivery_date("2022-05-05") == "2022-05-05"
    assert _delivery_date("not-a-date") == ""


def test_dmm_tag_expression_preserves_and_or_groups() -> None:
    assert _tag_expression("制服 学生,泳装") == [["制服", "学生"], ["泳装"]]
    assert _tag_expression("制服，学生") == [["制服"], ["学生"]]


def test_dmm_graphql_query_uses_actor_and_sorted_or_genre_ids() -> None:
    payload = _graphql_query(120, "1068671", ["5005", "4025"])
    query = payload["query"]
    assert "offset: 120" in query
    assert 'actressIds: { ids: [{ id: "1068671" }], op: AND }' in query
    assert 'genreIds: { ids: [{ id: "4025" }, { id: "5005" }], op: OR }' in query
    assert "packageImage { mediumUrl }" in query
    assert "largeUrl" not in query
