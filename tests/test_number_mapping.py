from amane.parsing.number_mapping import map_search_number


def test_number_mapping_uses_first_full_match_and_preserves_unmatched_number() -> None:
    rules = [
        r"HEY-(\d+)=>HEYZO-\1",
        r"OTHER-(\d+)=>OTHERNEW-\1",
    ]

    assert map_search_number("HEY-222", rules) == "HEYZO-222"
    assert map_search_number("OTHER-123", rules) == "OTHERNEW-123"
    assert map_search_number("UNMAPPED-456", rules) == "UNMAPPED-456"
    assert map_search_number("HEY-222", []) == "HEY-222"
