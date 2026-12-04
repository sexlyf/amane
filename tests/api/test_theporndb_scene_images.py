from amane.api.routes.theporndb_scenes import _scene_cover_image


def test_scene_cover_image_prefers_rest_landscape_fields_over_graphql_images() -> None:
    assert (
        _scene_cover_image(
            {
                "images": [{"url": "https://example.com/graphql-image.jpg"}],
                "background": {"large": "https://example.com/background.jpg"},
                "image": "https://example.com/rest-image.jpg",
                "poster": "https://example.com/portrait-poster.jpg",
            }
        )
        == "https://example.com/background.jpg"
    )


def test_scene_cover_image_uses_rest_landscape_fallback_order() -> None:
    assert (
        _scene_cover_image(
            {
                "background_back": "https://example.com/background-back.jpg",
                "back_image": "https://example.com/back.jpg",
                "image": "https://example.com/image.jpg",
                "poster_image": "https://example.com/poster-image.jpg",
                "poster": "https://example.com/portrait-poster.jpg",
            }
        )
        == "https://example.com/background_back.jpg"
    )


def test_scene_cover_image_uses_graphql_images_only_after_rest_fields() -> None:
    assert (
        _scene_cover_image(
            {"images": [{"url": "https://example.com/graphql-image.jpg"}]}
        )
        == "https://example.com/graphql-image.jpg"
    )


def test_scene_cover_image_ignores_portrait_poster_fields() -> None:
    assert (
        _scene_cover_image(
            {
                "poster": "https://example.com/portrait-poster.jpg",
                "posters": ["https://example.com/portrait-posters.jpg"],
            }
        )
        is None
    )


def test_scene_cover_image_returns_none_when_no_image_is_available() -> None:
    assert _scene_cover_image({"images": [], "background": None, "poster": None}) is None
