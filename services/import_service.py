"""
Import Service - CSV import and deduplication logic.

Handles:
- CSV parsing via adapters
- Deduplication (check for existing transactions)
- Transaction insertion
- Account and category management
"""

from datetime import timedelta
from typing import List, Optional, NamedTuple
import pandas as pd

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from db.models import Transaction, Account, Category, Subcategory
from adapters.base_adapter import BaseAdapter
from adapters.generic_adapter import GenericAdapter
from adapters.wells_adapter import WellsAdapter
from adapters.bilt_adapter import BiltAdapter
from adapters.discover_adapter import DiscoverAdapter
from adapters.citi_adapter import CitiAdapter
from adapters.chase_adapter import ChaseCreditCardAdapter, ChaseCheckingAdapter
from adapters.capital_one_adapter import CapitalOneAdapter
from services.rule_service import apply_rules_to_transaction, list_rules
from services.account_service import ASSET_ACCOUNT_TYPES, record_reported_balance


# Adapter registry
ADAPTERS = {
    'Generic': GenericAdapter,
    'Wells': WellsAdapter,
    'Bilt': BiltAdapter,
    'Discover': DiscoverAdapter,
    'Citi': CitiAdapter,
    'Chase (Credit Card)': ChaseCreditCardAdapter,
    'Chase (Checking)': ChaseCheckingAdapter,
    'Capital One': CapitalOneAdapter,
}


def get_available_adapters() -> List[str]:
    """Get list of available adapter names."""
    return list(ADAPTERS.keys())


# Banks without transaction ids (e.g. Bilt) can re-date a charge between exports
# (pending -> posted), which slips past exact date/amount/merchant dedupe.
NEAR_DUPLICATE_WINDOW_DAYS = 3


class PossibleDuplicate(NamedTuple):
    new_transaction_id: int
    existing_transaction_id: int


class ImportCsvOutcome(NamedTuple):
    num_imported: int
    skipped: List[dict]
    imported_transaction_ids: List[int]
    possible_duplicates: List[PossibleDuplicate] = []


def preview_csv(
    file_path: str,
    adapter_name: str,
    **adapter_kwargs,
) -> pd.DataFrame:
    """
    Preview parsed CSV data without inserting into database.
    
    Args:
        file_path: Path to CSV file
        adapter_name: Name of adapter to use
        **adapter_kwargs: Additional arguments for the adapter (required for 'generic')
        
    Returns:
        Parsed DataFrame
    """
    
    # Get adapter
    adapter = _get_adapter(adapter_name, **adapter_kwargs)
    
    # Parse
    parsed = adapter.parse(file_path)
    
    return parsed


def import_csv(
    session: Session,
    file_path: str,
    account_id: int,
    adapter_name: str,
    **adapter_kwargs,
) -> ImportCsvOutcome:
    """
    Import CSV file into database.

    Returns imported row ids for transfer matching after commit.
    """
    # Verify account exists
    account = session.query(Account).filter(Account.id == account_id).first()
    if not account:
        raise ValueError(f"Account with id {account_id} does not exist")
    
    # Read and parse CSV
    adapter = _get_adapter(adapter_name, **adapter_kwargs)
    parsed = adapter.parse(file_path)
    
    # Import transactions
    num_imported = 0
    skipped = []
    imported_transaction_ids: List[int] = []
    # Existing rows this file re-states exactly: they are accounted for, so they
    # cannot also be the earlier copy of a different row in the file.
    restated_existing_ids: set[int] = set()

    # Default to "Other" / "Uncategorized"; rules may override per row.
    other_category = ensure_category(session, "Other")
    other_subcategory = ensure_subcategory(session, "Uncategorized", other_category.id)
    rules = list_rules(session)

    for _, row in parsed.iterrows():
        transaction = None
        try:
            # Source/external_id are optional and adapter-specific; default to simple
            # "csv" source with no external id when not provided.
            source = getattr(row, "source", "csv")
            external_id = getattr(row, "external_id", None)

            # Check for duplicate: prefer external_id+source when both are present,
            # otherwise fall back to legacy date/amount/merchant/account match.
            existing = _find_existing_transaction(session, row, account_id, source, external_id)
            if existing is not None:
                restated_existing_ids.add(int(existing.id))
                skipped.append({
                    'date': row['date'],
                    'amount': row['amount'],
                    'merchant': row['merchant'],
                    'reason': 'duplicate',
                })
                continue

            transaction = Transaction(
                date=pd.to_datetime(row['date']).date()
                if isinstance(row['date'], str)
                else row['date'],
                amount=float(row['amount']),
                merchant=str(row['merchant']),
                account_id=account_id,
                category_id=other_category.id,
                subcategory_id=other_subcategory.id,
                notes=None,
                source=source,
                external_id=external_id,
            )
            session.add(transaction)
            # Apply auto-categorization rules during import only.
            apply_rules_to_transaction(session, transaction, rules)
            session.flush()
            imported_transaction_ids.append(transaction.id)
            num_imported += 1

        except SQLAlchemyError:
            # A failed flush leaves the session unusable; abort the whole import
            # rather than reporting every later row as skipped.
            session.rollback()
            raise
        except Exception as e:
            if transaction is not None and transaction in session:
                session.expunge(transaction)
            skipped.append({
                'date': row.get('date'),
                'amount': row.get('amount'),
                'merchant': row.get('merchant'),
                'reason': str(e),
            })
    
    # Bank-reported balance from CSV (checking/savings/cash/investment only)
    reported = adapter.reported_balance_from_import(file_path)
    if reported is not None and account.type in ASSET_ACCOUNT_TYPES:
        record_reported_balance(session, account, float(reported))

    possible_duplicates = find_possible_duplicates(
        session, account_id, imported_transaction_ids, exclude_existing_ids=restated_existing_ids
    )

    session.commit()

    return ImportCsvOutcome(num_imported, skipped, imported_transaction_ids, possible_duplicates)


def find_possible_duplicates(
    session: Session,
    account_id: int,
    new_transaction_ids: List[int],
    *,
    exclude_existing_ids: set[int] = frozenset(),
    window_days: int = NEAR_DUPLICATE_WINDOW_DAYS,
) -> List[PossibleDuplicate]:
    """
    Pair newly imported rows with earlier rows on the same account that have the same
    amount and merchant a few days apart: likely the same charge, re-dated by the bank.

    Flagged for the user to decide rather than skipped, since two real identical
    charges a day apart (coffee, transit) are common. Each earlier row pairs with at
    most one new row.
    """
    if not new_transaction_ids:
        return []
    new_ids = set(new_transaction_ids)
    new_rows = (
        session.query(Transaction)
        .filter(Transaction.id.in_(new_ids))
        .order_by(Transaction.date.asc(), Transaction.id.asc())
        .all()
    )
    claimed: set[int] = set(exclude_existing_ids)
    pairs: List[PossibleDuplicate] = []
    for new in new_rows:
        candidates = (
            session.query(Transaction)
            .filter(
                Transaction.account_id == account_id,
                Transaction.amount == new.amount,
                Transaction.merchant == new.merchant,
                Transaction.date >= new.date - timedelta(days=window_days),
                Transaction.date <= new.date + timedelta(days=window_days),
                Transaction.id.notin_(new_ids | claimed),
            )
            .all()
        )
        if not candidates:
            continue
        match = min(candidates, key=lambda t: (abs((t.date - new.date).days), t.id))
        claimed.add(int(match.id))
        pairs.append(PossibleDuplicate(int(new.id), int(match.id)))
    return pairs


def _get_adapter(adapter_name: str, **kwargs) -> BaseAdapter:
    """Get an adapter instance by name."""
    if adapter_name not in ADAPTERS:
        raise ValueError(f"Unknown adapter: {adapter_name}. Available: {list(ADAPTERS.keys())}")
    
    adapter_class = ADAPTERS[adapter_name]
    
    # For Generic adapter, require kwargs
    if adapter_name == 'Generic':
        if not kwargs:
            raise ValueError("Generic adapter requires: date_col, amount_col, merchant_col")
        return adapter_class(**kwargs)
    
    # For specific adapters, no kwargs needed
    return adapter_class()


def _find_existing_transaction(
    session: Session,
    row: pd.Series,
    account_id: int,
    source: str,
    external_id: Optional[str],
) -> Optional[Transaction]:
    """
    Return the transaction this row duplicates, if it is already in the database.

    Preferred dedupe: (source, external_id) when both are present.
    Fallback dedupe: identical (date, amount, merchant, account_id).
    """
    if external_id:
        existing = (
            session.query(Transaction)
            .filter(
                Transaction.source == source,
                Transaction.external_id == external_id,
            )
            .first()
        )
        if existing:
            return existing

    transaction_date = (
        pd.to_datetime(row["date"]).date()
        if isinstance(row["date"], str)
        else row["date"]
    )

    existing = (
        session.query(Transaction)
        .filter(
            Transaction.date == transaction_date,
            Transaction.amount == float(row["amount"]),
            Transaction.merchant == str(row["merchant"]),
            Transaction.account_id == account_id,
        )
        .first()
    )

    return existing


def ensure_category(session: Session, category_name: str) -> Category:
    """
    Ensure a category exists, creating it if necessary.
    
    Args:
        session: Database session
        category_name: Name of the category
        
    Returns:
        Category object
    """
    category = session.query(Category).filter(Category.name == category_name).first()
    
    if not category:
        category = Category(name=category_name)
        session.add(category)
        session.commit()
    
    return category


def ensure_subcategory(session: Session, subcategory_name: str, category_id: int) -> Subcategory:
    """
    Ensure a subcategory exists, creating it if necessary.
    
    Args:
        session: Database session
        subcategory_name: Name of the subcategory
        category_id: ID of the parent category
        
    Returns:
        Subcategory object
    """
    subcategory = session.query(Subcategory).filter(
        Subcategory.name == subcategory_name,
        Subcategory.category_id == category_id
    ).first()
    
    if not subcategory:
        # Verify category exists
        category = session.query(Category).filter(Category.id == category_id).first()
        if not category:
            raise ValueError(f"Category with id {category_id} does not exist")
        
        subcategory = Subcategory(name=subcategory_name, category_id=category_id)
        session.add(subcategory)
        session.commit()
    
    return subcategory
