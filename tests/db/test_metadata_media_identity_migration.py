"""Migration: move WESTERN identities from the generic table to Metadata fields."""

import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from tests.helpers import alembic_config


@pytest.fixture
def alembic_cfg(tmp_path: Path) -> Config:
    return alembic_config(tmp_path / "metadata-identities.db")


def test_western_media_identities_move_to_metadata(alembic_cfg: Config) -> None:
    command.upgrade(alembic_cfg, "4a8c2d1e7f90")
    url = alembic_cfg.get_main_option("sqlalchemy.url")
    assert url is not None
    engine = create_engine(url)

    with engine.begin() as conn:
        metadata_id = conn.execute(
            text(
                "INSERT INTO metadata (number, content_type, actors, directors, tags, poster_urls, thumb_urls, "
                "trailer_urls, extrafanart_urls, scores, external_ids, source_urls, field_sources, image_sources, "
                "raw, series_names, locked_fields, created_at, updated_at) "
                "VALUES ('MIGRATION-115', 'WESTERN', '[]', '[]', '[]', '[]', '[]', '[]', '{}', '{}', '{}', '{}', "
                "'{}', '{}', '{}', '[]', '[]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        ).lastrowid
        assert metadata_id is not None

        conn.execute(
            text(
                "INSERT INTO media_identities "
                "(metadata_id, identity_type, identity_value, created_at, updated_at) VALUES "
                "(:metadata_id, 'LOCAL_OSHASH', 'identity-hash', '2026-12-01 00:00:00', '2026-12-01 00:00:00'), "
                "(:metadata_id, '115_FILE_ID', '115-oldest', '2026-12-01 00:00:00', '2026-12-01 00:00:00'), "
                "(:metadata_id, '115_FILE_ID', '115-middle', '2026-12-02 00:00:00', '2026-12-03 00:00:00'), "
                "(:metadata_id, '115_FILE_ID', '115-newest', '2026-12-03 00:00:00', '2026-12-02 00:00:00')"
            ),
            {"metadata_id": metadata_id},
        )
        conn.execute(
            text(
                "INSERT INTO media_files "
                "(path, oshash, number, status, hentai, has_subtitle_in_name, has_external_subtitle, "
                "metadata_id, library_id, created_at, updated_at) "
                "VALUES ('/migration/video.mp4', 'file-only-hash', 'MIGRATION-115', 'scraped', 0, 0, 0, "
                ":metadata_id, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"metadata_id": metadata_id},
        )

    command.upgrade(alembic_cfg, "head")

    with engine.begin() as conn:
        columns = {column["name"] for column in inspect(conn).get_columns("metadata")}
        assert {"oshashes", "file_115_ids"} <= columns
        assert "media_identities" not in inspect(conn).get_table_names()

        oshashes, file_115_ids = conn.execute(
            text("SELECT oshashes, file_115_ids FROM metadata WHERE id = :id"),
            {"id": metadata_id},
        ).one()
        assert json.loads(oshashes) == ["identity-hash", "file-only-hash"]
        assert json.loads(file_115_ids) == ["115-newest", "115-middle"]

        # 文件索引删除不会影响元数据上的身份集合.
        conn.execute(text("DELETE FROM media_files WHERE metadata_id = :id"), {"id": metadata_id})
        saved = conn.execute(
            text("SELECT oshashes, file_115_ids FROM metadata WHERE id = :id"),
            {"id": metadata_id},
        ).one()
        assert json.loads(saved.oshashes) == ["identity-hash", "file-only-hash"]
        assert json.loads(saved.file_115_ids) == ["115-newest", "115-middle"]

    engine.dispose()
