from amane.parsing.number_mapping import (
    NumberMappingRule,
    map_search_number,
    map_uncollected_number,
    serialize_prefix_mapping_rule,
)


def test_number_mapping_uses_first_full_match_and_preserves_unmatched_number() -> None:
    rules = [
        r"HEY-(\d+)=>HEYZO-\1",
        r"OTHER-(\d+)=>OTHERNEW-\1",
    ]

    assert map_search_number("HEY-222", rules) == "HEYZO-222"
    assert map_search_number("OTHER-123", rules) == "OTHERNEW-123"
    assert map_search_number("UNMAPPED-456", rules) == "UNMAPPED-456"
    assert map_search_number("HEY-222", []) == "HEY-222"


def test_uncollected_number_mapping_converts_matching_numbers_and_preserves_unmatched() -> None:
    rules = [
        r"RED([0-9]+)=>RED-\\1",
        r"ABC_([0-9]+)=>ABC-\\1",
    ]

    assert map_uncollected_number("RED106", rules) == "RED-106"
    assert map_uncollected_number("ABC_001", rules) == "ABC-001"
    assert map_uncollected_number("XYZ123", rules) == "XYZ123"
    assert map_uncollected_number("XYZ123", []) == "XYZ123"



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
