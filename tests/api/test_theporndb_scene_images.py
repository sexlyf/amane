from amane.api.routes.theporndb_scenes import _scene_cover_image


def test_scene_cover_image_uses_graphql_images_field() -> None:
    assert (
        _scene_cover_image(
            {
                "images": [
                    {"url": "https://example.com/landscape-image.jpg"},
                ],
            }
        )
        == "https://example.com/landscape-image.jpg"
    )


def test_scene_cover_image_ignores_rest_image_background_and_poster_fields() -> None:
    assert (
        _scene_cover_image(
            {
                "poster": "https://example.com/portrait-poster.jpg",
                "image": "https://example.com/proxy-image.jpg",
                "background": {"large": "https://example.com/proxy-background.jpg"},
            }
        )
        is None
    )


def test_scene_cover_image_returns_none_when_graphql_images_are_empty() -> None:
    assert _scene_cover_image({"images": []}) is None


def test_scene_cover_image_returns_none_when_no_image_is_available() -> None:
    assert _scene_cover_image({"images": None}) is None
