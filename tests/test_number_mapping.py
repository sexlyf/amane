from amane.parsing.number_mapping import (
    NumberMappingRule,
    map_search_number,
    map_uncollected_number,
    serialize_prefix_mapping_rule,
)



def test_prefix_mapping_uses_directional_case_and_minimum_width() -> None:
    rules = [
        serialize_prefix_mapping_rule(
            NumberMappingRule(local_prefix="red-", source_prefix="red", number_width=3)
        )
    ]

    assert map_search_number("RED-13", rules) == "RED013"
    assert map_search_number("RED-123", rules) == "RED123"
    assert map_search_number("red-13", rules) == "red-13"
    assert map_uncollected_number("red013", rules) == "RED-013"
    assert map_uncollected_number("Red123", rules) == "RED-123"
    assert map_uncollected_number("REDX013", rules) == "REDX013"


def test_prefix_mapping_width_is_a_minimum_not_a_truncation_limit() -> None:
    rules = [
        serialize_prefix_mapping_rule(
            NumberMappingRule(local_prefix="spbd-", source_prefix="spbd", number_width=2)
        )
    ]

    assert map_search_number("SPBD-2", rules) == "SPBD02"
    assert map_search_number("SPBD-13", rules) == "SPBD13"
    assert map_search_number("SPBD-123", rules) == "SPBD123"
    assert map_uncollected_number("spbd123", rules) == "SPBD-123"
