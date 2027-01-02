"""Only the disposable project2_ci schema supplied by pg_factory."""
from sqlalchemy import func, select
from app.models import Person, Rank
from app.models.reference_data.ranks import ReferenceRanks
from app.services import accounts, person_import as people
from tests.test_person_import import check


def test_three_hundred_people_are_saved_in_one_transaction(pg_factory):
    with pg_factory() as db:
        actor = accounts.create_user(db, 'import-admin', 'Тест', 'synthetic-password', 'admin')
        db.add_all([Rank(**row) for row in ReferenceRanks.RANKS])
        db.commit()
    letters = 'абвгдежзиклмнопрстуф'
    with pg_factory() as db:
        db.info['access_actor'] = actor
        prepared = check(db, *({'surname': 'Тест' + letters[i // 20] + letters[i % 20]} for i in range(300)))
        assert prepared['counts'] == {'new': 300, 'possible': 0, 'exists': 0, 'errors': 0}
        assert people.confirm(db, people.remember(prepared, 'owner'), 'owner', set())['added'] == 300
        assert db.scalar(select(func.count()).select_from(Person)) == 300
