# Small fake DB implementation for integration tests that need sessions
# Provides a subset of Motor/PyMongo async collection APIs used in tests.
import asyncio
from contextlib import asynccontextmanager

class FakeCollection:
    def __init__(self):
        self.store = []
        self.lock = asyncio.Lock()

    async def insert_one(self, doc):
        async with self.lock:
            # shallow copy to avoid external mutation
            self.store.append(dict(doc))
            return doc

    async def find_one(self, query):
        async with self.lock:
            for d in self.store:
                match = True
                for k, v in query.items():
                    if d.get(k) != v:
                        match = False
                        break
                if match:
                    return d
            return None

    async def update_one(self, filter_doc, update_doc, upsert=False):
        async with self.lock:
            for d in self.store:
                match = True
                for k, v in filter_doc.items():
                    if d.get(k) != v:
                        match = False
                        break
                if match:
                    # apply $set simplistic handling
                    if isinstance(update_doc, dict) and '$set' in update_doc:
                        for kk, vv in update_doc['$set'].items():
                            d[kk] = vv
                    return True
            if upsert:
                new = dict(filter_doc)
                if isinstance(update_doc, dict) and '$set' in update_doc:
                    new.update(update_doc['$set'])
                self.store.append(new)
                return True
            return False

class FakeSession:
    def __init__(self):
        self.active = True

    async def commit_transaction(self):
        self.active = False

    async def abort_transaction(self):
        self.active = False

    async def end_session(self):
        self.active = False

@asynccontextmanager
async def fake_session_ctx():
    session = FakeSession()
    try:
        yield session
    finally:
        await session.end_session()

class FakeDBWithSessions:
    def __init__(self):
        # Provide common collections used by usage tests
        self.subscriptions = FakeCollection()
        self.quota_limits = FakeCollection()

    # Motor-style start_session context manager
    def start_session(self):
        return fake_session_ctx()

