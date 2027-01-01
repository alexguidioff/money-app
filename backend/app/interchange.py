"""Formato di scambio: un foglio per entita', nessuna formula.

E' il formato che l'app usa per esportare e reimportare i propri dati, e
sostituisce la lettura del workbook originale con i suoi range di celle
cablati. Regole del contratto:

- un foglio per entita', con intestazioni testuali stabili sulla riga 1;
- date e importi scritti come testo ISO (``2026-08-31``) e numeri semplici,
  per non dipendere dalle impostazioni locali di chi apre il file;
- nessuna formula, nessuna formattazione: il file trasporta dati, non calcoli;
- restano fuori solo i campi che l'app sa ricostruire da se' (la data di
  competenza, che dipende dalle impostazioni dello shift entrate) e le
  coordinate del vecchio workbook, che con esso spariscono. Tutto il resto
  viene trasportato, anche quando somiglia a un dato calcolato: il saldo
  progressivo dei movimenti, per esempio, nessuno lo ricalcola;
- il foglio ``Meta`` dichiara versione del formato e istante di esportazione.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (Account, AccountValuation, AppSetting, BudgetPlan, Category, CategorizationRule, Event, Goal,
                     GoalMilestone, ImportBatch, IncomeStream, ProjectionScenario,
                     RetirementProfile, InvestmentInstrument, InvestmentTransaction,
                     InvestmentTransactionDetail,
                     LiabilityProfile, LiabilityTransactionDetail, LookupOption, Note, Transaction, TransactionEvent,
                     TransactionLedgerLink)

FORMAT_VERSION = "1.18"


def _cell(value: Any) -> Any:
    """Normalizza un valore per la scrittura: date ISO, decimali come float."""
    if value is None:
        return None
    if isinstance(value, datetime):
        # Un istante va scritto per intero: la sola data perderebbe l'ora, e
        # nello storico degli import l'ora e' l'unica cosa che distingue due
        # import dello stesso giorno.
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


SHEETS: dict[str, tuple[Any, list[str]]] = {
    # Le categorie vengono prima di chi le nomina: il foglio si legge da solo e
    # un padre puo' stare in una riga sotto il figlio.
    "Categorie": (Category, ["id", "parent_id", "name", "position", "active", "scope", "essenziale"]),
    "Conti": (Account, ["id", "source_group", "name", "currency", "starting_balance", "current_balance", "status",
                        "counts_in_net_worth", "is_active", "is_liquid", "notes", "needs_manual_valuation", "is_broker"]),
    "ValutazioniConti": (AccountValuation, ["id", "account_id", "observed_on", "value", "notes"]),
    "Debiti": (LiabilityProfile, ["id", "account_id", "debt_type", "original_principal", "annual_rate",
                                   "rate_type", "payment_frequency", "payment_structure", "start_date",
                                   "repayment_start_date", "end_date", "planned_drawdowns", "grace_interest",
                                   "status", "notes", "kind", "credit_limit"]),
    "RateDebiti": (LiabilityTransactionDetail, ["id", "liability_account_id", "transaction_id",
                                                 "refund_of_id", "kind", "principal_amount",
                                                 "interest_amount", "is_classified"]),
    "Movimenti": (Transaction, ["id", "occurred_on", "transaction_type", "category_id", "amount", "account_type",
                                "account_name", "destination_type", "destination_name", "goal", "details",
                                "balance", "is_recurring_template", "recurrence_rule", "recurrence_end_date",
                                "recurrence_parent_id", "counts_in_budget", "refund_of_id", "incomplete_accepted",
                                # In fondo, e non accanto a `destination_name`: la
                                # colonna nuova sta dove non sposta le altre, cosi'
                                # un file scritto prima si legge ancora.
                                "destination_amount",
                                # La valuta del movimento, che e' quella del suo
                                # conto: senza, un ripristino riporterebbe in euro
                                # i movimenti di un conto in franchi.
                                "currency",
                                # Il collegamento alla spesa su Balancia.
                                "balancia_url"]),
    # La valuta del piano: senza, un ripristino rimetterebbe in euro il piano
    # in franchi della stessa categoria - e le due righe sono due righe, quindi
    # la seconda sovrascriverebbe la prima invece di affiancarsi.
    "Budget": (BudgetPlan, ["id", "period", "budget_type", "category_id", "amount", "currency"]),
    "Obiettivi": (Goal, ["id", "name", "starting_amount", "target_amount", "start_date", "target_date", "completed_at", "kind", "target_account"]),
    # Sotto gli obiettivi, e con il loro id dentro: una tappa senza il suo
    # obiettivo non e' importabile, quindi il foglio viene dopo quello che
    # nomina.
    "Tappe": (GoalMilestone, ["id", "goal_id", "name", "target_amount", "target_date"]),
    "ProfiloPensione": (RetirementProfile, ["id", "birth_year", "country", "target_retirement_age",
        "real_return", "return_volatility", "withdrawal_rate", "withdrawal_tax_rate", "inflation", "expense_basis",
        "custom_annual_expenses", "lean_annual_expenses", "expense_rules", "notes"]),
    "FlussiPensione": (IncomeStream, ["id", "name", "kind", "amount", "start_age", "indexed",
        "country", "amount_if_stopping_now", "notes"]),
    "Proiezioni": (ProjectionScenario, ["id", "name", "position", "is_base", "data"]),
    "LedgerInvestimenti": (InvestmentTransaction, ["id", "occurred_on", "ticker", "name", "transaction_type",
                                                   "amount", "units", "price", "currency"]),
    "DettagliLedger": (InvestmentTransactionDetail, ["id", "transaction_id", "fee", "notes"]),
    "CollegamentiLedger": (TransactionLedgerLink, ["id", "transaction_id", "ledger_id"]),
    "Strumenti": (InvestmentInstrument, ["id", "name", "provider_symbol", "isin", "asset_class", "area", "sector",
                                         "currency", "target_weight"]),
    "RegoleCategoria": (CategorizationRule, ["id", "position", "pattern", "is_regex", "category_id",
                                              "transaction_type", "min_amount", "max_amount", "active"]),
    "Note": (Note, ["id", "section", "title", "body", "status"]),
    "Impostazioni": (AppSetting, ["key", "label", "value"]),
    "Opzioni": (LookupOption, ["id", "option_group", "position", "value"]),
    # L'aggancio non ha un id suo: la chiave e' il movimento, quindi il foglio
    # porta due riferimenti e nessuna riga da rimappare.
    "Eventi": (Event, ["id", "name", "notes", "start_date", "end_date", "closed"]),
    "EventiMovimenti": (TransactionEvent, ["transaction_id", "event_id"]),
    # Lo storico degli import viaggia con il backup: e' quello che dice da dove
    # vengono i movimenti che il file riporta. `imported_at` si scrive per
    # intero (vedi ``_cell``): due import dello stesso giorno si distinguono
    # dall'ora, e senza quella il foglio sarebbe una fila di date uguali.
    "StoricoImport": (ImportBatch, ["id", "kind", "source_name", "source_modified_at", "imported_at",
                                    "transaction_count", "account_count", "budget_count",
                                    "rows_accepted", "rows_rejected", "rejected_reasons"]),
}


def build_export(session: Session) -> BytesIO:
    """Scrive l'intero contenuto dell'app nel formato di scambio."""
    workbook = Workbook()
    meta = workbook.active
    meta.title = "Meta"
    meta.append(["chiave", "valore"])
    meta.append(["formato", "money-interchange"])
    meta.append(["versione", FORMAT_VERSION])
    meta.append(["esportato_il", datetime.now(timezone.utc).isoformat(timespec="seconds")])
    meta.append(["note", "Date in formato ISO (AAAA-MM-GG). Non inserire formule: il file trasporta dati."])

    for title, (model, columns) in SHEETS.items():
        sheet = workbook.create_sheet(title)
        sheet.append(columns)
        order = getattr(model, "id", None)
        query = select(model).order_by(order) if order is not None else select(model)
        for row_index, row in enumerate(session.scalars(query).all(), start=2):
            # Un appunto che inizia con '=' resta testo: una formula Excel
            # perderebbe il valore al successivo import con data_only=True.
            for column_index, column in enumerate(columns, start=1):
                cell = sheet.cell(row_index, column_index, _cell(getattr(row, column, None)))
                if isinstance(cell.value, str):
                    cell.data_type = 's'
        meta.append([f"righe:{title}", sheet.max_row - 1])

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream
