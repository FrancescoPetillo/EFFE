import pytest

from database.db import Database


@pytest.fixture
def db():
    d = Database(":memory:")
    yield d
    d.close()
