"""Il seme dei test di contratto deve restare utile, non solo funzionante.

`tests/contratti.py` gira nel gate di deploy; qui si controlla che i dati con
cui lavora coprano davvero i casi: un elenco vuoto nelle risposte e' compatibile
con qualunque tipo del frontend, e il contratto non vedrebbe piu' niente.
"""

from __future__ import annotations

import unittest

from tests.contratti import richieste, risposte


class SemeDeiContrattiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.risposte = risposte()

    def test_ogni_endpoint_risponde(self) -> None:
        self.assertEqual({"projections", "fire", "fireProfile", "fireStreams", "fireExpenseRules", "firePensionShift",
                          "liabilities", "settings", "netWorth", "accounts", "transactions",
                          "summary", "summaryBreakdownMonth", "summaryBreakdownYear", "analysis", "budgets",
                          "calculations", "budgetAnnual", "budgetDashboardMonth", "budgetDashboardYear",
                          "budgetTrends", "budgetSuggestions", "goals", "investmentsDashboard", "investmentsLedger",
                          "investmentsAllocation", "instrumentHistory", "balanceSheetSeries", "notes", "recurring",
                          "categorizationRules", "categorizationSuggestions", "notifications", "backups",
                          "events", "eventDetail", "categories", "importBatches", "statementColumns",
                          "importTemplates", "scalablePreview"},
                         set(self.risposte))

    def test_gli_elenchi_non_sono_vuoti(self) -> None:
        r = self.risposte
        for nome, elenco in {
            "serie del piano": r["fire"]["plan"]["series"],
            # Le righe di tutte e quattro le leve: la risposta le porta gia'
            # calcolate, ed e' quello che il browser disegna.
            "leve": [riga for leva in r["fire"]["plan"]["leverage"] for riga in leva["rows"]],
            "fasi con pensione": [f for f in r["fire"]["plan"]["phases"] if f["kind"] == "pensione"],
            "scenari": r["projections"]["scenarios"],
            "mesi proiettati": r["projections"]["scenarios"][0]["result"]["months"],
            "campi da compilare": r["projections"]["scenarios"][1]["result"]["missing"],
            "flussi": r["fireStreams"]["streams"], "categorie in pensione": r["fireExpenseRules"]["categories"],
            "prestiti": [i for i in r["liabilities"]["items"] if i["kind"] == "term_loan"],
            "linee di credito": [i for i in r["liabilities"]["items"] if i["kind"] == "credit_line"],
            "conti": r["accounts"]["items"], "movimenti": r["transactions"]["items"],
            "valute del patrimonio": r["netWorth"]["currencies"],
            "voci di budget": r["budgets"]["items"], "obiettivi": r["goals"]["items"],
            "operazioni del ledger": r["investmentsLedger"]["items"], "appunti": r["notes"]["items"],
            "ricorrenze": r["recurring"], "backup": r["backups"]["items"],
            "categorie dell'analisi": r["analysis"]["categoryOptions"],
            "transazioni dell'analisi": r["analysis"]["categoryTransactions"],
            "eventi": r["events"]["items"],
            "movimenti dell'evento": r["eventDetail"]["movements"],
            "categorie dell'evento": r["eventDetail"]["categories"],
            "categorie dell'albero": r["categories"]["items"],
            "storico degli import": r["importBatches"]["items"],
            "colonne dell'estratto conto": r["statementColumns"]["headers"],
            "righe d'esempio dell'estratto conto": r["statementColumns"]["sample"],
            "modelli di mappatura": r["importTemplates"]["items"],
            # Le tre parti dell'anteprima di Scalable che il riquadro disegna
            # solo se ci sono: vuote, il contratto non direbbe come si leggono.
            "strumenti dell'elenco Scalable": r["scalablePreview"]["instruments"],
            "versamenti dell'elenco Scalable": r["scalablePreview"]["bankLinks"],
            "righe rifiutate dell'elenco Scalable": r["scalablePreview"]["rejected"],
        }.items():
            self.assertTrue(elenco, f"{nome}: vuoto, il contratto non lo controllerebbe")

    def test_i_campi_facoltativi_compaiono_valorizzati(self) -> None:
        profilo = self.risposte["fireProfile"]
        self.assertIsNotNone(profilo["leanAnnualExpenses"])
        self.assertTrue(any(f["amountIfStoppingNow"] is not None for f in self.risposte["fireStreams"]["streams"]))

    def test_il_bisogno_ereditato_compare(self) -> None:
        """Un campo sempre nullo passerebbe il contratto senza dire niente.

        La card mostra in grigio il bisogno che il figlio non dichiara: se l'API
        smettesse di mandare l'ereditato, il tipo del frontend lo accetterebbe
        ancora - e' `null` fra i valori possibili - e nessuno se ne accorgerebbe.
        """
        righe = self.risposte["categories"]["items"]
        self.assertTrue(any(r["essential"] for r in righe), righe)
        self.assertTrue(any(r["essential"] is None and r["essentialEffective"] for r in righe), righe)
        self.assertTrue(any(r["scope"] == "income" for r in righe), righe)

    def test_un_corpo_rifiutato_viene_riportato(self) -> None:
        errori = richieste([{"endpoint": "setting", "case": "vuoto", "body": {"valore": "x"}}])
        self.assertTrue(any("valore" in e for e in errori), errori)
