"""Only the disposable project2_ci schema supplied by pg_factory."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.database.postgresql import REVISION, require_postgresql_schema
from app.models.profile_details import NEW_TABLE_NAMES as DETAIL_TABLES
from app.models import ReportActing, ReportLayout
from app.services import accounts
from app.services.report_addresses import set_acting
from app.services.report_storage import (
    Conflict,
    save_layout,
    save_official,
    starter_layout,
)


@pytest.mark.parametrize(
    "pg_factory", ["0013_position_tariff_text"], indirect=True
)
def test_reports_upgrade_from_previous_head_and_unique_acting(pg_factory):
    engine = pg_factory.kw["bind"]
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    assert ScriptDirectory.from_config(config).get_heads() == [REVISION]
    before = set(inspect(engine).get_table_names())
    with pg_factory() as db:
        actor = accounts.create_user(
            db, "reports-admin", "Тест", "synthetic-password", "admin"
        )
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        assert (
            connection.scalar(text("SELECT version_num FROM alembic_version"))
            == REVISION
        )
        command.check(config)
    assert set(inspect(engine).get_table_names()) - before == {
        "report_layouts",
        "report_officials",
        "report_acting",
    } | DETAIL_TABLES
    require_postgresql_schema(engine)
    with pg_factory() as db:
        db.info["access_actor"] = actor
        target = save_official(
            db,
            {
                "name_nominative": "Начальник",
                "name_dative": "Начальнику",
                "name_genitive": "Начальника",
            },
        )
        from app.models import Rank
        from app.models.reference_data.ranks import ReferenceRanks

        rank = Rank(**ReferenceRanks.RANKS[0])
        db.add(rank)
        db.commit()
        other = save_official(
            db,
            {
                "name_nominative": "Фахівець",
                "name_dative": "Фахівцю",
                "name_genitive": "Фахівця",
                "name": "Олег",
                "surname": "Тестовий",
                "sex": "male",
                "rank_id": rank.rank_id,
            },
        )
        office = {"source": "directory", "id": target}
        saved = save_layout(db, "create", name="Макет", layout=starter_layout(office))
        save_layout(db, "rename", key=saved["id"], revision=1, name="Інший")
        with pytest.raises(Conflict):
            save_layout(db, "disable", key=saved["id"], revision=1)
        assert db.scalar(select(ReportLayout.name)) == "Інший"
        key = set_acting(db, office, {"source": "directory", "id": other})
        row = db.get(ReportActing, key)
        db.add(
            ReportActing(
                office_id=target,
                official_id=other,
                holder_version=1,
                started_at=row.started_at,
                started_by=actor,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        assert db.scalar(select(ReportActing.id)) == key
