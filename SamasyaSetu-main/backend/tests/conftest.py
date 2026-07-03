import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

os.environ["SUPABASE_URL"] = "https://test.supabase.co"
os.environ["SUPABASE_SERVICE_KEY"] = "test-service-key"
os.environ["SUPABASE_ANON_KEY"] = "test-anon-key"
os.environ["GOOGLE_API_KEY"] = "test-google-key"
os.environ["AZURE_REDIS_CONNECTION_STRING"] = "test.redis.cache.net:10000,password=testpwd,ssl=True"
os.environ["SERVICEBUS_CONNECTION_STRING"] = ""
os.environ["AZURE_STORAGE_CONNECTION_STRING"] = ""
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000"

import pytest


@pytest.fixture
def mock_supabase(monkeypatch):
    class MockQuery:
        def __init__(self, data=None):
            self._data = data or []
            self._count = len(self._data)

        def execute(self):
            return self

        @property
        def data(self):
            return self._data

        def eq(self, col, val):
            return self

        def neq(self, col, val):
            return self

        def in_(self, col, vals):
            return self

        def order(self, col, desc=False):
            return self

        def range(self, start, end):
            return self

        def limit(self, n):
            return self

        def single(self):
            return self

        def select(self, *cols):
            return self

    class MockTable:
        def __init__(self, name):
            self.name = name

        def select(self, *cols):
            return MockQuery()

        def insert(self, data):
            return MockQuery([data])

        def update(self, data):
            return MockQuery()

        def upsert(self, data, on_conflict=None):
            return MockQuery([data])

        def eq(self, col, val):
            return self

        def in_(self, col, vals):
            return self

        def order(self, col, desc=False):
            return MockQuery()

        def execute(self):
            return MockQuery()

    class MockRPC:
        def __call__(self, name, params):
            return MockQuery([])

        def execute(self):
            return MockQuery()

    class MockSupabase:
        def table(self, name):
            return MockTable(name)

        def rpc(self, name, params):
            return MockQuery([])

    monkeypatch.setattr(
        "app.database.supabase_client.create_client",
        lambda url, key: MockSupabase(),
    )
    return MockSupabase()
