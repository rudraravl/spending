"""Bulk edits set one category/subcategory and add or remove tags across many transactions."""

import unittest
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db.models import Account, Base, Category, Subcategory, Tag, Transaction
from services.transaction_service import bulk_update_transactions, create_transaction


class TestBulkUpdate(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.s = sessionmaker(bind=engine)()
        food = Category(name="Food")
        travel = Category(name="Travel")
        self.s.add_all([food, travel])
        self.s.flush()
        self.grocery = Subcategory(name="Grocery", category_id=food.id)
        self.flights = Subcategory(name="Flights", category_id=travel.id)
        acct = Account(name="Bank", type="checking")
        self.trip = Tag(name="Trip")
        self.work = Tag(name="Work")
        self.s.add_all([self.grocery, self.flights, acct, self.trip, self.work])
        self.s.commit()
        self.food, self.travel, self.acct = food, travel, acct

    def tearDown(self):
        self.s.close()

    def _txn(self, tag_ids=None):
        return create_transaction(self.s, date(2026, 9, 1), -5.0, "Store", self.acct.id,
                                  self.food.id, self.grocery.id, tag_ids=tag_ids)

    def _tag_names(self, txn):
        self.s.refresh(txn)
        return sorted(t.name for t in txn.tags)

    def test_sets_category_and_subcategory_on_every_transaction(self):
        a, b = self._txn(), self._txn()
        result = bulk_update_transactions(self.s, [a.id, b.id],
                                          category_id=self.travel.id, subcategory_id=self.flights.id)
        self.assertEqual(result, {"updated": 2, "skipped_transfers": 0})
        for t in (a, b):
            self.s.refresh(t)
            self.assertEqual((t.category_id, t.subcategory_id), (self.travel.id, self.flights.id))

    def test_adds_and_removes_tags_keeping_others(self):
        a = self._txn([self.work.id])
        b = self._txn([self.trip.id, self.work.id])
        bulk_update_transactions(self.s, [a.id, b.id], add_tag_ids=[self.trip.id])
        self.assertEqual(self._tag_names(a), ["Trip", "Work"])
        self.assertEqual(self._tag_names(b), ["Trip", "Work"])
        bulk_update_transactions(self.s, [a.id, b.id], remove_tag_ids=[self.work.id])
        self.assertEqual(self._tag_names(a), ["Trip"])
        self.assertEqual(self._tag_names(b), ["Trip"])

    def test_transfers_keep_their_category_but_get_tags(self):
        t = self._txn()
        t.is_transfer = True
        self.s.commit()
        result = bulk_update_transactions(self.s, [t.id], category_id=self.travel.id,
                                          subcategory_id=self.flights.id, add_tag_ids=[self.trip.id])
        self.assertEqual(result["skipped_transfers"], 1)
        self.s.refresh(t)
        self.assertEqual(t.category_id, self.food.id)
        self.assertEqual(self._tag_names(t), ["Trip"])

    def test_rejects_subcategory_from_another_category(self):
        t = self._txn()
        with self.assertRaises(ValueError):
            bulk_update_transactions(self.s, [t.id], category_id=self.food.id, subcategory_id=self.flights.id)

    def test_rejects_unknown_ids_without_changing_anything(self):
        t = self._txn()
        with self.assertRaises(ValueError):
            bulk_update_transactions(self.s, [t.id, 9999], add_tag_ids=[self.trip.id])
        self.s.rollback()
        self.assertEqual(self._tag_names(t), [])

    def test_rejects_empty_or_conflicting_requests(self):
        t = self._txn()
        with self.assertRaises(ValueError):
            bulk_update_transactions(self.s, [t.id])
        with self.assertRaises(ValueError):
            bulk_update_transactions(self.s, [t.id], add_tag_ids=[self.trip.id], remove_tag_ids=[self.trip.id])
        with self.assertRaises(ValueError):
            bulk_update_transactions(self.s, [t.id], category_id=self.food.id)
        with self.assertRaises(ValueError):
            bulk_update_transactions(self.s, [], add_tag_ids=[self.trip.id])


class TestBulkUpdateEndpoint(unittest.TestCase):
    def setUp(self):
        from backend.app.deps import get_db_session
        from backend.main import app

        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        self.s = Session()
        cat = Category(name="Food")
        self.s.add(cat)
        self.s.flush()
        sub = Subcategory(name="Grocery", category_id=cat.id)
        acct = Account(name="Bank", type="checking")
        self.tag = Tag(name="Trip")
        self.s.add_all([sub, acct, self.tag])
        self.s.commit()
        self.txn = create_transaction(self.s, date(2026, 9, 1), -5.0, "Store", acct.id, cat.id, sub.id)

        def override():
            session = Session()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db_session] = override
        self.app = app
        self.client = TestClient(app)

    def tearDown(self):
        from backend.app.deps import get_db_session

        self.app.dependency_overrides.pop(get_db_session, None)
        self.s.close()

    def test_bulk_update_endpoint(self):
        r = self.client.post("/api/transactions/bulk-update",
                             json={"transaction_ids": [self.txn.id], "add_tag_ids": [self.tag.id]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"updated": 1, "skipped_transfers": 0})
        self.s.expire_all()
        self.assertEqual([t.name for t in self.s.get(Transaction, self.txn.id).tags], ["Trip"])

    def test_bulk_update_endpoint_rejects_bad_request(self):
        r = self.client.post("/api/transactions/bulk-update", json={"transaction_ids": [self.txn.id]})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
