from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.deps import get_db_session
from backend.app.schemas import (
    BudgetCategoryCreateIn,
    BudgetCategoryOut,
    BudgetCategoryUpdateIn,
    ZbbAssignIn,
    ZbbMonthOut,
    ZbbMoveMoneyIn,
    ZbbQuickAssignIn,
    ZbbRolloverSettingOut,
    ZbbRolloverSettingUpdateIn,
)
from services.zbb_service import (
    assign_amount,
    create_budget_category,
    delete_budget_category as delete_zbb_budget_category,
    get_budget_start_month,
    get_month_overview,
    get_rollover_mode,
    list_budget_categories,
    move_money,
    quick_assign,
    set_budget_start_month,
    set_rollover_mode,
    update_budget_category,
)


router = APIRouter(tags=["budgets"])


@router.get("/api/budgets/zbb/months", response_model=ZbbMonthOut)
def get_zbb_month(
    year: int = Query(...),
    month: int = Query(...),
    session: Session = Depends(get_db_session),
) -> ZbbMonthOut:
    if month < 1 or month > 12:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="month must be 1..12")
    # Reads can seed first-run envelopes, so commit like the mutations do.
    out = get_month_overview(session, year, month)
    session.commit()
    return ZbbMonthOut(**out)


@router.patch("/api/budgets/zbb/months/{year}/{month}/assign", response_model=ZbbMonthOut)
def patch_zbb_assign(
    year: int,
    month: int,
    payload: ZbbAssignIn,
    session: Session = Depends(get_db_session),
) -> ZbbMonthOut:
    try:
        out = assign_amount(
            session,
            year=year,
            month=month,
            category_id=payload.category_id,
            assigned=payload.assigned,
        )
        session.commit()
        return ZbbMonthOut(**out)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/api/budgets/zbb/months/{year}/{month}/move-money", response_model=ZbbMonthOut)
def post_zbb_move_money(
    year: int,
    month: int,
    payload: ZbbMoveMoneyIn,
    session: Session = Depends(get_db_session),
) -> ZbbMonthOut:
    try:
        out = move_money(
            session,
            year=year,
            month=month,
            from_category_id=payload.from_category_id,
            to_category_id=payload.to_category_id,
            amount=payload.amount,
        )
        session.commit()
        return ZbbMonthOut(**out)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/api/budgets/zbb/months/{year}/{month}/quick-assign", response_model=ZbbMonthOut)
def post_zbb_quick_assign(
    year: int,
    month: int,
    payload: ZbbQuickAssignIn,
    session: Session = Depends(get_db_session),
) -> ZbbMonthOut:
    try:
        out = quick_assign(
            session,
            year=year,
            month=month,
            strategy=payload.strategy,
            category_ids=payload.category_ids,
        )
        session.commit()
        return ZbbMonthOut(**out)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.get("/api/budgets/zbb/settings", response_model=ZbbRolloverSettingOut)
def get_zbb_settings(session: Session = Depends(get_db_session)) -> ZbbRolloverSettingOut:
    mode = get_rollover_mode(session)
    start = get_budget_start_month(session)
    session.commit()
    return ZbbRolloverSettingOut(
        rollover_mode=mode,
        budget_start_year=start[0] if start else None,
        budget_start_month=start[1] if start else None,
    )


@router.patch("/api/budgets/zbb/settings", response_model=ZbbRolloverSettingOut)
def patch_zbb_settings(
    payload: ZbbRolloverSettingUpdateIn,
    session: Session = Depends(get_db_session),
) -> ZbbRolloverSettingOut:
    try:
        if payload.rollover_mode is not None:
            set_rollover_mode(session, payload.rollover_mode)
        if payload.clear_budget_start:
            set_budget_start_month(session, None, None)
        elif payload.budget_start_year is not None:
            set_budget_start_month(session, payload.budget_start_year, payload.budget_start_month)
        mode = get_rollover_mode(session)
        start = get_budget_start_month(session)
        session.commit()
        return ZbbRolloverSettingOut(
            rollover_mode=mode,
            budget_start_year=start[0] if start else None,
            budget_start_month=start[1] if start else None,
        )
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.get("/api/budgets/zbb/categories", response_model=list[BudgetCategoryOut])
def get_zbb_categories(session: Session = Depends(get_db_session)) -> list[BudgetCategoryOut]:
    out = list_budget_categories(session)
    session.commit()
    return [BudgetCategoryOut(**row) for row in out]


@router.post("/api/budgets/zbb/categories", response_model=BudgetCategoryOut, status_code=status.HTTP_201_CREATED)
def post_zbb_category(
    payload: BudgetCategoryCreateIn,
    session: Session = Depends(get_db_session),
) -> BudgetCategoryOut:
    try:
        created = create_budget_category(
            session,
            name=payload.name,
            txn_category_id=payload.txn_category_id,
            txn_subcategory_id=payload.txn_subcategory_id,
            monthly_target=payload.monthly_target,
            funded_account_ids=payload.funded_account_ids,
        )
        session.commit()
        return BudgetCategoryOut(**created)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.patch("/api/budgets/zbb/categories/{budget_category_id}", response_model=BudgetCategoryOut)
def patch_zbb_category(
    budget_category_id: int,
    payload: BudgetCategoryUpdateIn,
    session: Session = Depends(get_db_session),
) -> BudgetCategoryOut:
    try:
        # Only forward fields the client sent, so a rename doesn't clear the mapping.
        fields = payload.model_dump(include=payload.model_fields_set)
        updated = update_budget_category(session, budget_category_id, **fields)
        session.commit()
        return BudgetCategoryOut(**updated)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.delete("/api/budgets/zbb/categories/{budget_category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_zbb_category(
    budget_category_id: int,
    session: Session = Depends(get_db_session),
) -> None:
    try:
        delete_zbb_budget_category(session, budget_category_id)
        session.commit()
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e

