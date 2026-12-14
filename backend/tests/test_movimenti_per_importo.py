"""I movimenti piu' grossi di una categoria in un periodo: il dettaglio della
Panoramica li chiede per id (con le sottocategorie) e ordinati per importo."""
import unittest
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import core_routes
from app.database import Base
from app.models import Account, Category, Transaction


class MovimentiPerImportoTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.s = Session(self.engine)
        self.s.add(Account(name="Bank", source_group="bank", starting_balance=0))
        padre = Category(user_id=1, name="Casa", position=1, scope="expense")
        self.s.add(padre); self.s.flush()
        figlio = Category(user_id=1, name="Bollette", position=1, scope="expense", parent_id=padre.id)
        altra = Category(user_id=1, name="Svago", position=2, scope="expense")
        self.s.add_all([figlio, altra]); self.s.flush()
        self.padre, self.figlio, self.altra = padre.id, figlio.id, altra.id
        for giorno, importo, cat, budget in [(3, "10", padre.id, True), (4, "300", figlio.id, True),
                                             (5, "50", padre.id, True), (6, "999", altra.id, True),
                                             (7, "500", padre.id, False)]:
            self.s.add(Transaction(occurred_on=date(2026, 9, giorno), effective_on=date(2026, 9, giorno),
                                   transaction_type="Expenses", category_id=cat, amount=Decimal(importo),
                                   account_name="Bank", details=f"spesa {importo}", is_recurring_template=False,
                                   counts_in_budget=budget))
        self.s.commit()

    def tearDown(self):
        self.s.close(); self.engine.dispose()

    def importi(self, **filtri):
        return [abs(riga["amount"]) for riga in core_routes.transactions(5, self.s, **filtri)["items"]]

    def test_il_padre_comprende_i_figli_e_l_ordine_e_per_importo(self):
        self.assertEqual([300, 50, 10], self.importi(category_id=self.padre, budget_only=True,
                                                     year=2026, month=9, order="amount"))

    def test_il_figlio_solo_se_stesso(self):
        self.assertEqual([300], self.importi(category_id=self.figlio, year=2026, month=9, order="amount"))

    def test_senza_ordine_resta_per_data(self):
        self.assertEqual([500, 50, 300, 10], self.importi(category_id=self.padre))

    def test_filtro_budget_conta_e_non_conta(self):
        # Il movimento da 500 e' fuori budget: "in" lo esclude, "out" prende solo lui.
        self.assertEqual([300, 50, 10], self.importi(category_id=self.padre, budget="in", order="amount"))
        self.assertEqual([500], self.importi(category_id=self.padre, budget="out", order="amount"))

    def test_filtro_budget_sconosciuto_rifiutato(self):
        with self.assertRaises(HTTPException):
            core_routes.transactions(5, self.s, budget="forse")

    def test_ordine_sconosciuto_rifiutato(self):
        with self.assertRaises(HTTPException):
            core_routes.transactions(5, self.s, order="nome")


if __name__ == "__main__":
    unittest.main()
