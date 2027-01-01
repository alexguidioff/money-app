"""I contratti fra frontend e backend, nelle due direzioni.

Gli errori piu' frequenti di questa app non stavano ne' nel backend ne' nel
frontend, ma fra i due: il profilo che mandava `birthYear` a un'API che voleva
`birth_year`, la lista dei flussi che arrivava come `items` a una pagina che
leggeva `streams`, la stringa "null" al posto di un valore. Ognuno dei due lati,
testato da solo, era corretto.

    python -m tests.contratti risposte  > risposte.json
        Le risposte vere degli endpoint, su un database sqlite con dati che
        coprono i casi facoltativi. Il frontend le verifica contro i suoi tipi.

    python -m tests.contratti richieste < richieste.json
        I corpi costruiti dalle funzioni del frontend, passati ai gestori veri.
        Esce con codice 1 se un gestore li rifiuta o se contengono campi che il
        modello non conosce e quindi scarterebbe in silenzio.

Mai sul database dell'app: tutto gira su sqlite in memoria.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import typing
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from decimal import Decimal
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import backup
from app.proiezioni_routes import proiezioni
from app.auth import OPZIONI_INIZIALI
from app.categorie import elenco_categorie
from app.categorization import suggest
from app.core_routes import (EventPayload, GoalMilestonePayload, RuleBulkPayload, RulePayload, TransactionEventPayload,
                             accounts, analysis,
                             balance_sheet_series, budget_annual, budget_dashboard,
                             budget_suggestions, budget_trends, budgets, calculations, categorization_rules,
                             create_categorization_rule, create_categorization_rules, create_event,
                             create_goal_milestone, event_detail, events,
                             goals, instrument_history,
                             investments_allocation, investments_dashboard, investments_ledger, net_worth, notes,
                             set_transaction_event, settings, summary, summary_breakdown, transactions)
from app.database import Base
from app.fire_routes import (FlussoPayload, ProfiloPayload, RegolePayload, crea_flusso, elenco_flussi, fire,
                             leggi_profilo, leggi_regole, salva_profilo, salva_regole, spostamento_pensioni)
from app.main import (AccountPayload, BudgetCreatePayload, BudgetUpdatePayload, GoalPayload, ImportTemplatePayload,
                      InvestmentTxPayload,
                      LiabilityPayload, NotePayload, RecurringTransactionCreate, ScalableImportPayload,
                      ScalablePreviewPayload, SettingValueUpdate, SplitPayload, TransactionPayload,
                      create_account, create_budget, create_goal, create_import_template, create_investment_tx, create_note,
                      create_recurring_transaction, create_transaction, import_batches, import_csv_columns,
                      import_scalable, liabilities, list_backups_endpoint, list_import_templates,
                      list_recurring_transactions, save_liability, scalable_preview, split_transaction,
                      update_budget, update_setting)
from app.market_data import MarketDataError
from app.models import (Account, AccountValuation, AppSetting, BudgetPlan, CategorizationRule, Category, Event, Goal,
                        GoalMilestone, ImportBatch, IncomeStream, InvestmentInstrument,
                        LiabilityProfile, LookupOption, MarketPrice, Note, ProjectionScenario, RetirementProfile, Transaction, TransactionLedgerLink)
from app.notifications import elenco as notifiche
from tests.categorie_fixture import categoria

# Un simbolo inventato per l'indice di riferimento: i contratti non devono
# somigliare a un portafoglio vero, devono solo avere i campi pieni.
INDICE_PROVA = "IDX.TEST"


def _sessione() -> Session:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def _semina(session: Session) -> None:
    """Dati che rendono non vuoti gli elenchi e presenti i campi facoltativi.

    Un elenco vuoto nel file delle risposte e' compatibile con qualunque tipo:
    il controllo non vedrebbe niente. Per questo ogni elenco ha almeno una riga.
    """
    oggi = date.today()
    anno_scorso = oggi.year - 1
    session.add_all([
        Account(source_group="bank", name="Banca", starting_balance=Decimal("20000"), current_balance=Decimal("20000")),
        Account(source_group="asset", name="Broker", starting_balance=Decimal("0"), current_balance=Decimal("0"),
                is_broker=True, is_liquid=False),
        Account(source_group="asset", name="Casa", starting_balance=Decimal("0"), current_balance=Decimal("0"),
                needs_manual_valuation=True, is_liquid=False),
        Account(source_group="liability", name="Fido", starting_balance=Decimal("0"), current_balance=Decimal("0")),
        Account(source_group="liability", name="Prestito", starting_balance=Decimal("0"), current_balance=Decimal("0")),
    ])
    for chiave, valore in {"header_color": "Blue", "late_income_shift": "Inactive", "late_income_day": "20",
                           "savings_default_category": "Savings", "net_worth_currencies": "CHF",
                           # Un indice configurato: senza, la seconda curva del
                           # confronto non comparirebbe nel file delle risposte
                           # e il contratto non controllerebbe niente.
                           "benchmark_symbol": INDICE_PROVA}.items():
        session.add(AppSetting(key=chiave, label=chiave, value=valore))
    # Il vocabolario di partenza e' quello di un account vero (`OPZIONI_INIZIALI`):
    # senza, il database dei contratti non conosce le categorie che l'app offre a
    # chiunque, e un contratto che ne usa una verrebbe rifiutato da un controllo
    # che in produzione non rifiuterebbe niente. Colori e anni restano invece
    # quelli brevi di qui: servono ai contratti, non a somigliare all'app.
    for gruppo, valori in {**OPZIONI_INIZIALI, "colors": ["Blue", "Yellow"],
                           "years": [str(anno_scorso), str(oggi.year)]}.items():
        session.add_all(LookupOption(option_group=gruppo, position=i, value=v) for i, v in enumerate(valori))
    session.commit()
    # Una categoria con un padre e una classificazione: le due colonne nuove -
    # il verso e il bisogno/piacere - hanno un valore vero nel file delle
    # risposte, invece di un vuoto che sarebbe compatibile con qualunque tipo e
    # non controllerebbe niente.
    casa = session.get(Category, categoria(session, "Housing"))
    casa.essenziale = "needs"
    session.add_all([Category(name="Rent/Mortgage", parent_id=casa.id, scope="expense"),
                     Category(name="Salary", parent_id=None, scope="income")])
    session.commit()
    conto = {a.name: a.id for a in session.scalars(select(Account))}
    session.add(AccountValuation(account_id=conto["Casa"], observed_on=date(anno_scorso, 6, 1),
                                 value=Decimal("300000"), notes="perizia"))
    session.add(LiabilityProfile(account_id=conto["Fido"], kind="credit_line", credit_limit=Decimal("40000"),
                                 original_principal=Decimal("1"), annual_rate=Decimal("1.5"),
                                 start_date=date(anno_scorso, 1, 1), end_date=date(oggi.year + 5, 1, 1)))
    session.commit()
    save_liability(conto["Prestito"], LiabilityPayload(
        kind="term_loan", debt_type="personal", original_principal=10000, annual_rate=2, rate_type="fixed",
        start_date=f"{anno_scorso}-01-15", end_date=f"{oggi.year + 4}-01-15",
        planned_drawdowns=[{"occurred_on": f"{anno_scorso}-01-15", "amount": 10000}]), session)

    def movimento(**campi: Any) -> None:
        create_transaction(TransactionPayload(**campi), session)

    # Novembre compreso: e' l'unico di questi mesi dentro gli ultimi dodici mesi
    # di chi guarda l'analisi a settembre (che partono da ottobre dell'anno
    # scorso), e senza almeno un movimento li' dentro le categorie e le
    # transazioni dell'analisi tornerebbero vuote nel file delle risposte.
    for mese in (2, 5, 9, 11):
        movimento(occurred_on=f"{anno_scorso}-{mese:02d}-10", transaction_type="Income", category="Salary",
                  amount=3000, account_name="Banca")
        movimento(occurred_on=f"{anno_scorso}-{mese:02d}-12", transaction_type="Expenses", category="Housing",
                  amount=900, account_name="Banca", details="Affitto")
        movimento(occurred_on=f"{anno_scorso}-{mese:02d}-14", transaction_type="Expenses", category="Groceries",
                  amount=300, account_name="Banca")
    movimento(occurred_on=f"{anno_scorso}-01-15", transaction_type="Debt", amount=10000, account_name="Prestito",
              destination_name="Banca", debt_principal=10000, debt_interest=0)
    movimento(occurred_on=f"{anno_scorso}-03-15", transaction_type="Debt", amount=450, account_name="Banca",
              destination_name="Prestito", debt_principal=420, debt_interest=30)
    movimento(occurred_on=f"{anno_scorso}-04-01", transaction_type="Expenses", category="Commissions", amount=25,
              account_name="Fido", debt_interest=25)
    movimento(occurred_on=f"{anno_scorso}-06-01", transaction_type="Investment", amount=2000, account_name="Banca",
              destination_name="Broker")
    # Tre gruppi per l'apprendimento: uno deciso, uno con una minoranza e uno
    # diviso a meta'. "Affitto" c'e' gia' sopra, quindi qui bastano gli altri
    # due: con gli elenchi vuoti il contratto non verificherebbe niente.
    for indice, (nome, quante) in enumerate((("Groceries", 4), ("Other", 1))):
        for mese in range(1, quante + 1):
            movimento(occurred_on=f"{anno_scorso}-{mese:02d}-20", transaction_type="Expenses", category=nome,
                      amount=15 + indice, account_name="Banca", details="Bar")
    for nome in ("Car", "Leisure"):
        for mese in range(1, 6):
            movimento(occurred_on=f"{anno_scorso}-{mese:02d}-25", transaction_type="Expenses", category=nome,
                      amount=8, account_name="Banca", details="Parcheggio")

    salva_profilo(ProfiloPayload(birth_year=oggi.year - 30, country="CH", target_retirement_age=60, real_return=4,
                                 withdrawal_rate=4, withdrawal_tax_rate=10, expense_basis="average",
                                 lean_annual_expenses=5000, inflation=2), session)
    session.add_all([
        ProjectionScenario(name="", is_base=True, data=json.dumps({
            "settings": {"months": 24, "inflation": "2", "liquidReturn": "0", "investedReturn": "4", "investedCost": "0", "liquidityThreshold": "1000000"},
            "flows": [{"id": "vita", "name": "Vita", "kind": "expense", "amount": "500"}]})),
        ProjectionScenario(name="Casa", position=1, data=json.dumps({"properties": [{
            "id": "casa", "name": "Casa", "price": "1000", "purchaseDate": "2099-01-01", "purchaseAgency": "0", "verified": False,
            "purchaseAgencyVat": "22", "otherPurchaseCosts": "0", "yearlyCosts": "0", "appreciation": "0", "works": "10"}]})),
        # Un campo vuoto: la pagina deve saper leggere anche quello che manca.
        ProjectionScenario(name="Incompleto", position=2, data=json.dumps({"flows": [{"id": "vita", "amount": None}]})),
        IncomeStream(name="AVS", kind="annuity", amount=Decimal("20000"), start_age=65, indexed=True, country="CH"),
        IncomeStream(name="LPP", kind="annuity", amount=Decimal("12000"), start_age=65, indexed=False, country="CH",
                     amount_if_stopping_now=Decimal("6000")),
        IncomeStream(name="3a", kind="capital", amount=Decimal("80000"), start_age=64, indexed=True, country="CH"),
    ])
    session.commit()
    salva_regole(RegolePayload(rules=[{"category": "Housing", "mode": "change", "amount": 6000}]), session)
    # Una regola con tutti i campi facoltativi valorizzati: un elenco vuoto
    # sarebbe compatibile con qualunque tipo e non controllerebbe niente.
    session.add_all([
        CategorizationRule(position=0, pattern="spesa coop", category_id=categoria(session, "Groceries")),
        CategorizationRule(position=1, pattern=r"^pos \d+", is_regex=True,
                           category_id=categoria(session, "Commissions"),
                           transaction_type="Expenses", min_amount=Decimal("10"), max_amount=Decimal("500"),
                           active=False),
    ])
    session.commit()

    # Budget, obiettivi, investimenti, appunti e ricorrenze: quanto basta perche'
    # ogni elenco delle risposte abbia almeno una riga.
    for anno in (anno_scorso, oggi.year):
        for mese in range(1, 13):
            session.add_all([
                BudgetPlan(period=date(anno, mese, 1), budget_type="Expenses",
                           category_id=categoria(session, "Housing"), amount=Decimal("900")),
                BudgetPlan(period=date(anno, mese, 1), budget_type="Expenses",
                           category_id=categoria(session, "Groceries"), amount=Decimal("250")),
                BudgetPlan(period=date(anno, mese, 1), budget_type="Income",
                           category_id=categoria(session, "Salary"), amount=Decimal("3000")),
                BudgetPlan(period=date(anno, mese, 1), budget_type="Savings",
                           category_id=categoria(session, "Savings"), amount=Decimal("1000")),
            ])
    session.add_all([
        Goal(name="Fondo emergenza", starting_amount=Decimal("1000"), target_amount=Decimal("10000"),
             start_date=date(anno_scorso, 1, 1), target_date=date(oggi.year + 2, 1, 1), kind="contributions", target_account="Banca"),
        Goal(name="Portafoglio", starting_amount=Decimal("0"), target_amount=Decimal("50000"),
             start_date=date(anno_scorso, 1, 1), target_date=date(oggi.year + 5, 1, 1), kind="portfolio"),
        Goal(name="Vecchio", starting_amount=Decimal("500"), target_amount=Decimal("500"),
             start_date=date(anno_scorso - 1, 1, 1), target_date=date(anno_scorso, 1, 1),
             completed_at=date(anno_scorso, 2, 1), kind="contributions"),
        InvestmentInstrument(name="ETF Mondo", provider_symbol="SWDA.MI", asset_class="Equity", area="World",
                             sector="Diversified", currency="EUR", target_weight=Decimal("0.8")),
        Note(section="Appunti", title="Perche' un ETF", body="Costi bassi", status="Fatto"),
    ])
    for mese in range(1, 13):
        session.add(MarketPrice(symbol="SWDA.MI", provider="yahoo", observed_on=date(anno_scorso, mese, 28),
                                fetched_at=datetime(anno_scorso, 12, 31), price=Decimal(str(90 + mese)), currency="EUR"))
        # L'indice di prova ha la sua serie, con mesi in comune e mesi no: e' da
        # li' che si vede se il confronto si accorcia dove serve.
        session.add(MarketPrice(symbol=INDICE_PROVA, provider="yahoo", observed_on=date(anno_scorso, mese, 28),
                                fetched_at=datetime(anno_scorso, 12, 31), price=Decimal(str(100 + mese * 2)), currency="EUR"))
    session.commit()
    movimento(occurred_on=f"{anno_scorso}-07-01", transaction_type="Transfers", amount=100, account_name="Banca",
              destination_name="Casa", goal="Fondo emergenza", details="Accantonamento")
    # Una tappa con la data: senza, `targetDate` resterebbe vuoto nel file delle
    # risposte e lo stato non ci sarebbe - un tipo compatibile con qualunque
    # cosa non controlla niente.
    session.add(GoalMilestone(goal_id=session.scalar(select(Goal.id).where(Goal.name == "Fondo emergenza")),
                              name="Prima meta'", target_amount=Decimal("3000"),
                              target_date=date(oggi.year + 1, 1, 1)))
    session.commit()
    acquisto = create_investment_tx(InvestmentTxPayload(name="ETF Mondo", transaction_type="Buy", amount=1900,
                                                        occurred_on=f"{anno_scorso}-06-01", units=20, price=95, fee=2),
                                    False, session)
    vendita = create_investment_tx(InvestmentTxPayload(name="ETF Mondo", transaction_type="Sell", amount=500,
                                                       occurred_on=f"{anno_scorso}-11-01", units=5, price=100), False, session)
    versamento = next(t for t in transactions(100, session, offset=0)["items"] if t["transactionType"] == "Investment")
    session.add(TransactionLedgerLink(transaction_id=int(versamento["id"]), ledger_id=int(acquisto["id"])))
    session.commit()
    asyncio.run(create_recurring_transaction(RecurringTransactionCreate(
        description="Affitto", category="Housing", amount=900, accountName="Banca",
        recurrence_rule="FREQ=MONTHLY;BYMONTHDAY=1", start_date=f"{oggi.year}-01-01"), session))
    # Un evento con un movimento agganciato: senza, la card e il dettaglio
    # sarebbero elenchi vuoti, compatibili con qualunque tipo.
    evento = create_event(EventPayload(name="Trasloco", notes="Casa nuova",
                                       start_date=f"{anno_scorso}-09-01", end_date=f"{anno_scorso}-09-30"), session)
    affitto = session.scalars(select(Transaction).where(Transaction.transaction_type == "Expenses",
                                                       Transaction.amount == Decimal("900")).order_by(Transaction.id)).first()
    set_transaction_event(affitto.id, TransactionEventPayload(event_id=evento["id"]), session)
    # Un import di estratto conto con uno scarto: senza la riga l'elenco dello
    # storico sarebbe vuoto, e un elenco vuoto e' compatibile con qualunque
    # tipo - cioe' non controlla niente. I motivi ci sono perche' e' la parte
    # che il frontend riapre e legge per esteso.
    session.add(ImportBatch(kind="statement", source_name="estratto-di-prova.csv",
                            imported_at=datetime(oggi.year, 1, 2, 9, 30),
                            rows_accepted=12, rows_rejected=2,
                            rejected_reasons='{"statementAccountRequired": 2}'))
    session.commit()
    assert vendita


# L'elenco di Scalable scritto qui: nomi di strumenti inventati, cifre tonde e
# date vecchie, che non possono incontrare una riga di banca del seme. Fra le
# colonne c'e' il separatore vero dell'interfaccia (U+2028): un testo separato da
# spazi non proverebbe quella lettura.
ELENCO_SCALABLE = "\n".join([
    "luned\u00ec, 3 febbraio 2020", "Piano di accumulo\u2028Fondo Alfa UCITS ETF 1C\u202810,00 az.\u2028\u20ac-200,00",
    "marted\u00ec, 4 febbraio 2020", "Piano di accumulo\u2028Fondo Alfa UCITS ETF Acc\u20285,00 az.\u2028\u20ac-120,00",
    "mercoled\u00ec, 5 febbraio 2020", "Deposito\u2028\u20ac300,00",
    "gioved\u00ec, 6 febbraio 2020", "Interesse\u2028\u20ac12,34",
    # Un tipo che non si riconosce: senza, l'elenco dei rifiuti sarebbe vuoto e
    # il contratto non direbbe come si legge un motivo.
    "venerd\u00ec, 7 febbraio 2020", "Commissione\u2028\u20ac1,00",
])


UTENTE_DI_PROVA = 1


def _anteprima_scalable(payload: ScalablePreviewPayload, session: Session) -> dict[str, Any]:
    """L'anteprima dell'elenco di prova, senza uscire in rete.

    La ricerca dei ticker chiama una fonte esterna e il contratto non prova la
    rete: si finge che non risponda, che e' anche il caso che il frontend deve
    saper leggere (una scelta senza candidati).

    L'utente si fissa a un numero inventato. Senza sessione l'utente e' il primo
    del database - e qui il database puo' rispondere o no a seconda di come gira
    il container: l'id vero finirebbe dentro la risposta di prova, e l'import si
    rifiuterebbe perche' il corpo ne manda un altro. Il contratto prova la forma
    del corpo, non chi c'e' scritto dentro.
    """
    with patch("app.main.search_yahoo_symbols", side_effect=MarketDataError("offline")), \
         patch("app.main.current_user_id", return_value=UTENTE_DI_PROVA):
        return scalable_preview(payload, session)


def _import_scalable(payload: ScalableImportPayload, session: Session) -> dict[str, Any]:
    """L'import dell'elenco di prova, con lo stesso utente dell'anteprima."""
    with patch("app.main.current_user_id", return_value=UTENTE_DI_PROVA):
        return import_scalable(payload, session)


def _colonne_di_prova() -> dict[str, Any]:
    """Le colonne lette da un CSV scritto qui: numeri tondi e inventati.

    E' la risposta che la pagina dell'import legge per riempire i selettori,
    quindi passa dal contratto come le altre: un campo rinominato qui vorrebbe
    dire selettori vuoti, e nessun test del backend se ne accorgerebbe.
    """
    contenuto = ("Data;Descrizione;Importo\n"
                 "01/02/2026;Stipendio;1.000,00\n"
                 "02/02/2026;Spesa;-25,00\n").encode()
    return asyncio.run(import_csv_columns(UploadFile(filename="estratto.csv", file=BytesIO(contenuto))))


def _modelli_di_prova(session: Session) -> dict[str, Any]:
    """Un modello di mappatura salvato e riletto: numeri tondi e inventati.

    Passa dal contratto come le colonne: un campo rinominato qui vorrebbe dire
    modelli che arrivano vuoti alla pagina, e nessun test del backend se ne
    accorgerebbe.
    """
    create_import_template(ImportTemplatePayload(name="Estratto di prova",
                                                 mapping='{"date_cols": 0, "amount_cols": 2}',
                                                 delimiter=";"), session)
    return list_import_templates(session)


def risposte() -> dict[str, Any]:
    session = _sessione()
    _semina(session)
    oggi = date.today()
    uscita = {
        "fire": fire(session),
        "projections": proiezioni(session),
        "fireProfile": leggi_profilo(session),
        "fireStreams": elenco_flussi(session),
        "fireExpenseRules": leggi_regole(session),
        "firePensionShift": spostamento_pensioni(session),
        "liabilities": liabilities(session),
        "settings": settings(session),
        "categories": elenco_categorie(session),
        "netWorth": net_worth(oggi.year, oggi.month, 12, session),
        "accounts": accounts(None, session),
        "transactions": transactions(100, session, offset=0),
        "summary": summary(anno_scorso := oggi.year - 1, 9, "prior_year", session),
        "summaryBreakdownMonth": summary_breakdown(anno_scorso, 9, session),
        "summaryBreakdownYear": summary_breakdown(anno_scorso, None, session),
        "analysis": analysis(anno_scorso, "last12", "Expenses", "Housing", session),
        "budgets": budgets(anno_scorso, 9, "Expenses", session),
        "calculations": calculations(anno_scorso, 9, session),
        "budgetAnnual": budget_annual(anno_scorso, "Expenses", session),
        "budgetDashboardMonth": budget_dashboard(anno_scorso, 9, "Expenses", session),
        "budgetDashboardYear": budget_dashboard(anno_scorso, None, "Expenses", session),
        "budgetTrends": budget_trends(f"{anno_scorso},{oggi.year}", 2024, 2027, "Expenses", session),
        "budgetSuggestions": budget_suggestions(oggi.year, oggi.month, "Expenses", 6, session),
        "goals": goals(session),
        "investmentsDashboard": investments_dashboard(session),
        "investmentsLedger": investments_ledger(session),
        "investmentsAllocation": investments_allocation(session),
        "instrumentHistory": instrument_history("ETF Mondo", session),
        "balanceSheetSeries": balance_sheet_series(f"{anno_scorso}-01", f"{oggi.year}-{oggi.month:02d}", "month",
                                                   "networth", None, None, session),
        "notes": notes(session),
        "categorizationRules": categorization_rules(session),
        "categorizationSuggestions": suggest(session),
        "events": events(session),
        "eventDetail": event_detail(session.scalar(select(Event.id).order_by(Event.id)), session),
        "recurring": asyncio.run(list_recurring_transactions(session)),
        "importBatches": import_batches(20, session),
        "statementColumns": _colonne_di_prova(),
        "scalablePreview": _anteprima_scalable(ScalablePreviewPayload(testo=ELENCO_SCALABLE), session),
        "importTemplates": _modelli_di_prova(session),
        "notifications": notifiche(session),
        "backups": _backup_di_prova(),
    }
    return jsonable_encoder(uscita)


def _backup_di_prova() -> dict[str, Any]:
    # L'elenco vero legge la cartella dei backup del container: qui una
    # cartella temporanea con un dump finto, per non leggere quelli veri.
    originale = backup.BACKUPS_DIR
    with tempfile.TemporaryDirectory() as cartella:
        backup.BACKUPS_DIR = Path(cartella)
        (backup.BACKUPS_DIR / "auto-20260101T000000Z.dump").write_bytes(b"x")
        try:
            return list_backups_endpoint()
        finally:
            backup.BACKUPS_DIR = originale


# ---------------------------------------------------------------------------
# Richieste

def _chiavi_sconosciute(modello: type[BaseModel], corpo: Any, percorso: str = "") -> list[str]:
    """I campi che Pydantic scarterebbe senza dirlo.

    Il modello ignora le chiavi che non conosce: un `refundOfId` scritto al
    posto di `refund_of_id` non da' errore, il valore sparisce e basta.
    """
    if not isinstance(corpo, dict):
        return []
    noti: dict[str, Any] = {}
    for nome, campo in modello.model_fields.items():
        noti[nome] = campo.annotation
        if campo.alias:
            noti[campo.alias] = campo.annotation
    problemi = [f"{percorso}{chiave}" for chiave in corpo if chiave not in noti]
    for chiave, valore in corpo.items():
        interni = [a for a in typing.get_args(noti.get(chiave)) if isinstance(a, type) and issubclass(a, BaseModel)]
        if interni and isinstance(valore, list):
            for i, elemento in enumerate(valore):
                problemi += _chiavi_sconosciute(interni[0], elemento, f"{percorso}{chiave}[{i}].")
    return problemi


def _gestori(session: Session) -> dict[str, tuple[type[BaseModel], Any]]:
    conto = {a.name: a.id for a in session.scalars(select(Account))}
    return {
        "profile": (ProfiloPayload, lambda p: salva_profilo(p, session)),
        "stream": (FlussoPayload, lambda p: crea_flusso(p, session)),
        "expenseRules": (RegolePayload, lambda p: salva_regole(p, session)),
        "transaction": (TransactionPayload, lambda p: create_transaction(p, session)),
        "creditLineTerms": (LiabilityPayload, lambda p: save_liability(conto["Fido"], p, session)),
        "termLoanTerms": (LiabilityPayload, lambda p: save_liability(conto["Prestito"], p, session)),
        "setting": (SettingValueUpdate, lambda p: update_setting("header_color", p, session)),
        "account": (AccountPayload, lambda p: create_account(p, session)),
        "goal": (GoalPayload, lambda p: create_goal(p, session)),
        # Il nome e' diverso da quello della tappa del seme: lo stesso nome lo
        # rifiuterebbe, ed e' giusto cosi' - il caso "nome gia' usato" sta nei
        # test del backend.
        "milestone": (GoalMilestonePayload, lambda p: create_goal_milestone(
            session.scalar(select(Goal.id).where(Goal.name == "Fondo emergenza")), p, session)),
        "ledgerOperation": (InvestmentTxPayload, lambda p: create_investment_tx(p, True, session)),
        "note": (NotePayload, lambda p: create_note(p, session)),
        "budgetCreate": (BudgetCreatePayload, lambda p: create_budget(p, session)),
        "budgetUpdate": (BudgetUpdatePayload, lambda p: update_budget(
            session.scalars(select(BudgetPlan.id).where(
                BudgetPlan.category_id == categoria(session, "Groceries"))).first(), p, session)),
        "recurring": (RecurringTransactionCreate, lambda p: asyncio.run(create_recurring_transaction(p, session))),
        "categorizationRule": (RulePayload, lambda p: create_categorization_rule(p, session)),
        "categorizationBulk": (RuleBulkPayload, lambda p: create_categorization_rules(p, session)),
        "event": (EventPayload, lambda p: create_event(p, session)),
        # L'id del corpo dice solo se agganciare o sganciare: il numero non
        # conta, perche' l'evento del seme ha un id che dipende da quante righe
        # sono state scritte prima. Al contratto interessa la forma del corpo.
        "eventAttach": (TransactionEventPayload, lambda p: set_transaction_event(
            session.scalars(select(Transaction.id).where(Transaction.transaction_type == "Expenses")
                            .order_by(Transaction.id)).first(),
            TransactionEventPayload(event_id=session.scalar(select(Event.id).where(Event.name == "Trasloco")))
            if p.event_id is not None else TransactionEventPayload(), session)),
        "split": (SplitPayload, lambda p: split_transaction(session.scalars(select(Transaction.id).where(
            Transaction.transaction_type == "Expenses",
            Transaction.category_id == categoria(session, "Housing"))).first(), p, session)),
        "scalablePreview": (ScalablePreviewPayload, lambda p: _anteprima_scalable(p, session)),
        # Il corpo dell'import dice su quale utente si sta scrivendo: la rotta
        # rifiuta chi non e' l'utente della sessione, ed e' il controllo che
        # questo contratto deve attraversare, non aggirare.
        "scalableImport": (ScalableImportPayload, lambda p: _import_scalable(p, session)),
    }


def richieste(elenco: list[dict[str, Any]]) -> list[str]:
    errori: list[str] = []
    for voce in elenco:
        # Un database per richiesta: una scrittura non deve preparare la strada
        # alla successiva, ne' uno stream duplicato farla fallire.
        session = _sessione()
        _semina(session)
        nome, corpo = voce["endpoint"], voce["body"]
        etichetta = f"{nome} ({voce.get('case', '')})"
        gestori = _gestori(session)
        if nome not in gestori:
            errori.append(f"{etichetta}: endpoint sconosciuto al test")
            continue
        modello, gestore = gestori[nome]
        errori += [f"{etichetta}: campo sconosciuto al backend '{c}'" for c in _chiavi_sconosciute(modello, corpo)]
        try:
            gestore(modello.model_validate(corpo))
        except HTTPException as errore:
            errori.append(f"{etichetta}: rifiutata {errore.status_code} {errore.detail}")
        except Exception as errore:  # noqa: BLE001 - qualunque rifiuto va riportato
            errori.append(f"{etichetta}: {type(errore).__name__}: {errore}")
        finally:
            session.close()
    return errori


if __name__ == "__main__":
    comando = sys.argv[1] if len(sys.argv) > 1 else ""
    if comando == "risposte":
        json.dump(risposte(), sys.stdout, ensure_ascii=False, indent=1, sort_keys=True)
    elif comando == "richieste":
        elenco = json.load(sys.stdin)
        errori = richieste(elenco)
        for riga in errori:
            print(riga)
        print(f"{len(elenco)} richieste controllate, {len(errori)} problemi")
        sys.exit(1 if errori or not elenco else 0)
    else:
        sys.exit("uso: python -m tests.contratti risposte|richieste")
