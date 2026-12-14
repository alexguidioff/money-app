"""La copia del piano dall'anno precedente: dodici mesi in un colpo, nella
valuta che si sta leggendo, e l'anno di arrivo sostituito."""
import unittest
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import main
from app.database import Base
from app.models import BudgetPlan
from tests.categorie_fixture import categoria


class CopiaAnnoBudgetTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.s = Session(self.engine)
        self.spesa = categoria(self.s, "Groceries")
        for periodo, importo, valuta in [(date(2025, 1, 1), "100", "EUR"), (date(2025, 12, 1), "120", "EUR"),
                                         (date(2026, 5, 1), "999", "EUR"), (date(2026, 5, 1), "50", "CHF")]:
            self.s.add(BudgetPlan(period=periodo, budget_type="Expenses", category_id=self.spesa,
                                  amount=Decimal(importo), currency=valuta))
        self.s.commit()

    def tearDown(self):
        self.s.close(); self.engine.dispose()

    def piani(self, anno, valuta):
        return sorted((r.period.month, float(r.amount)) for r in self.s.scalars(select(BudgetPlan).where(
            BudgetPlan.budget_type == "Expenses", BudgetPlan.currency == valuta)) if r.period.year == anno)

    def copia(self, **campi):
        return main.copy_budget_year(main.BudgetCopyYearPayload(**{"source_year": 2025, "target_year": 2026, **campi}), self.s)

    def test_copia_i_mesi_e_sostituisce_l_anno_solo_nella_valuta(self):
        self.assertEqual(2, self.copia()["copied"])
        self.assertEqual([(1, 100.0), (12, 120.0)], self.piani(2026, "EUR"))   # maggio in euro sparisce
        self.assertEqual([(5, 50.0)], self.piani(2026, "CHF"))                  # i franchi restano
        self.assertEqual([(1, 100.0), (12, 120.0)], self.piani(2025, "EUR"))   # la partenza non si tocca

    def test_il_risparmio_pianificato_si_riallinea(self):
        self.copia()
        risparmio = self.s.scalar(select(BudgetPlan).where(BudgetPlan.budget_type == "Savings",
                                                           BudgetPlan.period == date(2026, 1, 1)))
        self.assertEqual(Decimal("-100"), risparmio.amount)

    def test_risparmio_mese_per_mese_e_entrate_meno_spese(self):
        self.s.add(BudgetPlan(period=date(2025, 1, 1), budget_type="Income", category_id=categoria(self.s, "Salary"),
                              amount=Decimal("1000"), currency="EUR"))
        self.s.commit()
        from app import core_routes
        mesi = core_routes.budget_annual(2025, "Savings", self.s, "EUR")["monthlyBalance"]
        self.assertEqual(12, len(mesi))
        self.assertEqual({"month": 1, "income": 1000.0, "expenses": 100.0, "savings": 900.0}, mesi[0])
        self.assertEqual({"month": 12, "income": 0.0, "expenses": 120.0, "savings": -120.0}, mesi[11])
        self.assertEqual(0.0, mesi[5]["savings"])

    def test_categoria_del_verso_sbagliato_rifiutata(self):
        # Utilities (una spesa) nel piano delle entrate: e' l'errore del 2027.
        bollette = categoria(self.s, "Utilities")
        with self.assertRaises(HTTPException) as errore:
            main.bulk_budget(main.BudgetBulkPayload(year=2026, budget_type="Income", categoryId=bollette,
                                                    months=[1], amount=170), self.s)
        self.assertEqual("budgetCategoryWrongType", errore.exception.detail)
        self.s.rollback()

    def test_un_nome_nuovo_nasce_nel_verso_del_piano(self):
        main.bulk_budget(main.BudgetBulkPayload(year=2026, budget_type="Income", category="Affitto camera",
                                                months=[1], amount=300), self.s)
        from app.models import Category
        self.assertEqual("income", self.s.scalar(select(Category).where(Category.name == "Affitto camera")).scope)

    def test_si_toglie_una_riga_dell_anno_nella_sua_valuta(self):
        self.assertEqual(1, main.delete_budget_year_row(2026, self.spesa, "Expenses", "EUR", self.s)["deleted"])
        self.assertEqual([], self.piani(2026, "EUR"))
        self.assertEqual([(5, 50.0)], self.piani(2026, "CHF"))
        with self.assertRaises(HTTPException):
            main.delete_budget_year_row(2026, self.spesa, "Expenses", "EUR", self.s)

    def test_anno_vuoto_o_uguale_rifiutati(self):
        for campi, codice in [({"source_year": 2024}, "budgetNothingToCopy"), ({"target_year": 2025}, "budgetPeriodsEqual")]:
            with self.assertRaises(HTTPException) as errore:
                self.copia(**campi)
            self.assertEqual(codice, errore.exception.detail)
            self.s.rollback()


if __name__ == "__main__":
    unittest.main()
