"""Only the disposable project2_ci schema supplied by pg_factory."""
from datetime import date
from pathlib import Path
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from app.database.postgresql import REVISION, require_postgresql_schema
from app.models import EventType, Person, PersonEvent, PersonRank, Rank
from app.models.reference_data.ranks import ReferenceRanks
from app.repositories.person_repository import PersonRepository


@pytest.mark.parametrize('pg_factory', ['0014_reports'], indirect=True)
def test_completion_order_upgrade_keeps_events_and_rank_follows_the_date(pg_factory):
    engine = pg_factory.kw['bind']
    with pg_factory() as db:
        kind = EventType(event_type='SYNTHETIC_ORDER', event_name='Синтетична подія')
        ranks = [Rank(**row) for row in ReferenceRanks.RANKS[:2]]
        person = Person()
        db.add_all([kind, person, *ranks])
        db.flush()
        db.add_all([
            PersonRank(person_id=person.person_id, rank_id=ranks[0].rank_id, is_active=False, rank_order_year=2025),
            PersonRank(person_id=person.person_id, rank_id=ranks[1].rank_id, is_active=True, rank_order_year=2026, rank_order_month=11),
        ])
        pid, old, new, kind_id = person.person_id, ranks[0].rank_id, ranks[1].rank_id, kind.event_type_id
        db.execute(text("INSERT INTO person_events (person_id,event_type_id,date_start,order_number) VALUES (:p,:k,'2026-10-01','10')"),
                   {'p': pid, 'k': kind_id})
        db.commit()
    config = Config(str(Path(__file__).resolve().parents[2] / 'alembic.ini'))
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'head')
        assert connection.scalar(text('SELECT version_num FROM alembic_version')) == REVISION
        command.check(config)
    require_postgresql_schema(engine)
    with pg_factory() as db:
        row = db.scalar(select(PersonEvent))
        assert (row.order_number, row.end_order_number, row.end_order_date) == ('10', None, None)
        row.end_order_number, row.end_order_date = '25', date(2026, 10, 20)
        db.commit()
        db.expire_all()
        assert db.scalar(select(PersonEvent)).end_order_date == date(2026, 10, 20)
        held = lambda on: PersonRepository.picker_rows(db, on)[0][2].rank_id
        assert held(date(2026, 6, 1)) == old and held(date(2026, 12, 1)) == new and held(date(2020, 1, 1)) == new
