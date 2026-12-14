from __future__ import annotations

from datetime import datetime
from datetime import date as Date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, model_validator

from services.recurring_service import RecurringSeriesFingerprint
from utils.timestamps import as_utc

# Stored timestamps are UTC but come back from SQLite naive; serialize with an
# explicit offset so clients don't read them as local time.
UTCDateTime = Annotated[datetime, AfterValidator(as_utc)]


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: str
    currency: str
    created_at: UTCDateTime | None = None
    is_linked: bool = False
    provider: str | None = None
    external_id: str | None = None
    institution_name: str | None = None
    last_synced_at: UTCDateTime | None = None
    reported_balance: float | None = None
    reported_balance_at: UTCDateTime | None = None
    # Display balance (same logic as GET …/summary: reported for asset types when set, else ledger sum)
    balance: float
    is_robinhood_crypto: bool = False
    is_budget_account: bool = False


class AccountCreate(BaseModel):
    name: str
    type: str
    currency: str | None = None


class AccountUpdate(BaseModel):
    type: str | None = None
    is_robinhood_crypto: bool | None = None
    is_budget_account: bool | None = None


class AccountSummaryOut(BaseModel):
    account_id: int
    balance: float
    ledger_balance: float


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: UTCDateTime | None = None


class CategoryCreate(BaseModel):
    name: str


class SubcategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category_id: int
    created_at: UTCDateTime | None = None


class SubcategoryCreate(BaseModel):
    category_id: int
    name: str


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: UTCDateTime | None = None
    last_used_at: UTCDateTime | None = None


class TagCreate(BaseModel):
    name: str


class NameUpdate(BaseModel):
    """Body for renaming a category, subcategory, or tag."""

    name: str


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: Date
    amount: float
    merchant: str
    notes: str | None = None

    account_id: int | None = None
    account_name: str | None = None

    category_id: int | None = None
    category_name: str | None = None

    subcategory_id: int | None = None
    subcategory_name: str | None = None

    tag_ids: list[int] = []
    tag_names: list[str] = []

    is_transfer: bool = False
    has_splits: bool = False
    transfer_group_id: int | None = None


class TransactionCreate(BaseModel):
    date: Date
    amount: float
    merchant: str
    account_id: int
    category_id: int
    subcategory_id: int
    notes: str | None = None
    tag_ids: list[int] | None = None
    source: str | None = None
    external_id: str | None = None


class TransactionUpdate(BaseModel):
    # All fields are optional; endpoint uses `exclude_unset=True` to preserve null vs omitted.
    date: Date | None = None
    amount: float | None = None
    merchant: str | None = None
    account_id: int | None = None
    category_id: int | None = None
    subcategory_id: int | None = None
    notes: str | None = None
    tag_ids: list[int] | None = None


class TransactionBulkUpdate(BaseModel):
    transaction_ids: list[int]
    category_id: int | None = None
    subcategory_id: int | None = None
    add_tag_ids: list[int] = []
    remove_tag_ids: list[int] = []


class TransactionBulkUpdateOut(BaseModel):
    updated: int
    skipped_transfers: int


class TransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: float
    date: Date
    notes: str | None = None


class TransferLinkExisting(BaseModel):
    """Unordered pair of transaction ids (one outflow, one inflow; any account types)."""

    transaction_id_a: int
    transaction_id_b: int
    canonical_amount: float | None = None
    notes: str | None = None


class TransferUnlinkExisting(BaseModel):
    transaction_id_a: int
    transaction_id_b: int


class TransferMatchTxnBrief(BaseModel):
    id: int
    date: str
    amount: float
    merchant: str
    account_id: int
    account_name: str | None = None
    account_type: str | None = None


class TransferMatchCandidateOut(BaseModel):
    kind: Literal["card_payment", "asset_transfer"] = "card_payment"
    asset_transaction_id: int
    credit_transaction_id: int
    canonical_amount: float
    amount_delta: float
    date_delta_days: int
    confidence: Literal["high", "medium", "low"] = "medium"
    reasons: list[str] = []
    duplicate_of_transfer_group_id: int | None = None
    asset: TransferMatchTxnBrief
    credit: TransferMatchTxnBrief


class TransferMatchCandidatesResponse(BaseModel):
    candidates: list[TransferMatchCandidateOut]


class TransferLinkExistingResponse(BaseModel):
    transfer_group_id: int


class TransferUnlinkExistingResponse(BaseModel):
    transfer_group_id: int


class TransactionSplitIn(BaseModel):
    category_id: int
    subcategory_id: int
    amount: float
    notes: str | None = None


class TransactionSplitOut(BaseModel):
    id: int
    category_id: int
    category_name: str | None = None
    subcategory_id: int
    subcategory_name: str | None = None
    amount: float
    notes: str | None = None


class CsvInferredDateRange(BaseModel):
    min_date: Date
    max_date: Date


class CsvPreviewResponse(BaseModel):
    rows_detected: int
    raw_columns: list[str]
    preview_rows: list[dict[str, object]]
    inferred_date_range: CsvInferredDateRange | None = None


class ImportDuplicateTxnBrief(BaseModel):
    id: int
    date: Date
    amount: float
    merchant: str


class ImportPossibleDuplicateOut(BaseModel):
    """A newly imported row that looks like an earlier row the bank re-dated."""

    new: ImportDuplicateTxnBrief
    existing: ImportDuplicateTxnBrief


class CsvImportResult(BaseModel):
    num_imported: int
    skipped: list[dict[str, object]] = []
    imported_transaction_ids: list[int] = []
    transfer_match_candidates: list[TransferMatchCandidateOut] = []
    possible_duplicates: list[ImportPossibleDuplicateOut] = []


class PaymentsHoldoutResponse(BaseModel):
    """Rows still categorized under Bills → Payments (for migration review)."""

    count: int
    transaction_ids: list[int] = []


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    priority: int
    field: str
    operator: str
    value: str
    category_id: int
    subcategory_id: int


class RuleCreate(BaseModel):
    priority: int
    field: str
    operator: str
    value: str
    category_id: int
    subcategory_id: int


class RuleUpdate(BaseModel):
    priority: int | None = None
    field: str | None = None
    operator: str | None = None
    value: str | None = None
    category_id: int | None = None
    subcategory_id: int | None = None


class RuleMeta(BaseModel):
    allowed_fields: list[str]
    allowed_operators: list[str]


class RecurringSeriesBulkCategoryUpdateIn(RecurringSeriesFingerprint):
    category_id: int
    subcategory_id: int


class ZbbCategoryRowOut(BaseModel):
    category_id: int
    category_name: str
    txn_category_id: int | None = None
    txn_subcategory_id: int | None = None
    txn_category_name: str | None = None
    txn_subcategory_name: str | None = None
    assigned: float
    activity: float
    rollover: float
    available: float
    target: float | None = None
    underfunded: float = 0.0
    last_month_assigned: float = 0.0
    avg_spent: float = 0.0
    funded_account_ids: list[int] = []


class ZbbAccountOut(BaseModel):
    id: int
    name: str
    type: str
    balance: float


class ZbbMonthTotalsOut(BaseModel):
    assigned: float
    activity: float
    available: float
    income: float
    unbudgeted: float
    overspent: float
    overspent_count: int
    underfunded: float
    reset_overspending: float
    uncategorized_count: int
    off_budget_transfers: float = 0.0


class ZbbUnbudgetedOut(BaseModel):
    txn_category_id: int | None = None
    txn_category_name: str
    amount: float


class ZbbOffBudgetTransferOut(BaseModel):
    account_id: int
    account_name: str
    amount: float


class ZbbOffBudgetAccountOut(BaseModel):
    id: int
    name: str
    type: str
    budget_category_id: int | None = None


class ZbbMonthOut(BaseModel):
    year: int
    month: int
    rollover_mode: str
    budget_start_year: int
    budget_start_month: int
    budget_start_is_set: bool
    is_before_budget_start: bool = False
    horizon_year: int
    horizon_month: int
    ready_to_assign: float
    cash_on_budget: float
    accounts: list[ZbbAccountOut]
    totals: ZbbMonthTotalsOut
    unbudgeted: list[ZbbUnbudgetedOut]
    off_budget_transfers: list[ZbbOffBudgetTransferOut] = []
    off_budget_accounts: list[ZbbOffBudgetAccountOut] = []
    rows: list[ZbbCategoryRowOut]


class ZbbAssignIn(BaseModel):
    category_id: int
    assigned: float


class ZbbMoveMoneyIn(BaseModel):
    """None on either side means Ready to Assign."""

    from_category_id: int | None = None
    to_category_id: int | None = None
    amount: float


class ZbbQuickAssignIn(BaseModel):
    strategy: Literal["targets", "last_month", "avg_spent", "clear"]
    category_ids: list[int] | None = None


class ZbbRolloverSettingOut(BaseModel):
    rollover_mode: str
    budget_start_year: int | None = None
    budget_start_month: int | None = None


class ZbbRolloverSettingUpdateIn(BaseModel):
    rollover_mode: Literal["strict", "flexible"] | None = None
    clear_budget_start: bool = False
    budget_start_year: int | None = None
    budget_start_month: int | None = None

    @model_validator(mode="after")
    def budget_start_patch_consistency(self) -> ZbbRolloverSettingUpdateIn:
        if self.clear_budget_start and (
            self.budget_start_year is not None or self.budget_start_month is not None
        ):
            raise ValueError("Do not set budget_start_year/month when clear_budget_start is true")
        if (self.budget_start_year is not None) ^ (self.budget_start_month is not None):
            raise ValueError("budget_start_year and budget_start_month must be set together")
        if self.budget_start_month is not None and not (1 <= int(self.budget_start_month) <= 12):
            raise ValueError("budget_start_month must be 1..12")
        if (
            self.rollover_mode is None
            and not self.clear_budget_start
            and self.budget_start_year is None
            and self.budget_start_month is None
        ):
            raise ValueError("No changes provided")
        return self


class BudgetCategoryOut(BaseModel):
    id: int
    name: str
    is_system: bool = False
    system_kind: str | None = None
    linked_account_id: int | None = None
    txn_category_id: int | None = None
    txn_subcategory_id: int | None = None
    txn_category_name: str | None = None
    txn_subcategory_name: str | None = None
    monthly_target: float | None = None
    funded_account_ids: list[int] = []


class BudgetCategoryCreateIn(BaseModel):
    name: str
    txn_category_id: int | None = None
    txn_subcategory_id: int | None = None
    monthly_target: float | None = None
    funded_account_ids: list[int] | None = None


class BudgetCategoryUpdateIn(BaseModel):
    """Omitted fields are left unchanged; send null to clear a mapping or target."""

    name: str | None = None
    txn_category_id: int | None = None
    txn_subcategory_id: int | None = None
    monthly_target: float | None = None
    # Off-budget accounts whose incoming transfers come out of this envelope (replaces the set).
    funded_account_ids: list[int] | None = None


# --- Investments / portfolio ---


class InvestmentHistoryPointOut(BaseModel):
    captured_at: str | None
    total_value: float
    cash_balance: float
    positions_value: float
    currency: str


class InvestmentAllocationRowOut(BaseModel):
    symbol: str
    market_value: float
    shares: float
    cost_basis: float | None = None
    gain: float | None = None
    gain_pct: float | None = None
    percent_of_grand_total: float | None = None


class InvestmentAccountSummaryRow(BaseModel):
    account_id: int
    name: str
    institution_name: str | None = None
    currency: str
    total_value: float
    cash_balance: float | None = None
    positions_count: int
    unknown_on_account: float
    last_snapshot_at: str | None = None


class InvestmentsSummaryOut(BaseModel):
    grand_total: float
    total_cash: float
    accounts: list[InvestmentAccountSummaryRow]
    allocation: list[InvestmentAllocationRowOut]
    day_change_pct: float | None = None
    total_cost_basis: float = 0.0
    total_gain: float = 0.0


class InvestmentManualPositionCreate(BaseModel):
    symbol: str | None = None
    quantity: float
    cost_basis_total: float | None = None
    as_of_date: Date
    notes: str | None = None


class InvestmentManualPositionUpdate(BaseModel):
    symbol: str | None = None
    quantity: float | None = None
    cost_basis_total: float | None = None
    as_of_date: Date | None = None
    notes: str | None = None


class InvestmentManualPositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    symbol: str | None = None
    quantity: float
    cost_basis_total: float | None = None
    as_of_date: Date
    notes: str | None = None


class InvestmentReclassifyIn(BaseModel):
    account_id: int | None = None


class InvestmentReclassifyOut(BaseModel):
    updated_count: int

