"""Scenari delle proiezioni: base piu' differenze. Tutti gli importi sono inventati."""
import unittest
from datetime import date
from decimal import Decimal as D

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import proiezioni_routes as rotte
from app.database import Base
from app.interchange import build_export
from app.interchange_import import import_data
from app.models import Account, BudgetPlan, ProjectionScenario
from tests.categorie_fixture import categoria

IMPOSTAZIONI = {"months": 24, "inflation": "0", "liquidReturn": "0", "investedReturn": "0", "investedCost": "0"}
CASA = {"id": "casa", "name": "Casa", "price": "6000", "purchaseDate": "2099-01-01", "purchaseAgency": "0",
        "purchaseAgencyVat": "22", "otherPurchaseCosts": "0", "yearlyCosts": "0", "appreciation": "0"}


def flusso(id, importo, kind="expense", **altro):
    return {"id": id, "name": id.title(), "kind": kind, "amount": importo, **altro}


class ScenariTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.s = Session(self.engine)
        self.s.add_all([Account(name="Banca", source_group="bank", starting_balance=D(3000)),
                        Account(name="Deposito", source_group="asset", starting_balance=D(2000), is_liquid=False),
                        Account(name="Chiuso", source_group="bank", starting_balance=D(999), is_active=False),
                        Account(name="Accantonato", source_group="bank", starting_balance=D(999), counts_in_net_worth=False)])
        self.s.commit()

    def tearDown(self):
        self.s.close(); self.engine.dispose()

    def base(self, **campi):
        dati = {"settings": IMPOSTAZIONI, "flows": [flusso("stipendio", "1000", "income"), flusso("vita", "600")], **campi}
        rotte.salva_base(rotte.BasePayload(data=dati), self.s)

    def scenario(self, nome="Prova", **dati):
        return rotte.crea_scenario(rotte.ScenarioPayload(name=nome, data=dati), self.s)["id"]

    def esito(self, indice=0):
        return rotte.proiezioni(self.s)["scenarios"][indice]

    def test_parte_dai_saldi_di_money(self):
        self.base(); self.scenario()
        uscita = rotte.proiezioni(self.s)
        self.assertEqual({"Banca": "current", "Deposito": "invested"}, {c["name"]: c["bucket"] for c in uscita["accounts"]})
        self.assertEqual(5000, uscita["scenarios"][0]["result"]["initial"])

    def test_una_correzione_della_base_vale_per_tutti(self):
        self.base()
        self.scenario("A"); self.scenario("B", flows=[flusso("affitto", "300")])
        self.assertEqual([5400, 5100], [self.esito(i)["result"]["months"][0]["netWorth"] for i in (0, 1)])
        self.base(flows=[flusso("stipendio", "1200", "income"), flusso("vita", "600")])
        self.assertEqual([5600, 5300], [self.esito(i)["result"]["months"][0]["netWorth"] for i in (0, 1)])

    def test_lo_scenario_cambia_un_campo_toglie_una_voce_e_ne_aggiunge_una(self):
        self.base()
        self.scenario(settings={"months": 12}, flows=[{"id": "stipendio", "amount": "2000"}, {"id": "vita", "removed": True},
                                                      flusso("affitto", "500")])
        esito = self.esito()
        self.assertEqual("Stipendio", esito["effective"]["flows"][0]["name"])
        self.assertEqual(12, len(esito["result"]["months"]))
        self.assertEqual((2000, 500), (esito["result"]["months"][0]["income"], esito["result"]["months"][0]["expenses"]))

    def test_conti_spostati_corretti_o_esclusi(self):
        self.base(accounts={"Deposito": {"bucket": "liquid", "balance": "1500"}, "Banca": {"bucket": "excluded"}})
        self.scenario()
        mese = self.esito()["result"]["months"][0]
        self.assertEqual((1900, 0), (mese["liquid"], mese["invested"]))

    def test_i_campi_vuoti_si_elencano_con_il_loro_nome(self):
        self.base(settings={"months": 12, "inflation": "2"}, flows=[flusso("bonus", None, "income")],
                  properties=[{**CASA, "price": None}])
        self.scenario()
        risultato = self.esito()["result"]
        self.assertEqual([], risultato["months"])
        self.assertEqual({(None, "liquidReturn"), (None, "investedReturn"), (None, "investedCost"), ("Bonus", "amount"),
                          ("Casa", "price")}, {(v["name"], v["field"]) for v in risultato["missing"]})

    def test_imposte_e_lavori_senza_data_restano_fuori_e_si_dice(self):
        self.base(properties=[{**CASA, "works": "800", "saleDate": "2099-06-01", "salePrice": "7000", "saleAgency": "0",
                               "saleAgencyVat": "0"}])
        self.scenario()
        risultato = self.esito()["result"]
        self.assertTrue(risultato["months"])
        self.assertEqual([("works", 800.0), ("purchaseTaxes", None), ("saleTaxes", None)],
                         [(v["kind"], v["amount"]) for v in risultato["excluded"]])

    def test_lavori_divisi_nei_mesi_e_caparra_gia_versata(self):
        doc = rotte._documento({"settings": IMPOSTAZIONI, "properties": [{
            **CASA, "purchaseDate": "2027-02-10", "depositPaid": "1000", "works": "900", "worksStart": "2027-03-31",
            "worksMonths": 3, "purchaseTaxes": "0"}]})
        conti = [{"name": "Banca", "currency": "EUR", "value": 9000, "bucket": "current"}]
        mesi = rotte._calcola(doc, conti, None, date(2027, 1, 1))
        self.assertEqual(10000, mesi["initial"])
        self.assertEqual([9000, 4000, 3700, 3400, 3100, 3100], [m["liquid"] for m in mesi["months"][:6]])

    def test_valuta_estera_senza_cambio_si_chiede(self):
        self.base(flows=[flusso("paga", "100", "income", currency="CHF")]); self.scenario()
        self.assertEqual([{"section": "settings", "name": None, "field": "chfRate"}], self.esito()["result"]["missing"])

    def test_le_ipotesi_non_verificate_si_dichiarano(self):
        self.base(); self.scenario(flows=[flusso("affitto", "300", verified=False)])
        self.assertEqual(["Affitto"], self.esito()["unverified"])

    def test_il_budget_diventa_flussi_mensili(self):
        spesa = categoria(self.s, "Groceries")
        for mese in (1, 2, 3):
            self.s.add(BudgetPlan(period=date(2027, mese, 1), budget_type="Expenses", category_id=spesa, amount=D(400), currency="EUR"))
        self.s.commit()
        flussi = rotte.flussi_dal_budget(2027, self.s)["flows"]
        self.assertEqual([("Groceries", "expense", "100.00")], [(f["name"], f["kind"], f["amount"]) for f in flussi])

    def test_rifiuta_dati_che_non_stanno_in_piedi(self):
        self.base(); scenario = self.scenario(flows=[{"id": "vita", "amount": "1"}])
        for dati in ({"flows": [{"id": "x"}]}, {"flows": [{**flusso("x", "1"), "importo": 3}]}, {"sbagliato": 1},
                     {"flows": [flusso("x", "NaN")]}, {"flows": "no"}, {"settings": {"months": 0}}):
            with self.subTest(dati=dati), self.assertRaises(HTTPException) as errore:
                rotte.salva_scenario(scenario, rotte.ScenarioPayload(name="X", data=dati), self.s)
            self.assertEqual((422, "projectionInvalid"), (errore.exception.status_code, errore.exception.detail))
        # Lo scenario modifica "vita": dalla base non si puo' togliere.
        with self.assertRaises(HTTPException) as errore:
            self.base(flows=[flusso("stipendio", "1000", "income")])
        self.assertEqual("projectionBaseInUse", errore.exception.detail)

    def test_la_base_non_si_tocca_come_uno_scenario(self):
        self.base()
        base = self.s.query(ProjectionScenario).one()
        with self.assertRaises(HTTPException):
            rotte.cancella_scenario(base.id, self.s)

    def test_cancellare_e_leggere_non_scrivono_altro(self):
        self.assertFalse(rotte.proiezioni(self.s)["configured"])
        self.assertEqual(0, self.s.query(ProjectionScenario).count())
        self.base(); scenario = self.scenario()
        rotte.cancella_scenario(scenario, self.s)
        self.assertEqual([], rotte.proiezioni(self.s)["scenarios"])

    def test_il_backup_li_porta_con_se(self):
        self.base(); self.scenario("Affitto", flows=[flusso("affitto", "300")])
        altro = create_engine("sqlite://")
        Base.metadata.create_all(altro)
        with Session(altro) as s2:
            import_data(s2, build_export(self.s), source_name="giro.xlsx")
            self.assertEqual(rotte.proiezioni(self.s)["scenarios"][0]["result"], rotte.proiezioni(s2)["scenarios"][0]["result"])
        altro.dispose()


if __name__ == "__main__":
    unittest.main()
