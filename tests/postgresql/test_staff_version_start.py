"""The same start corrections against the real deferred PostgreSQL guards."""
import pytest
from tests.test_staff_version_start import *  # noqa: F401,F403


@pytest.fixture
def db(pg_factory):
    with pg_factory() as session:
        yield session
