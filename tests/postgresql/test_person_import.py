"""Only the disposable project2_ci schema supplied by pg_factory."""
from sqlalchemy import func, select
from app.models import Person, Rank
from app.models.reference_data.ranks import ReferenceRanks
from app.services import accounts, person_import as people
from app.services.documents import seed_types
from tests.test_person_import import FULL, check


def test_three_hundred_people_are_saved_in_one_transaction(pg_factory):
    with pg_factory() as db:
        actor = accounts.create_user(db, 'import-admin', 'Тест', 'synthetic-password', 'admin')
        db.add_all([Rank(**row) for row in ReferenceRanks.RANKS])
        seed_types(db)
        db.commit()
    letters = 'абвгдежзиклмнопрстуф'
    with pg_factory() as db:
        db.info['access_actor'] = actor
        rows = [{**FULL, 'surname': 'Тест' + letters[i // 20] + letters[i % 20], 'imei_1': f'{i:015d}', 'asset_1_number': f'N{i}', 'asset_2_number': f'M{i}'}
                for i in range(300)]
        prepared = check(db, *rows)
        assert prepared['counts'] == {'new': 300, 'fill': 0, 'possible': 0, 'exists': 0, 'errors': 0} and prepared['skipped'] == 0
        assert people.confirm(db, people.remember(prepared, 'owner'), 'owner', {})['added'] == 300
        assert db.scalar(select(func.count()).select_from(Person)) == 300
        again = check(db, *rows)
        assert again['counts']['exists'] == 300, again['rows'][0]['plan']
