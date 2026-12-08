from amane.parsing.number_mapping import map_search_number, map_uncollected_number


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
