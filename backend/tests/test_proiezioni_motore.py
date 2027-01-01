"""Il motore delle proiezioni. Tutti gli importi sono inventati."""
import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

from app.proiezioni_motore import (Conto, DatiMancanti, Debito, Evento, Flusso, Immobile, Ipotesi, IpotesiNonValide,
                                   Pagamento, Trasferimento, costo_totale, prezzo_di_pareggio, proietta, tasso_mensile)

CENT = D("0.01")


def conto(id="Banca", saldo="10000", rendimento="0", tipo="liquidita", costo="0", **altro):
    return Conto(id, tipo, D(saldo), D(rendimento), D(costo), **altro)


def ipotesi(**altro):
    valori = dict(data_iniziale=date(2027, 1, 1), mesi=12, inflazione=D(0), conti=(conto(),), conto_corrente="Banca")
    return Ipotesi(**{**valori, **altro})


def flusso(nome="Stipendio", tipo="entrata", importo="100", inizio=date(2027, 1, 1), crescita="0", **altro):
    return Flusso(nome, tipo, D(importo), inizio, D(crescita), **altro)


def casa(**altro):
    valori = dict(nome="Casa", prezzo=D(200000), data_acquisto=date(2027, 3, 10), agenzia_acquisto=D(8000),
                  iva_agenzia_acquisto=D("0.22"), altri_costi_acquisto=D(0), imposte_acquisto=D(0), costi_annui=D(0),
                  crescita_costi=D(0), rivalutazione_annua=D(0), lavori=(Pagamento(date(2027, 5, 1), D(25000)),))
    return Immobile(**{**valori, **altro})


class AccettazioneTests(unittest.TestCase):
    def test_1_senza_flussi_e_rendimento_il_saldo_non_cambia(self):
        for riga in proietta(ipotesi(mesi=120)).mesi:
            self.assertEqual((D(10000), D(10000)), (riga.patrimonio, riga.saldi["Banca"]))

    def test_2_diecimila_al_cinque_per_cento_dopo_un_anno(self):
        esito = proietta(ipotesi(conti=(conto(rendimento="0.05"),)))
        self.assertEqual(D("10500.00"), esito.mesi[-1].patrimonio)
        self.assertEqual(D("1.05"), ((1 + tasso_mensile(D("0.05"))) ** 12).quantize(D("1E-20")))

    def test_3_un_trasferimento_non_cambia_il_patrimonio(self):
        esito = proietta(ipotesi(
            conti=(conto(), conto("Broker", "500", tipo="investimento"), conto("Svizzera", "0", valuta="CHF")),
            cambi={"CHF": D("1.0700")},
            trasferimenti=(Trasferimento("a", date(2027, 2, 28), D(3000), "Banca", "Broker"),
                           Trasferimento("b", date(2027, 4, 1), D(1070), "Banca", "Svizzera"))))
        self.assertEqual({D(10500)}, {riga.patrimonio for riga in esito.mesi})
        self.assertEqual({"Banca": D(5930), "Broker": D(3500), "Svizzera": D(1000)}, dict(esito.mesi[-1].saldi))

    def test_4_costo_totale_e_pareggio(self):
        costo = costo_totale(casa())
        self.assertEqual(D("234760.00"), costo)
        self.assertEqual(costo, prezzo_di_pareggio(costo))
        self.assertEqual(D("239551.02"), prezzo_di_pareggio(costo, D("0.02")))
        self.assertEqual(D("240631.41"), prezzo_di_pareggio(costo, D("0.02"), D("0.22")))

    def test_4_vendere_al_pareggio_riporta_al_punto_di_partenza(self):
        for agenzia, iva in (("0", "0"), ("0.02", "0"), ("0.02", "0.22")):
            prezzo = prezzo_di_pareggio(costo_totale(casa()), D(agenzia), D(iva))
            esito = proietta(ipotesi(mesi=72, conti=(conto(saldo="300000"),), immobili=(casa(
                data_vendita=date(2032, 3, 10), prezzo_vendita=prezzo, agenzia_vendita=D(agenzia),
                iva_agenzia_vendita=D(iva), imposte_vendita=D(0)),)))
            self.assertAlmostEqual(D(300000), esito.mesi[-1].patrimonio, delta=CENT)
            self.assertEqual(D(0), esito.mesi[-1].immobili)

    def test_5_nessun_flusso_saltato_o_doppio(self):
        # Ogni giorno d'inizio, a cavallo del 29 febbraio 2028.
        for giorno in range(1, 32):
            for partenza in (date(2027, 12, 1), date(2028, 1, 31), date(2028, 2, 29)):
                esito = proietta(ipotesi(data_iniziale=partenza, mesi=26,
                                         flussi=(flusso(inizio=date(2027, 10, giorno)),)))
                # Il primo mese puo' essere gia' passato, gli altri ne hanno uno.
                self.assertIn(esito.mesi[0].entrate, (D(0), D(100)))
                self.assertEqual([D(100)] * 25, [riga.entrate for riga in esito.mesi[1:]], (giorno, partenza))

    def test_5_i_mesi_coprono_ogni_giorno_una_volta(self):
        mesi = proietta(ipotesi(data_iniziale=date(2028, 1, 31), mesi=15)).mesi
        self.assertEqual((date(2028, 1, 31), date(2028, 1, 31)), (mesi[0].inizio, mesi[0].fine))
        self.assertEqual(date(2028, 2, 29), mesi[1].fine)
        for prima, dopo in zip(mesi, mesi[1:]):
            self.assertEqual(1, (dopo.inizio - prima.fine).days)

    def test_6_stesse_ipotesi_stesso_risultato(self):
        quadro = ipotesi(mesi=60, conti=(conto(rendimento="0.013"),), flussi=(flusso(crescita="0.02"),))
        self.assertEqual(proietta(quadro), proietta(quadro))


class FlussiTests(unittest.TestCase):
    def test_frequenza_fine_e_crescita(self):
        esito = proietta(ipotesi(mesi=36, flussi=(
            flusso(ogni_mesi=12, crescita="0.10", inizio=date(2027, 3, 31)),
            flusso("Palestra", "spesa", "30", inizio=date(2027, 1, 15), fine=date(2027, 4, 15)))))
        self.assertEqual([D(100), D(110), D(121)], [riga.entrate for riga in esito.mesi if riga.entrate])
        self.assertEqual(4, sum(1 for riga in esito.mesi if riga.spese))

    def test_la_crescita_scatta_al_compimento_dell_anno(self):
        righe = proietta(ipotesi(mesi=14, flussi=(flusso(crescita="0.10"),))).mesi
        self.assertEqual([D(100)] * 12 + [D(110)] * 2, [riga.entrate for riga in righe])

    def test_valuta_del_flusso(self):
        esito = proietta(ipotesi(mesi=1, flussi=(flusso(valuta="CHF"),), cambi={"CHF": D("1.05")}))
        self.assertEqual(D(105), esito.mesi[0].entrate)

    def test_evento_una_volta_sola_e_mai_prima_della_partenza(self):
        esito = proietta(ipotesi(eventi=(Evento("Regalo", date(2027, 6, 30), D(500)),
                                         Evento("Gia' nel saldo", date(2026, 12, 31), D(999)))))
        self.assertEqual(D(500), sum(riga.eventi for riga in esito.mesi))
        self.assertEqual(D(10500), esito.mesi[-1].patrimonio)

    def test_primo_mese_parziale_rende_in_proporzione(self):
        mezzo = proietta(ipotesi(data_iniziale=date(2027, 4, 16), mesi=1, conti=(conto(rendimento="0.12"),)))
        atteso = (D(10000) * D("1.12") ** (D(1) / 24)).quantize(CENT)
        self.assertEqual(atteso, mezzo.mesi[0].patrimonio)

    def test_costo_e_inflazione(self):
        esito = proietta(ipotesi(inflazione=D("0.03"), conti=(conto(rendimento="0.05", costo="0.01"),)))
        self.assertEqual(D("10395.00"), esito.mesi[-1].patrimonio)
        self.assertEqual((D(10395) / D("1.03")).quantize(CENT), esito.mesi[-1].patrimonio_reale)


class OrdineDeiContiTests(unittest.TestCase):
    CONTI = (conto(saldo="1000"), conto("Deposito", "2000"), conto("Broker", "5000", tipo="investimento"))

    def test_i_prelievi_seguono_l_ordine(self):
        esito = proietta(ipotesi(mesi=1, conti=self.CONTI, saldo_operativo=D(500), ordine_prelievi=("Deposito", "Broker"),
                                 eventi=(Evento("Auto", date(2027, 1, 5), D(-4000)),)))
        self.assertEqual({"Banca": D(500), "Deposito": D(0), "Broker": D(3500)}, dict(esito.mesi[0].saldi))
        self.assertEqual((), esito.avvisi)

    def test_i_versamenti_riempiono_fino_al_tetto(self):
        conti = (self.CONTI[0], replace(self.CONTI[1], tetto=D(2300)), self.CONTI[2])
        esito = proietta(ipotesi(mesi=1, conti=conti, saldo_operativo=D(200), ordine_versamenti=("Deposito", "Broker")))
        self.assertEqual({"Banca": D(200), "Deposito": D(2300), "Broker": D(5500)}, dict(esito.mesi[0].saldi))

    def test_un_conto_finito_sotto_zero_si_copre_dal_corrente(self):
        esito = proietta(ipotesi(mesi=1, conti=self.CONTI, flussi=(flusso("Quota", "spesa", "2500", conto="Deposito"),)))
        self.assertEqual({"Banca": D(500), "Deposito": D(0), "Broker": D(5000)}, dict(esito.mesi[0].saldi))

    def test_un_conto_in_rosso_non_rende(self):
        esito = proietta(ipotesi(conti=(conto(saldo="100", rendimento="0.05"),),
                                 eventi=(Evento("Spesa", date(2027, 1, 2), D(-400)),)))
        self.assertEqual((D(-300), D(0)), (esito.mesi[-1].patrimonio, sum(riga.rendimenti for riga in esito.mesi)))

    def test_trasferimento_che_parte_da_un_altra_valuta(self):
        esito = proietta(ipotesi(mesi=1, conti=(conto(), conto("Svizzera", "1000", valuta="CHF")), cambi={"CHF": D("1.10")},
                                 trasferimenti=(Trasferimento("a", date(2027, 1, 9), D(200), "Svizzera", "Banca"),)))
        self.assertEqual({"Banca": D(10220), "Svizzera": D(800)}, dict(esito.mesi[0].saldi))
        self.assertEqual(esito.patrimonio_iniziale, esito.mesi[0].patrimonio)

    def test_avvisi_solo_la_prima_volta(self):
        esito = proietta(ipotesi(conti=(conto(saldo="1000"),), soglia_liquidita=D(500),
                                 flussi=(flusso("Affitto", "spesa", "300"),)))
        self.assertEqual([("liquiditaSottoSoglia", date(2027, 2, 1), D(400)), ("fondiInsufficienti", date(2027, 4, 1), D(-200))],
                         [(avviso.codice, avviso.mese, avviso.valore) for avviso in esito.avvisi])


class ImmobiliEDebitiTests(unittest.TestCase):
    def test_l_acconto_sposta_i_soldi_e_il_rogito_paga_il_resto(self):
        esito = proietta(ipotesi(conti=(conto(saldo="300000"),), immobili=(casa(
            agenzia_acquisto=D(0), lavori=(), acconti=(Pagamento(date(2027, 1, 20), D(15000)),)),)))
        self.assertEqual((D(300000), D(15000), D(285000)),
                         (esito.mesi[0].patrimonio, esito.mesi[0].immobili, esito.mesi[0].liquidita))
        self.assertEqual((D(300000), D(200000), D(100000)),
                         (esito.mesi[2].patrimonio, esito.mesi[2].immobili, esito.mesi[2].liquidita))

    def test_l_acconto_gia_versato_non_si_paga_due_volte(self):
        esito = proietta(ipotesi(conti=(conto(saldo="285000"),), immobili=(casa(
            agenzia_acquisto=D(0), lavori=(), acconti=(Pagamento(date(2026, 12, 20), D(15000)),)),)))
        self.assertEqual(D(300000), esito.patrimonio_iniziale)
        self.assertEqual(D(100000), esito.mesi[2].liquidita)

    def test_lavori_pagati_un_po_alla_volta(self):
        rate = tuple(Pagamento(date(2027, mese, 28), D(1000)) for mese in range(4, 9))
        esito = proietta(ipotesi(conti=(conto(saldo="300000"),), immobili=(casa(lavori=rate),)))
        self.assertEqual([D(1000)] * 5, [riga.costi_immobili for riga in esito.mesi[3:8]])

    def test_la_rivalutazione_comincia_dal_mese_dopo_il_rogito(self):
        righe = proietta(ipotesi(mesi=15, conti=(conto(saldo="300000"),), immobili=(
            casa(rivalutazione_annua=D("0.03")),))).mesi
        self.assertEqual((D(200000), D(206000)), (righe[2].immobili, righe[14].immobili))

    def test_costi_annui_dal_rogito_alla_vendita(self):
        esito = proietta(ipotesi(mesi=24, conti=(conto(saldo="300000"),), immobili=(casa(
            costi_annui=D(1200), data_vendita=date(2028, 3, 10), prezzo_vendita=D(200000), agenzia_vendita=D(0),
            iva_agenzia_vendita=D(0), imposte_vendita=D(0)),)))
        self.assertEqual(D(1200), sum(riga.spese for riga in esito.mesi))

    def test_un_prestito_non_cambia_il_patrimonio_e_si_estingue(self):
        esito = proietta(ipotesi(mesi=26, conti=(conto(saldo="20000"),), debiti=(
            Debito("Prestito", D(12000), D("0.06"), 24, date(2027, 1, 31)),)))
        self.assertEqual((D(20000), D(12000), D(32000)),
                         (esito.mesi[0].patrimonio, esito.mesi[0].debiti, esito.mesi[0].liquidita))
        self.assertEqual(D(0), esito.mesi[-1].debiti)
        interessi = sum(riga.spese for riga in esito.mesi)
        self.assertGreater(interessi, 0)
        self.assertEqual(D(20000) - interessi, esito.mesi[-1].patrimonio)

    def test_un_prestito_gia_in_corso_parte_dal_residuo(self):
        debito = Debito("Prestito", D(12000), D(0), 24, date(2026, 1, 1))
        esito = proietta(ipotesi(debiti=(debito,)))
        # Scadenze dal 1/2/2026: undici rate pagate prima del 1/1/2027.
        self.assertEqual(D(10000) - D(6500), esito.patrimonio_iniziale)

    def test_ogni_variazione_del_patrimonio_e_spiegata(self):
        esito = proietta(ipotesi(
            mesi=72, inflazione=D("0.02"), saldo_operativo=D(3000), cambi={"CHF": D("1.03")},
            conti=(conto(saldo="40000"), conto("Broker", "230000", "0.05", "investimento", "0.002"),
                   conto("Svizzera", "4000", "0.01", valuta="CHF")),
            ordine_prelievi=("Svizzera", "Broker"), ordine_versamenti=("Broker",),
            flussi=(flusso(importo="2100", crescita="0.02"), flusso("Vita", "spesa", "1300", crescita="0.03"),
                    flusso("Tasse", "imposta", "150", ogni_mesi=6), flusso("Quota", "spesa", "40", valuta="CHF", conto="Svizzera")),
            eventi=(Evento("Regalo", date(2027, 2, 1), D(25000)),),
            debiti=(Debito("Prestito", D(30000), D("0.04"), 60, date(2027, 3, 1)),),
            immobili=(casa(costi_annui=D(2400), crescita_costi=D("0.02"), rivalutazione_annua=D("0.01"), imposte_acquisto=D(3000),
                           acconti=(Pagamento(date(2027, 1, 15), D(10000)),), data_vendita=date(2032, 3, 10),
                           prezzo_vendita=D(260000), agenzia_vendita=D("0.02"), iva_agenzia_vendita=D("0.22"),
                           imposte_vendita=D(1000)),)))
        prima = esito.patrimonio_iniziale
        for riga in esito.mesi:
            spiegato = (riga.entrate - riga.imposte - riga.spese + riga.eventi - riga.costi_immobili
                        + riga.rendimenti + riga.rivalutazioni)
            self.assertAlmostEqual(riga.patrimonio - prima, spiegato, delta=D("0.05"), msg=riga.inizio)
            self.assertAlmostEqual(riga.patrimonio, riga.liquidita + riga.investimenti + riga.immobili - riga.debiti,
                                   delta=D("0.02"))
            prima = riga.patrimonio


class DatiMancantiTests(unittest.TestCase):
    def test_un_campo_vuoto_non_diventa_zero(self):
        with self.assertRaises(DatiMancanti) as errore:
            proietta(ipotesi(inflazione=None, conti=(replace(conto(), rendimento_annuo=None),),
                             flussi=(flusso(valuta="CHF"), replace(flusso("Vita"), importo=None)),
                             immobili=(casa(imposte_acquisto=None, data_vendita=date(2032, 1, 1), prezzo_vendita=D(1),
                                            agenzia_vendita=D(0), iva_agenzia_vendita=D(0)),)))
        self.assertEqual({"inflazione", "conti.Banca.rendimento_annuo", "flussi.Vita.importo", "cambi.CHF",
                          "immobili.Casa.imposte_acquisto", "immobili.Casa.imposte_vendita"}, set(errore.exception.campi))

    def test_il_costo_totale_non_inventa_le_imposte(self):
        with self.assertRaises(DatiMancanti):
            costo_totale(casa(imposte_acquisto=None))

    def test_niente_float_per_il_denaro(self):
        with self.assertRaises(IpotesiNonValide):
            proietta(ipotesi(conti=(replace(conto(), saldo=10000.0),)))

    def test_ipotesi_che_non_stanno_in_piedi(self):
        sbagliate = [dict(mesi=0), dict(conto_corrente="Altrove"), dict(ordine_prelievi=("Banca",)),
                     dict(conti=(conto(), conto())), dict(cambi={"CHF": D(0)}),
                     dict(immobili=(casa(acconti=(Pagamento(date(2027, 4, 1), D(1)),)),)),
                     dict(immobili=(casa(acconti=(Pagamento(date(2027, 1, 1), D(200001)),)),))]
        for campi in sbagliate:
            with self.subTest(campi=list(campi)), self.assertRaises(IpotesiNonValide):
                proietta(ipotesi(**campi))


if __name__ == "__main__":
    unittest.main()
