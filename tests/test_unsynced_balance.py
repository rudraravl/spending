import unittest
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.models import Account, Base, Transaction
from services.account_service import (
    account_display_balance,
    anchor_reported_balance_to_ledger,
    display_balances_by_account,
    record_reported_balance,
)


class TestUnsyncedBalance(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.session = sessionmaker(bind=engine)()
        self.card = Account(name="Card", type="credit")
        self.session.add(self.card)
        self.session.flush()
        self._txn(-500.0)  # history that does not add up to the real balance

    def _txn(self, amount):
        self.session.add(Transaction(date=date(2026, 3, 1), amount=amount, merchant="m", account_id=self.card.id))
        self.session.flush()

    def _balance(self):
        by_acct = display_balances_by_account(self.session)[self.card.id]
        single, _ = account_display_balance(self.session, self.card)
        self.assertAlmostEqual(by_acct, single)
        return by_acct

    def test_synced_account_shows_bank_balance_unchanged(self):
        self.card.is_linked = True
        record_reported_balance(self.session, self.card, -100.0)
        self._txn(-40.0)
        self.assertAlmostEqual(self._balance(), -100.0)

    def test_unsynced_account_moves_with_new_transactions(self):
        record_reported_balance(self.session, self.card, -100.0)
        self._txn(-40.0)
        self._txn(60.0)
        self.assertAlmostEqual(self._balance(), -80.0)

    def test_unlinking_anchors_last_bank_balance(self):
        self.card.is_linked = True
        self.card.reported_balance = -100.0
        self.session.flush()
        self.card.is_linked = False
        anchor_reported_balance_to_ledger(self.session, self.card)
        self.assertAlmostEqual(self._balance(), -100.0)
        self._txn(-25.0)
        self.assertAlmostEqual(self._balance(), -125.0)

    def test_legacy_unanchored_balance_is_still_shown(self):
        self.card.reported_balance = -100.0
        self.session.flush()
        self._txn(-25.0)
        self.assertAlmostEqual(self._balance(), -100.0)

    def test_no_reported_balance_uses_ledger(self):
        self.assertAlmostEqual(self._balance(), -500.0)


if __name__ == "__main__":
    unittest.main()
