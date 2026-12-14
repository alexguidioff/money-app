"""Il piano del budget si legge come l'albero delle categorie: i figli sotto
il loro padre, non mescolati per nome con i figli degli altri padri."""
import unittest
from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import core_routes
from app.database import Base
from app.models import BudgetPlan, Category


class OrdineAdAlberoTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.s = Session(self.engine)
        svago = Category(user_id=1, name="Svago", position=1, scope="expense")
        auto = Category(user_id=1, name="Auto", position=2, scope="expense")
        self.s.add_all([svago, auto]); self.s.flush()
        # Per nome verrebbe: Benzina, Cinema, Giochi, Spesa. Per albero: i figli di
        # Svago, poi quello di Auto, poi la radice Spesa.
        figli = [Category(user_id=1, name="Giochi", position=2, scope="expense", parent_id=svago.id),
                 Category(user_id=1, name="Cinema", position=1, scope="expense", parent_id=svago.id),
                 Category(user_id=1, name="Benzina", position=1, scope="expense", parent_id=auto.id),
                 Category(user_id=1, name="Spesa", position=3, scope="expense")]
        self.s.add_all(figli); self.s.flush()
        for categoria in figli:
            for mese in (1, 2):
                self.s.add(BudgetPlan(period=date(2026, mese, 1), budget_type="Expenses", category_id=categoria.id,
                                      amount=Decimal("10"), currency="EUR"))
        self.s.commit()

    def tearDown(self):
        self.s.close(); self.engine.dispose()

    def test_annuale_in_ordine_ad_albero(self):
        voci = core_routes.budget_annual(2026, "Expenses", self.s, "EUR")["items"]
        self.assertEqual(["Cinema", "Giochi", "Benzina", "Spesa"], [voce["category"] for voce in voci])

    def test_mensile_in_ordine_ad_albero(self):
        voci = core_routes.budgets(2026, 1, "Expenses", self.s, "EUR")["items"]
        self.assertEqual(["Cinema", "Giochi", "Benzina", "Spesa"], [voce["category"] for voce in voci])


if __name__ == "__main__":
    unittest.main()
