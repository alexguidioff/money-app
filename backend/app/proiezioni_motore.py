"""Il patrimonio mese per mese, da oggi in avanti, dato un insieme di ipotesi.

Una funzione pura: niente database, niente orologio, niente rete. Stesse
ipotesi, stesso risultato. Chi la chiama legge i saldi da Money e li passa.

**Ogni mese, in quest'ordine:** entrate, imposte, spese e rate, eventi e
operazioni immobiliari, versamenti o prelievi, rendimenti, saldi di fine mese.
Le imposte d'acquisto e di vendita di un immobile stanno con l'operazione che le
fa nascere, non al passo delle imposte: prima della vendita non esistono.

**Il tempo.** I mesi sono quelli del calendario. Se la data iniziale cade a meta'
mese il primo e' piu' corto, e rende in proporzione ai giorni rimasti. Un flusso
del 31 cade il 28 febbraio e di nuovo il 31 marzo: una volta al mese, sempre.

**Gli arrotondamenti** si fanno solo in uscita. Arrotondando ogni mese, 10.000
euro al 5% dopo un anno non farebbero 10.500.

**I dati che mancano.** `None` vuol dire "da compilare", non zero: il motore si
ferma ed elenca i campi (`DatiMancanti`). I valori predefiniti ci sono solo dove
l'assenza ha un significato - nessun tetto, nessuna scadenza, nessuna soglia.

**Cosa non fa.** Non calcola imposte: le riceve. Non presta denaro: se i fondi
finiscono il conto corrente va sotto zero, e un avviso dice da quando.
"""
from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import Any, Literal

from .calculation_engine import _add_months, piano_ammortamento

D = Decimal
ZERO = D(0)
UNO = D(1)
CENT = D("0.01")
CIFRE = 34


def _facoltativo(valore: Any = None) -> Any:
    """Un campo in cui `None` e' una risposta, non una dimenticanza."""
    return field(default=valore, metadata={"facoltativo": True})


@dataclass(frozen=True)
class Conto:
    id: str
    tipo: Literal["liquidita", "investimento"]
    saldo: Decimal | None
    rendimento_annuo: Decimal | None
    costo_annuo: Decimal | None
    valuta: str = "EUR"
    # Quanto ci si versa al massimo prima di passare al conto successivo.
    tetto: Decimal | None = _facoltativo()


@dataclass(frozen=True)
class Flusso:
    """Qualcosa che si ripete. L'importo e' quello della prima volta."""

    nome: str
    tipo: Literal["entrata", "imposta", "spesa"]
    importo: Decimal | None
    inizio: date | None
    crescita_annua: Decimal | None
    ogni_mesi: int = 1
    fine: date | None = _facoltativo()
    valuta: str = "EUR"
    # Assente: il conto corrente.
    conto: str | None = _facoltativo()


@dataclass(frozen=True)
class Evento:
    """Una volta sola. Positivo entra, negativo esce."""

    nome: str
    data: date | None
    importo: Decimal | None
    valuta: str = "EUR"
    conto: str | None = _facoltativo()


@dataclass(frozen=True)
class Trasferimento:
    """Da un conto all'altro. L'importo e' nella valuta del conto di partenza."""

    nome: str
    data: date | None
    importo: Decimal | None
    da: str
    a: str


@dataclass(frozen=True)
class Pagamento:
    data: date | None
    importo: Decimal | None


@dataclass(frozen=True)
class Immobile:
    """Importi in valuta base. L'IVA e' una frazione: 0.22.

    Gli acconti (la caparra) fanno parte del prezzo, e fino al rogito valgono
    come immobile: sono soldi spostati, non spesi. Un acconto precedente alla
    data iniziale e' gia' uscito dai saldi di partenza.

    I lavori sono una spesa e non aumentano il valore: quanto lo aumentino e'
    una stima, e sta nella rivalutazione o nel prezzo di vendita.
    """

    nome: str
    prezzo: Decimal | None
    data_acquisto: date | None
    agenzia_acquisto: Decimal | None
    iva_agenzia_acquisto: Decimal | None
    altri_costi_acquisto: Decimal | None
    imposte_acquisto: Decimal | None
    costi_annui: Decimal | None
    crescita_costi: Decimal | None
    rivalutazione_annua: Decimal | None
    acconti: tuple[Pagamento, ...] = ()
    lavori: tuple[Pagamento, ...] = ()
    # Senza data non si vende, e gli altri campi della vendita non servono. Con
    # la data diventano obbligatori.
    data_vendita: date | None = _facoltativo()
    prezzo_vendita: Decimal | None = _facoltativo()
    agenzia_vendita: Decimal | None = _facoltativo()  # frazione del prezzo
    iva_agenzia_vendita: Decimal | None = _facoltativo()
    imposte_vendita: Decimal | None = _facoltativo()


@dataclass(frozen=True)
class Debito:
    """Un prestito a rata costante mensile, dal giorno in cui viene erogato."""

    nome: str
    capitale: Decimal | None
    tasso_annuo: Decimal | None
    durata_mesi: int | None
    inizio: date | None


@dataclass(frozen=True)
class Ipotesi:
    data_iniziale: date | None
    mesi: int | None
    inflazione: Decimal | None
    conti: tuple[Conto, ...]
    conto_corrente: str
    flussi: tuple[Flusso, ...] = ()
    eventi: tuple[Evento, ...] = ()
    trasferimenti: tuple[Trasferimento, ...] = ()
    immobili: tuple[Immobile, ...] = ()
    debiti: tuple[Debito, ...] = ()
    valuta_base: str = "EUR"
    # Quanta valuta base vale un'unita' delle altre: {"CHF": Decimal("1.07")}.
    cambi: Mapping[str, Decimal | None] = field(default_factory=dict)
    # Quanto si tiene sul conto corrente: sotto si preleva, sopra si versa.
    saldo_operativo: Decimal = ZERO
    ordine_prelievi: tuple[str, ...] = ()
    ordine_versamenti: tuple[str, ...] = ()
    soglia_liquidita: Decimal | None = _facoltativo()


@dataclass(frozen=True)
class Mese:
    """Tutto in valuta base, al centesimo. I flussi sono quelli del mese.

    Il patrimonio cambia di: entrate - imposte - spese + eventi
    - costi_immobili + rendimenti + rivalutazioni. Nient'altro lo muove.
    """

    inizio: date
    fine: date
    patrimonio: Decimal
    patrimonio_reale: Decimal
    liquidita: Decimal
    investimenti: Decimal
    immobili: Decimal
    debiti: Decimal
    entrate: Decimal
    imposte: Decimal
    spese: Decimal  # compresi gli interessi delle rate e i costi degli immobili
    eventi: Decimal
    costi_immobili: Decimal  # agenzie, notaio, lavori
    rendimenti: Decimal
    rivalutazioni: Decimal
    saldi: Mapping[str, Decimal]  # ogni conto nella sua valuta


@dataclass(frozen=True)
class Avviso:
    """La prima volta che succede. Il testo lo scrive l'interfaccia."""

    codice: Literal["liquiditaSottoSoglia", "fondiInsufficienti"]
    mese: date
    valore: Decimal


@dataclass(frozen=True)
class Proiezione:
    patrimonio_iniziale: Decimal
    mesi: tuple[Mese, ...]
    avvisi: tuple[Avviso, ...]


class DatiMancanti(ValueError):
    """Campi da compilare prima di poter calcolare qualcosa."""

    def __init__(self, campi: list[str]) -> None:
        super().__init__("datiMancanti: " + ", ".join(campi))
        self.campi = tuple(campi)


class IpotesiNonValide(ValueError):
    """Ipotesi complete ma che non stanno in piedi."""


def tasso_mensile(annuo: Decimal) -> Decimal:
    with localcontext() as contesto:
        contesto.prec = CIFRE
        return (UNO + annuo) ** (UNO / 12) - UNO


def costo_totale(immobile: Immobile) -> Decimal:
    """Quanto esce in tutto per comprare e sistemare, costi annui esclusi."""
    _controlla_mancanti(immobile, immobile.nome)
    return (immobile.prezzo + _accessori(immobile) + immobile.imposte_acquisto
            + sum((lavoro.importo for lavoro in immobile.lavori), ZERO)).quantize(CENT)


def prezzo_di_pareggio(costo: Decimal, agenzia: Decimal = ZERO, iva: Decimal = ZERO) -> Decimal:
    """A quanto vendere per rientrare del costo, tolta l'agenzia (una frazione)."""
    trattenuto = agenzia * (UNO + iva)
    if not ZERO <= trattenuto < UNO:
        raise IpotesiNonValide("agenziaNonValida")
    return (costo / (UNO - trattenuto)).quantize(CENT)


def _accessori(immobile: Immobile) -> Decimal:
    return immobile.agenzia_acquisto * (UNO + immobile.iva_agenzia_acquisto) + immobile.altri_costi_acquisto


# --- Controlli -------------------------------------------------------------

def _mancanti(oggetto: Any, percorso: str) -> Iterator[str]:
    """I campi vuoti, con il loro indirizzo: `conti.Broker.rendimento_annuo`."""
    if isinstance(oggetto, float):
        raise IpotesiNonValide(f"floatNonAmmesso: {percorso}")
    if isinstance(oggetto, Decimal) and not oggetto.is_finite():
        raise IpotesiNonValide(f"numeroNonValido: {percorso}")
    if isinstance(oggetto, Mapping):
        for chiave, valore in oggetto.items():
            yield from [f"{percorso}.{chiave}"] if valore is None else _mancanti(valore, f"{percorso}.{chiave}")
    elif isinstance(oggetto, tuple):
        for indice, voce in enumerate(oggetto):
            nome = getattr(voce, "id", None) or getattr(voce, "nome", None) or indice
            yield from _mancanti(voce, f"{percorso}.{nome}")
    elif is_dataclass(oggetto):
        for campo in fields(oggetto):
            valore, dove = getattr(oggetto, campo.name), f"{percorso}.{campo.name}" if percorso else campo.name
            if valore is not None:
                yield from _mancanti(valore, dove)
            elif not campo.metadata.get("facoltativo"):
                yield dove
        if isinstance(oggetto, Immobile) and oggetto.data_vendita is not None:
            for nome in ("prezzo_vendita", "agenzia_vendita", "iva_agenzia_vendita", "imposte_vendita"):
                if getattr(oggetto, nome) is None:
                    yield f"{percorso}.{nome}"


def _controlla_mancanti(oggetto: Any, percorso: str = "") -> None:
    campi = list(_mancanti(oggetto, percorso))
    if campi:
        raise DatiMancanti(campi)


def _controlla(ip: Ipotesi) -> None:
    usate = {conto.valuta for conto in ip.conti} | {voce.valuta for voce in (*ip.flussi, *ip.eventi)}
    senza_cambio = sorted(usate - {ip.valuta_base} - set(ip.cambi))
    campi = list(_mancanti(ip, "")) + [f"cambi.{valuta}" for valuta in senza_cambio]
    if campi:
        raise DatiMancanti(campi)

    def pretendi(condizione: bool, motivo: str) -> None:
        if not condizione:
            raise IpotesiNonValide(motivo)

    conti = [conto.id for conto in ip.conti]
    pretendi(ip.mesi > 0, "durataNonValida")
    pretendi(len(set(conti)) == len(conti), "contiRipetuti")
    pretendi(ip.inflazione > -1, "inflazioneNonValida")
    pretendi(all(cambio > 0 for cambio in ip.cambi.values()), "cambioNonValido")
    pretendi(len(set(ip.ordine_prelievi)) == len(ip.ordine_prelievi), "ordineRipetuto")
    pretendi(len(set(ip.ordine_versamenti)) == len(ip.ordine_versamenti), "ordineRipetuto")
    pretendi(ip.conto_corrente not in (*ip.ordine_prelievi, *ip.ordine_versamenti), "contoCorrenteNellOrdine")
    citati = {ip.conto_corrente, *ip.ordine_prelievi, *ip.ordine_versamenti,
              *(voce.conto for voce in (*ip.flussi, *ip.eventi) if voce.conto is not None),
              *(conto for giro in ip.trasferimenti for conto in (giro.da, giro.a))}
    pretendi(citati <= set(conti), f"contoSconosciuto: {sorted(citati - set(conti))}")
    for conto in ip.conti:
        pretendi(conto.tipo in ("liquidita", "investimento"), f"tipoNonValido: {conto.id}")
        pretendi(conto.rendimento_annuo > -1 and ZERO <= conto.costo_annuo < 1, f"rendimentoNonValido: {conto.id}")
    for flusso in ip.flussi:
        pretendi(flusso.tipo in ("entrata", "imposta", "spesa"), f"tipoNonValido: {flusso.nome}")
        pretendi(flusso.importo >= 0 and flusso.ogni_mesi > 0 and flusso.crescita_annua > -1, f"flussoNonValido: {flusso.nome}")
    for giro in ip.trasferimenti:
        pretendi(giro.importo >= 0, f"trasferimentoNonValido: {giro.nome}")
    for casa in ip.immobili:
        versati = sum((acconto.importo for acconto in casa.acconti), ZERO)
        pretendi(versati <= casa.prezzo, f"accontiOltreIlPrezzo: {casa.nome}")
        pretendi(all(acconto.data <= casa.data_acquisto for acconto in casa.acconti), f"accontoDopoIlRogito: {casa.nome}")
        pretendi(casa.rivalutazione_annua > -1 and casa.crescita_costi > -1, f"rivalutazioneNonValida: {casa.nome}")
        pretendi(casa.data_vendita is None or casa.data_vendita > casa.data_acquisto, f"venditaPrimaDellAcquisto: {casa.nome}")
    for debito in ip.debiti:
        pretendi(debito.capitale > 0 and debito.tasso_annuo >= 0 and debito.durata_mesi > 0, f"debitoNonValido: {debito.nome}")


# --- Calendario ------------------------------------------------------------

def _indice(giorno: date) -> int:
    return giorno.year * 12 + giorno.month - 1


def _occorrenze(flusso: Flusso, dal: date, al: date) -> Iterator[tuple[date, Decimal]]:
    """Ogni volta che il flusso cade fra le due date, estremi compresi.

    La data si conta sempre dall'inizio del flusso e non dalla volta prima: di
    mese in mese, un 31 diventato 28 a febbraio resterebbe 28 per sempre.
    """
    volta = 0
    while True:
        mesi = volta * flusso.ogni_mesi
        quando = _add_months(flusso.inizio, mesi)
        if quando > al or (flusso.fine is not None and quando > flusso.fine):
            return
        if quando >= dal:
            yield quando, flusso.importo * (UNO + flusso.crescita_annua) ** (mesi // 12)
        volta += 1


# --- Motore ----------------------------------------------------------------

def proietta(ipotesi: Ipotesi) -> Proiezione:
    """Applica le ipotesi, un mese alla volta."""
    _controlla(ipotesi)
    with localcontext() as contesto:
        contesto.prec = CIFRE
        return _proietta(ipotesi)


def _proietta(ip: Ipotesi) -> Proiezione:
    dal = ip.data_iniziale
    primo = _indice(dal)
    inizi = [dal] + [_add_months(dal.replace(day=1), n) for n in range(1, ip.mesi)]
    fini = [giorno.replace(day=monthrange(giorno.year, giorno.month)[1]) for giorno in inizi]
    al = fini[-1]
    conti = {conto.id: conto for conto in ip.conti}
    corrente = ip.conto_corrente
    cambio = {ip.valuta_base: UNO, **ip.cambi}
    saldi = {conto.id: conto.saldo for conto in ip.conti}
    fattori = {conto.id: (UNO + conto.rendimento_annuo) * (UNO - conto.costo_annuo) for conto in ip.conti}

    def in_base(conto: str) -> Decimal:
        return saldi[conto] * cambio[conti[conto].valuta]

    def muovi(conto: str | None, importo_base: Decimal) -> None:
        conto = conto or corrente
        saldi[conto] += importo_base / cambio[conti[conto].valuta]

    def dentro(giorno: date) -> bool:
        return dal <= giorno <= al

    # Le voci di ogni mese, preparate prima: il giro dei mesi resta l'ordine
    # del calcolo e nient'altro.
    passi: list[dict[str, list[tuple[str | None, Decimal]]]] = [
        {"entrata": [], "imposta": [], "spesa": [], "evento": []} for _ in inizi]

    def segna(giorno: date, passo: str, conto: str | None, importo_base: Decimal) -> None:
        passi[_indice(giorno) - primo][passo].append((conto, importo_base))

    # Il giorno della vendita la casa e' gia' di un altro.
    costi_casa = (Flusso(casa.nome, "spesa", casa.costi_annui / 12, casa.data_acquisto, casa.crescita_costi,
                         fine=casa.data_vendita and casa.data_vendita - timedelta(days=1)) for casa in ip.immobili)
    for flusso in (*ip.flussi, *costi_casa):
        for quando, importo in _occorrenze(flusso, dal, al):
            segna(quando, flusso.tipo, flusso.conto, importo * cambio[flusso.valuta])
    for evento in ip.eventi:
        if dentro(evento.data):
            segna(evento.data, "evento", evento.conto, evento.importo * cambio[evento.valuta])

    rate: list[list[tuple[str, Decimal, Decimal]]] = [[] for _ in inizi]
    erogazioni: list[list[tuple[str, Decimal]]] = [[] for _ in inizi]
    residui: dict[str, Decimal] = {}
    for debito in ip.debiti:
        piano, motivo = piano_ammortamento(debito.capitale, debito.tasso_annuo * 100, debito.inizio,
                                           _add_months(debito.inizio, debito.durata_mesi))
        if motivo:
            raise IpotesiNonValide(f"{motivo}: {debito.nome}")
        residui[debito.nome] = debito.capitale if debito.inizio < dal else ZERO
        if dentro(debito.inizio):
            erogazioni[_indice(debito.inizio) - primo].append((debito.nome, debito.capitale))
        for rata in piano:
            # Il piano parla in float ma sono gia' centesimi interi: passando
            # dal testo si riprende la cifra esatta.
            quando = date.fromisoformat(rata["dueOn"])
            quota, interessi = D(str(rata["principal"])), D(str(rata["interest"]))
            if quando < dal:
                residui[debito.nome] -= quota
            elif quando <= al:
                rate[_indice(quando) - primo].append((debito.nome, quota, interessi))

    valori: dict[str, Decimal] = {}
    for casa in ip.immobili:
        if casa.data_vendita is not None and casa.data_vendita < dal:
            valori[casa.nome] = ZERO
        elif casa.data_acquisto < dal:
            mesi = max(0, primo - _indice(casa.data_acquisto) - 1)
            valori[casa.nome] = casa.prezzo * (UNO + casa.rivalutazione_annua) ** (D(mesi) / 12)
        else:
            valori[casa.nome] = sum((voce.importo for voce in casa.acconti if voce.data < dal), ZERO)

    def totale(tipo: str) -> Decimal:
        return sum((in_base(conto.id) for conto in ip.conti if conto.tipo == tipo), ZERO)

    def patrimonio() -> Decimal:
        return (totale("liquidita") + totale("investimento") + sum(valori.values(), ZERO)
                - sum(residui.values(), ZERO))

    iniziale = patrimonio()
    righe: list[Mese] = []
    avvisi: dict[str, Avviso] = {}
    trascorsi = ZERO

    for n, (inizio, fine) in enumerate(zip(inizi, fini)):
        somme = dict.fromkeys(("entrata", "imposta", "spesa", "evento"), ZERO)
        accessori = rivalutazioni = rendimenti = ZERO

        def nel_mese(giorno: date | None) -> bool:
            return giorno is not None and inizio <= giorno <= fine

        # 1-3. Entrate, imposte, spese.
        for passo, segno in (("entrata", 1), ("imposta", -1), ("spesa", -1)):
            for conto, importo in passi[n][passo]:
                muovi(conto, segno * importo)
                somme[passo] += importo
        # 3. Le rate: gli interessi sono una spesa, il capitale riduce il debito.
        #    Un prestito erogato oggi paga la prima rata il mese prossimo.
        for nome, quota, interessi in rate[n]:
            muovi(None, -quota - interessi)
            residui[nome] -= quota
            somme["spesa"] += interessi

        # 4. Eventi, erogazioni, trasferimenti, immobili.
        for conto, importo in passi[n]["evento"]:
            muovi(conto, importo)
            somme["evento"] += importo
        for nome, capitale in erogazioni[n]:
            muovi(None, capitale)
            residui[nome] += capitale
        for giro in ip.trasferimenti:
            if nel_mese(giro.data):
                saldi[giro.da] -= giro.importo
                muovi(giro.a, giro.importo * cambio[conti[giro.da].valuta])
        for casa in ip.immobili:
            for acconto in casa.acconti:
                if nel_mese(acconto.data):
                    muovi(None, -acconto.importo)
                    valori[casa.nome] += acconto.importo
            if nel_mese(casa.data_acquisto):
                muovi(None, valori[casa.nome] - casa.prezzo - _accessori(casa) - casa.imposte_acquisto)
                valori[casa.nome] = casa.prezzo
                accessori += _accessori(casa)
                somme["imposta"] += casa.imposte_acquisto
            for lavoro in casa.lavori:
                if nel_mese(lavoro.data):
                    muovi(None, -lavoro.importo)
                    accessori += lavoro.importo
            if nel_mese(casa.data_vendita):
                agenzia = casa.prezzo_vendita * casa.agenzia_vendita * (UNO + casa.iva_agenzia_vendita)
                muovi(None, casa.prezzo_vendita - agenzia - casa.imposte_vendita)
                rivalutazioni += casa.prezzo_vendita - valori[casa.nome]
                valori[casa.nome] = ZERO
                accessori += agenzia
                somme["imposta"] += casa.imposte_vendita

        # 5. Il conto corrente torna al saldo operativo. Prima si coprono gli
        #    altri conti finiti sotto zero per un flusso scritto su di loro.
        for conto in conti:
            if conto != corrente and saldi[conto] < 0:
                muovi(None, in_base(conto))
                saldi[conto] = ZERO
        serve = ip.saldo_operativo - in_base(corrente)
        for conto in ip.ordine_prelievi if serve > 0 else ():
            preso = min(serve, in_base(conto))
            muovi(conto, -preso)
            muovi(None, preso)
            serve -= preso
        avanza = in_base(corrente) - ip.saldo_operativo
        for conto in ip.ordine_versamenti if avanza > 0 else ():
            tetto = conti[conto].tetto
            posto = avanza if tetto is None else max(ZERO, (tetto - saldi[conto]) * cambio[conti[conto].valuta])
            messo = min(avanza, posto)
            muovi(None, -messo)
            muovi(conto, messo)
            avanza -= messo

        # 6. Rendimenti. Il primo mese vale per i giorni che restano; un conto
        #    in rosso non rende, e una casa comincia a rivalutarsi dal mese dopo.
        quota_mese = D((fine - inizio).days + 1) / D(fine.day)
        trascorsi += quota_mese
        for conto in conti:
            if saldi[conto] > 0:
                prima = in_base(conto)
                saldi[conto] *= fattori[conto] ** (quota_mese / 12)
                rendimenti += in_base(conto) - prima
        for casa in ip.immobili:
            if casa.data_acquisto < inizio and valori[casa.nome] > 0:
                prima = valori[casa.nome]
                valori[casa.nome] *= (UNO + casa.rivalutazione_annua) ** (quota_mese / 12)
                rivalutazioni += valori[casa.nome] - prima

        # 7. I saldi di fine mese.
        netto, liquidita = patrimonio(), totale("liquidita")
        cent = lambda valore: valore.quantize(CENT) + ZERO  # noqa: E731 - il "+ ZERO" toglie il "-0.00"
        righe.append(Mese(
            inizio, fine, cent(netto), cent(netto / (UNO + ip.inflazione) ** (trascorsi / 12)), cent(liquidita),
            cent(totale("investimento")), cent(sum(valori.values(), ZERO)), cent(sum(residui.values(), ZERO)),
            cent(somme["entrata"]), cent(somme["imposta"]), cent(somme["spesa"]), cent(somme["evento"]),
            cent(accessori), cent(rendimenti), cent(rivalutazioni),
            {conto: cent(saldo) for conto, saldo in saldi.items()}))
        if ip.soglia_liquidita is not None and liquidita < ip.soglia_liquidita:
            avvisi.setdefault("liquiditaSottoSoglia", Avviso("liquiditaSottoSoglia", inizio, cent(liquidita)))
        if cent(saldi[corrente]) < 0:
            avvisi.setdefault("fondiInsufficienti", Avviso("fondiInsufficienti", inizio, cent(in_base(corrente))))

    return Proiezione(iniziale.quantize(CENT), tuple(righe), tuple(avvisi.values()))
