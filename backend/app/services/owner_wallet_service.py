from decimal import Decimal

from app.domain import finance_math as fm
from app.models import OwnerWalletTransaction

from .finance_service import FinanceService
from .locking import Data, Problem, State, invalid


class OwnerWalletService:
    def __init__(self, x: State):
        self.x = x

    def balances(self) -> Data:
        g = self.x.g
        return dict(
            business_cash_balance=g.business_cash_balance,
            owner_wallet_balance=g.owner_wallet_balance,
            min_cash_reserve=g.min_cash_reserve,
            total_withdrawn=g.owner_wallet_balance,
            safe_withdrawable_amount=fm.calculate_safe_withdrawable_amount(
                g.business_cash_balance, g.min_cash_reserve
            ),
        )

    def withdraw(self, amount: Decimal, note: str | None = None) -> Data:
        g = self.x.g
        if amount <= 0:
            invalid(field="amount")
        try:
            r = fm.apply_owner_withdrawal(
                fm.OwnerBalances(
                    g.business_cash_balance, g.owner_wallet_balance, g.min_cash_reserve
                ),
                amount,
            )
        except fm.InsufficientFundsError:
            raise Problem(
                422, "INSUFFICIENT_FUNDS", requested=amount, **self.balances()
            ) from None
        except fm.ReserveViolationError:
            raise Problem(
                422, "RESERVE_VIOLATION", requested=amount, **self.balances()
            ) from None
        j = FinanceService(self.x)
        oid = j.post(
            None,
            "OWNER_WITHDRAWAL",
            r.business_cash_delta,
            "OWNER_WITHDRAWAL",
            "Перевод в кошелёк",
            wallet=r.amount,
        )
        g.owner_wallet_balance = r.balances.owner_wallet_balance
        lid = j.flush(return_ledger=True)
        tx = OwnerWalletTransaction(
            operation_id=oid,
            ledger_entry_id=lid,
            game_session_id=g.id,
            game_day=g.current_day,
            tx_type="WITHDRAWAL_FROM_BUSINESS",
            amount=r.amount,
            wallet_balance_after=g.owner_wallet_balance,
            note=note,
        )
        self.x.db.add(tx)
        self.x.db.flush()
        return dict(
            transaction_id=tx.id,
            operation_id=oid,
            ledger_entry_id=lid,
            game_day=g.current_day,
            amount=r.amount,
            business_cash_balance_after=g.business_cash_balance,
            min_cash_reserve=g.min_cash_reserve,
            safe_withdrawable_amount_after=r.safe_withdrawable_after,
            owner_wallet_balance_after=g.owner_wallet_balance,
            operating_net_profit_affected=False,
            note=note,
        )
