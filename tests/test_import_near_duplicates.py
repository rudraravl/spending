import os
import tempfile
import unittest
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.models import Account, Base, Transaction
from services.import_service import import_csv


class TestImportNearDuplicates(unittest.TestCase):
    """Bilt CSVs carry no ids and can re-date a charge between exports."""

    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.session = sessionmaker(bind=engine)()
        self.card = Account(name="Bilt", type="credit")
        self.session.add(self.card)
        self.session.flush()

    def _existing(self, day, amount, merchant):
        txn = Transaction(date=day, amount=amount, merchant=merchant, account_id=self.card.id, source="csv")
        self.session.add(txn)
        self.session.commit()
        return txn

    def _import(self, rows):
        # Bilt exports show charges as positive; the adapter flips them to outflows.
        fd, path = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(fd, "w") as f:
            f.write("Transaction Date,Amount,Description\n")
            for day, amount, merchant in rows:
                f.write(f"{day},{amount},{merchant}\n")
        try:
            return import_csv(self.session, path, self.card.id, "Bilt")
        finally:
            os.remove(path)

    def test_redated_charge_is_imported_and_flagged(self):
        old = self._existing(date(2026, 11, 29), -2865.81, "Bilt Housing Payment")
        out = self._import([("2026-11-30", 2865.81, "Bilt Housing Payment")])
        self.assertEqual(out.num_imported, 1)
        self.assertEqual(len(out.possible_duplicates), 1)
        pair = out.possible_duplicates[0]
        self.assertEqual(pair.existing_transaction_id, old.id)
        self.assertEqual(pair.new_transaction_id, out.imported_transaction_ids[0])

    def test_exact_restatement_is_skipped_not_flagged(self):
        self._existing(date(2026, 11, 29), -5.90, "Harbor Coffee")
        out = self._import([("2026-11-29", 5.90, "Harbor Coffee")])
        self.assertEqual(out.num_imported, 0)
        self.assertEqual(out.possible_duplicates, [])

    def test_repeat_purchase_next_to_a_restated_one_is_not_flagged(self):
        # Coffee on the 21st was imported before and is in this file again;
        # coffee on the 23rd is a second real purchase.
        self._existing(date(2026, 11, 21), -5.90, "Harbor Coffee")
        out = self._import([("2026-11-21", 5.90, "Harbor Coffee"), ("2026-11-23", 5.90, "Harbor Coffee")])
        self.assertEqual(out.num_imported, 1)
        self.assertEqual(out.possible_duplicates, [])

    def test_outside_window_or_different_amount_is_not_flagged(self):
        self._existing(date(2026, 11, 1), -5.90, "Harbor Coffee")
        self._existing(date(2026, 11, 20), -6.10, "Harbor Coffee")
        out = self._import([("2026-11-10", 5.90, "Harbor Coffee"), ("2026-11-21", 5.90, "Harbor Coffee")])
        self.assertEqual(out.num_imported, 2)
        self.assertEqual(out.possible_duplicates, [])

    def test_each_earlier_row_pairs_with_one_new_row(self):
        self._existing(date(2026, 11, 20), -5.90, "Harbor Coffee")
        out = self._import([("2026-11-21", 5.90, "Harbor Coffee"), ("2026-11-22", 5.90, "Harbor Coffee")])
        self.assertEqual(out.num_imported, 2)
        self.assertEqual(len(out.possible_duplicates), 1)

    def test_other_accounts_are_ignored(self):
        other = Account(name="Discover", type="credit")
        self.session.add(other)
        self.session.flush()
        self.session.add(Transaction(date=date(2026, 11, 29), amount=-20.0, merchant="Publix", account_id=other.id))
        self.session.commit()
        out = self._import([("2026-11-30", 20.0, "Publix")])
        self.assertEqual(out.possible_duplicates, [])


if __name__ == "__main__":
    unittest.main()
