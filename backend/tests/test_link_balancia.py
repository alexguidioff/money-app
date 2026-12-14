"""Il collegamento di un movimento alla stessa spesa su Balancia.

Cio' che questi test proteggono: il link diventa un `href` nell'interfaccia,
quindi passa solo un indirizzo web; e chi aggiorna un movimento senza sapere
di Balancia non lo cancella.
"""
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import core_routes, main
from app.database import Base
from app.interchange import build_export
from app.interchange_import import import_data
from app.models import Account, Transaction

LINK = "https://balancia.example/groups/g/expenses/e"


class LinkBalanciaTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.s = Session(self.engine)
        self.s.add_all([Account(name="Bank", source_group="bank", starting_balance=100),
                        Account(name="Splitwise", source_group="bank", starting_balance=0)])
        self.s.commit()

    def tearDown(self):
        self.s.close()
        self.engine.dispose()

    def giroconto(self, **campi):
        return main.TransactionPayload(occurred_on="2026-12-14", transaction_type="Transfers", amount=26.99,
                                       account_name="Bank", destination_name="Splitwise", **campi)

    def test_si_salva_e_si_legge_anche_nell_elenco(self):
        creato = main.create_transaction(self.giroconto(balancia_url=f"  {LINK} "), self.s)
        self.assertEqual(LINK, creato["balanciaUrl"])
        self.assertEqual(LINK, core_routes.transactions(10, self.s)["items"][0]["balanciaUrl"])

    def test_solo_indirizzi_web(self):
        for cattivo in ["javascript:alert(1)", "balancia.example/x", "https://a b"]:
            with self.assertRaises(HTTPException) as errore:
                main.create_transaction(self.giroconto(balancia_url=cattivo), self.s)
            self.assertEqual("balanciaUrlInvalid", errore.exception.detail)
            self.s.rollback()

    def test_chi_non_lo_manda_non_lo_cancella_chi_lo_manda_vuoto_si(self):
        tx_id = main.create_transaction(self.giroconto(balancia_url=LINK), self.s)["id"]
        main.update_transaction(tx_id, self.giroconto(details="lamette"), self.s)
        self.assertEqual(LINK, self.s.get(Transaction, tx_id).balancia_url)
        main.update_transaction(tx_id, self.giroconto(balancia_url=""), self.s)
        self.assertIsNone(self.s.get(Transaction, tx_id).balancia_url)

    def test_il_backup_lo_porta_con_se(self):
        tx_id = main.create_transaction(self.giroconto(balancia_url=LINK), self.s)["id"]
        altro = create_engine("sqlite://")
        Base.metadata.create_all(altro)
        with Session(altro) as s2:
            import_data(s2, build_export(self.s), source_name="roundtrip.xlsx")
            self.assertEqual(LINK, s2.get(Transaction, tx_id).balancia_url)
        altro.dispose()


if __name__ == "__main__":
    unittest.main()
