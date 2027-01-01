"""Gli scenari delle proiezioni: una base comune e, per ognuno, solo le differenze.

La base e' un documento completo di ipotesi; uno scenario porta i campi che
cambiano, le voci che aggiunge e quelle che toglie (`removed`). Si uniscono a
ogni lettura: un dato corretto nella base vale subito per tutti.

I saldi non si salvano: si leggono da Money nel momento in cui si guarda, e i
risultati si ricalcolano. Salvati, racconterebbero il giorno in cui sono stati
scritti.

Cosa succede a un dato che manca dipende da quale dato e'. Senza l'importo di un
flusso non c'e' un risultato, e lo scenario elenca cosa compilare (`missing`).
Imposte e lavori senza data invece si lasciano fuori dal conto e lo si dice
accanto al risultato (`excluded`): un numero parziale dichiarato serve, uno zero
taciuto no.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import proiezioni_motore as motore
from .core_routes import BASE_CURRENCY, _fx_to_base, accounts, budget_annual, num
from .database import get_session
from .models import ProjectionScenario

router = APIRouter()
D = Decimal
# Un campo che si chiama `date` coprirebbe il tipo dentro la sua stessa classe.
Giorno = date
ZERO = D(0)
CENTO = D(100)
CORRENTE = "current"
LISTE = ("flows", "events", "properties", "debts")


class _Modello(BaseModel):
    # Una chiave scritta male non si perde in silenzio: si rifiuta.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class _Voce(_Modello):
    id: str = Field(min_length=1, max_length=60, pattern=r"^[\w-]+$")
    name: str = Field(min_length=1, max_length=120)
    removed: bool = False
    # Falso: un'ipotesi da controllare, e accanto al risultato lo si dice.
    verified: bool = True


class FlowItem(_Voce):
    kind: Literal["income", "expense", "tax"]
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default=BASE_CURRENCY, pattern=r"^[A-Z]{3}$")
    everyMonths: int = Field(default=1, ge=1, le=120)
    start: date | None = None  # assente: da subito
    end: date | None = None
    growth: Decimal | None = Field(default=None, gt=-100, le=100)  # assente: come l'inflazione


class EventItem(_Voce):
    date: Giorno | None = None
    amount: Decimal | None = None
    currency: str = Field(default=BASE_CURRENCY, pattern=r"^[A-Z]{3}$")


class PropertyItem(_Voce):
    price: Decimal | None = Field(default=None, ge=0)
    purchaseDate: date | None = None
    purchaseAgency: Decimal | None = Field(default=None, ge=0)
    purchaseAgencyVat: Decimal | None = Field(default=None, ge=0, le=100)
    otherPurchaseCosts: Decimal | None = Field(default=None, ge=0)
    purchaseTaxes: Decimal | None = Field(default=None, ge=0)
    depositPaid: Decimal | None = Field(default=None, ge=0)  # gia' uscito dai saldi
    works: Decimal | None = Field(default=None, ge=0)
    worksStart: date | None = None
    worksMonths: int = Field(default=1, ge=1, le=120)
    yearlyCosts: Decimal | None = Field(default=None, ge=0)
    costGrowth: Decimal | None = Field(default=None, gt=-100, le=100)  # assente: come l'inflazione
    appreciation: Decimal | None = Field(default=None, gt=-100, le=100)
    saleDate: date | None = None
    salePrice: Decimal | None = Field(default=None, ge=0)
    saleAgency: Decimal | None = Field(default=None, ge=0, le=50)
    saleAgencyVat: Decimal | None = Field(default=None, ge=0, le=100)
    saleTaxes: Decimal | None = Field(default=None, ge=0)


class DebtItem(_Voce):
    principal: Decimal | None = Field(default=None, gt=0)
    rate: Decimal | None = Field(default=None, ge=0, le=100)
    months: int | None = Field(default=None, ge=1, le=600)
    start: date | None = None


class SettingsItem(_Modello):
    months: int = Field(default=120, ge=1, le=600)
    inflation: Decimal | None = Field(default=None, gt=-100, le=100)
    liquidReturn: Decimal | None = Field(default=None, gt=-100, le=100)
    investedReturn: Decimal | None = Field(default=None, gt=-100, le=100)
    investedCost: Decimal | None = Field(default=None, ge=0, lt=100)
    # Quanto tenere sul conto: sotto si preleva, sopra si investe. Assente: non
    # si investe niente, e si preleva solo quando il conto andrebbe sotto zero.
    cashTarget: Decimal | None = Field(default=None, ge=0)
    liquidityThreshold: Decimal | None = Field(default=None, ge=0)
    # Quanti euro vale un franco. Assente: l'ultimo cambio che Money conosce.
    chfRate: Decimal | None = Field(default=None, gt=0)


class AccountItem(_Modello):
    bucket: Literal["current", "liquid", "invested", "excluded"] | None = None
    balance: Decimal | None = None


class Documento(_Modello):
    settings: SettingsItem = Field(default_factory=SettingsItem)
    accounts: dict[str, AccountItem] = Field(default_factory=dict)
    flows: list[FlowItem] = Field(default_factory=list, max_length=200)
    events: list[EventItem] = Field(default_factory=list, max_length=200)
    properties: list[PropertyItem] = Field(default_factory=list, max_length=20)
    debts: list[DebtItem] = Field(default_factory=list, max_length=20)


class BasePayload(_Modello):
    data: dict[str, Any]


class ScenarioPayload(_Modello):
    name: str = Field(min_length=1, max_length=120)
    data: dict[str, Any] = Field(default_factory=dict)


# --- Base e differenze -----------------------------------------------------

def unisci(base: dict[str, Any], differenze: dict[str, Any]) -> dict[str, Any]:
    """La base con sopra le differenze. Le voci si riconoscono dall'id."""
    unito = {**base, **{k: v for k, v in differenze.items() if k not in base}}
    for chiave in ("settings", "accounts"):
        sopra, sotto = differenze.get(chiave) or {}, base.get(chiave) or {}
        unito[chiave] = {**sotto, **{
            k: {**sotto[k], **v} if isinstance(v, dict) and isinstance(sotto.get(k), dict) else v
            for k, v in sopra.items()}}
    for lista in LISTE:
        voci = {voce.get("id"): voce for voce in base.get(lista) or []}
        for voce in differenze.get(lista) or []:
            voci[voce.get("id")] = {**voci.get(voce.get("id"), {}), **voce}
        unito[lista] = list(voci.values())
    return unito


def _documento(base: dict[str, Any], differenze: dict[str, Any] | None = None) -> Documento:
    """Il documento controllato. Le differenze, se ci sono, si applicano prima."""
    try:
        documento = Documento.model_validate(unisci(base, differenze or {}))
    except (ValidationError, AttributeError, TypeError) as errore:
        raise HTTPException(422, detail="projectionInvalid") from errore
    for lista in LISTE:
        ids = [voce.id for voce in getattr(documento, lista)]
        if len(ids) != len(set(ids)):
            raise HTTPException(422, detail="projectionInvalid")
    return documento


def _base(session: Session) -> ProjectionScenario | None:
    return session.scalar(select(ProjectionScenario).where(ProjectionScenario.is_base.is_(True)))


def _scenari(session: Session) -> list[ProjectionScenario]:
    return list(session.scalars(select(ProjectionScenario).where(ProjectionScenario.is_base.is_(False))
                                .order_by(ProjectionScenario.position, ProjectionScenario.id)).all())


def _dati(riga: ProjectionScenario | None) -> dict[str, Any]:
    return json.loads(riga.data) if riga is not None else {}


# --- Dal documento al motore -----------------------------------------------

def _conti(session: Session) -> list[dict[str, Any]]:
    """I conti di Money da cui partire, con il posto che prendono se nessuno decide."""
    uscita = []
    for conto in accounts(None, session)["items"]:
        if not conto["isActive"] or not conto["countsInNetWorth"]:
            continue
        posto = ("liability" if conto["group"] == "liability" else "invested" if conto["isBroker"]
                 else "current" if conto["group"] == "bank" else "liquid" if conto["isLiquid"] else "invested")
        uscita.append({"name": conto["name"], "currency": conto["currency"], "value": conto["value"], "bucket": posto})
    return uscita


def _frazione(percentuale: Decimal | None) -> Decimal | None:
    return None if percentuale is None else percentuale / CENTO


def _ipotesi(doc: Documento, conti: list[dict[str, Any]], cambio_chf: Decimal | None,
             oggi: date) -> tuple[motore.Ipotesi, list[dict[str, Any]]]:
    """Le ipotesi per il motore, e cio' che resta fuori dal conto."""
    scelte, esclusi = doc.settings, []
    chf = scelte.chfRate or cambio_chf
    cambi = {} if chf is None else {"CHF": chf}
    inflazione = _frazione(scelte.inflation)

    def resta_fuori(cosa: str, nome: str, importo: Decimal | None) -> None:
        esclusi.append({"kind": cosa, "name": nome, "amount": num(importo) if importo is not None else None})

    corrente, altri = ZERO, {"liquid": [], "invested": []}
    for conto in conti:
        scelta = doc.accounts.get(conto["name"], AccountItem())
        saldo = scelta.balance if scelta.balance is not None else D(str(conto["value"]))
        if conto["bucket"] == "liability":
            if saldo:
                resta_fuori("liability", conto["name"], saldo)
            continue
        posto = scelta.bucket or conto["bucket"]
        if posto == "excluded" or not saldo:
            continue
        if posto == "current":
            # I conti di tutti i giorni diventano uno solo: a una proiezione non
            # importa da quale si paga la spesa.
            if conto["currency"] != BASE_CURRENCY and conto["currency"] not in cambi:
                raise motore.DatiMancanti([f"cambi.{conto['currency']}"])
            corrente += saldo * cambi.get(conto["currency"], D(1))
            continue
        altri[posto].append(motore.Conto(
            f"conto:{conto['name']}", "liquidita" if posto == "liquid" else "investimento", saldo,
            _frazione(scelte.liquidReturn if posto == "liquid" else scelte.investedReturn),
            ZERO if posto == "liquid" else _frazione(scelte.investedCost), conto["currency"]))
    investiti = sorted(altri["invested"], key=lambda conto: conto.saldo, reverse=True)

    def vive(voci):
        return [voce for voce in voci if not voce.removed]

    immobili = []
    for casa in vive(doc.properties):
        lavori: tuple[motore.Pagamento, ...] = ()
        if casa.works:
            if casa.worksStart is None:
                resta_fuori("works", casa.name, casa.works)
            else:
                lavori = tuple(motore.Pagamento(motore._add_months(casa.worksStart, n), casa.works / casa.worksMonths)
                               for n in range(casa.worksMonths))
        if casa.purchaseTaxes is None:
            resta_fuori("purchaseTaxes", casa.name, None)
        if casa.saleDate is not None and casa.saleTaxes is None:
            resta_fuori("saleTaxes", casa.name, None)
        immobili.append(motore.Immobile(
            nome=casa.id, prezzo=casa.price, data_acquisto=casa.purchaseDate, agenzia_acquisto=casa.purchaseAgency,
            iva_agenzia_acquisto=_frazione(casa.purchaseAgencyVat), altri_costi_acquisto=casa.otherPurchaseCosts,
            imposte_acquisto=casa.purchaseTaxes or ZERO, costi_annui=casa.yearlyCosts,
            crescita_costi=_frazione(casa.costGrowth) if casa.costGrowth is not None else inflazione,
            rivalutazione_annua=_frazione(casa.appreciation),
            # Datata prima di oggi: il motore sa che dai saldi e' gia' uscita.
            acconti=(motore.Pagamento(date.min, casa.depositPaid),) if casa.depositPaid else (),
            lavori=lavori, data_vendita=casa.saleDate, prezzo_vendita=casa.salePrice,
            agenzia_vendita=_frazione(casa.saleAgency), iva_agenzia_vendita=_frazione(casa.saleAgencyVat),
            imposte_vendita=casa.saleTaxes or ZERO))

    tipi = {"income": "entrata", "expense": "spesa", "tax": "imposta"}
    return motore.Ipotesi(
        data_iniziale=oggi, mesi=scelte.months, inflazione=inflazione,
        conti=(motore.Conto(CORRENTE, "liquidita", corrente, _frazione(scelte.liquidReturn), ZERO),
               *altri["liquid"], *investiti),
        conto_corrente=CORRENTE,
        flussi=tuple(motore.Flusso(
            voce.id, tipi[voce.kind], voce.amount, voce.start or oggi,
            _frazione(voce.growth) if voce.growth is not None else inflazione,
            ogni_mesi=voce.everyMonths, fine=voce.end, valuta=voce.currency) for voce in vive(doc.flows)),
        eventi=tuple(motore.Evento(voce.id, voce.date, voce.amount, voce.currency) for voce in vive(doc.events)),
        immobili=tuple(immobili),
        debiti=tuple(motore.Debito(voce.id, voce.principal, _frazione(voce.rate), voce.months, voce.start)
                     for voce in vive(doc.debts)),
        cambi=cambi, saldo_operativo=scelte.cashTarget or ZERO,
        ordine_prelievi=tuple(conto.id for conto in (*altri["liquid"], *investiti)),
        ordine_versamenti=(investiti[0].id,) if scelte.cashTarget is not None and investiti else (),
        soglia_liquidita=scelte.liquidityThreshold), esclusi


# I nomi dei campi del motore, come li chiama il documento.
CAMPI = {
    "importo": "amount", "data": "date", "prezzo": "price", "data_acquisto": "purchaseDate",
    "agenzia_acquisto": "purchaseAgency", "iva_agenzia_acquisto": "purchaseAgencyVat",
    "altri_costi_acquisto": "otherPurchaseCosts", "costi_annui": "yearlyCosts", "rivalutazione_annua": "appreciation",
    "prezzo_vendita": "salePrice", "agenzia_vendita": "saleAgency", "iva_agenzia_vendita": "saleAgencyVat",
    "capitale": "principal", "tasso_annuo": "rate", "durata_mesi": "months", "inizio": "start"}
SEZIONI = {"flussi": "flows", "eventi": "events", "immobili": "properties", "debiti": "debts"}


def _mancanti(campi: tuple[str, ...], doc: Documento) -> list[dict[str, Any]]:
    """Cosa compilare, con il nome che ha nella pagina. Ogni voce una volta sola."""
    uscita: list[dict[str, Any]] = []

    def aggiungi(campo: str, sezione: str = "settings", nome: str | None = None) -> None:
        voce = {"section": sezione, "name": nome, "field": campo}
        if voce not in uscita:
            uscita.append(voce)

    for percorso in campi:
        testa, campo = percorso.split(".")[0], percorso.rsplit(".", 1)[-1]
        if testa == "cambi":
            aggiungi("chfRate")
        elif testa == "conti":
            # Il conto riceve il tasso dalle impostazioni: e' li' che manca.
            for chiave in ("liquidReturn", "investedReturn", "investedCost"):
                if getattr(doc.settings, chiave) is None:
                    aggiungi(chiave)
        elif testa in SEZIONI and campo in CAMPI:
            identita = percorso.split(".")[1]
            nome = next((voce.name for voce in getattr(doc, SEZIONI[testa]) if voce.id == identita), identita)
            aggiungi(CAMPI[campo], SEZIONI[testa], nome)
        else:
            # L'inflazione fa anche da crescita predefinita: se manca lei, le
            # altre mancanze sono la stessa.
            aggiungi("inflation")
    return uscita


def _calcola(doc: Documento, conti: list[dict[str, Any]], cambio_chf: Decimal | None, oggi: date) -> dict[str, Any]:
    vuoto = {"initial": None, "months": [], "warnings": [], "missing": [], "excluded": [], "error": None}
    try:
        ipotesi, esclusi = _ipotesi(doc, conti, cambio_chf, oggi)
        esito = motore.proietta(ipotesi)
    except motore.DatiMancanti as errore:
        return {**vuoto, "missing": _mancanti(errore.campi, doc)}
    except motore.IpotesiNonValide as errore:
        # Il codice, senza il nome della voce che il motore ci mette dietro.
        return {**vuoto, "error": str(errore).split(":")[0]}
    avvisi = {"liquiditaSottoSoglia": "liquidity", "fondiInsufficienti": "funds"}
    return {
        **vuoto, "initial": num(esito.patrimonio_iniziale), "excluded": esclusi,
        "months": [{"date": riga.fine.isoformat(), "netWorth": num(riga.patrimonio), "netWorthReal": num(riga.patrimonio_reale),
                    "liquid": num(riga.liquidita), "invested": num(riga.investimenti), "property": num(riga.immobili),
                    "debts": num(riga.debiti), "income": num(riga.entrate), "expenses": num(riga.spese),
                    "taxes": num(riga.imposte)} for riga in esito.mesi],
        "warnings": [{"code": avvisi[avviso.codice], "month": avviso.mese.isoformat(), "value": num(avviso.valore)}
                     for avviso in esito.avvisi]}


# --- Rotte -----------------------------------------------------------------

@router.get("/api/projections")
def proiezioni(session: Session = Depends(get_session)) -> dict[str, Any]:
    """La base, gli scenari e i loro risultati, calcolati adesso."""
    oggi, conti, base = date.today(), _conti(session), _dati(_base(session))
    per_euro = _fx_to_base(session, "CHF", oggi)
    chf = (D(1) / D(str(per_euro))).quantize(D("0.0001")) if per_euro else None
    righe = []
    for riga in _scenari(session):
        differenze = _dati(riga)
        doc = _documento(base, differenze)
        vive = [voce for lista in LISTE for voce in getattr(doc, lista) if not voce.removed]
        righe.append({"id": riga.id, "name": riga.name, "data": differenze, "effective": doc.model_dump(mode="json"),
                      "unverified": [voce.name for voce in vive if not voce.verified],
                      "result": _calcola(doc, conti, chf, oggi)})
    return {"today": oggi.isoformat(), "configured": bool(base), "chfRate": num(chf) if chf is not None else None,
            "base": _documento(base).model_dump(mode="json"), "accounts": conti, "scenarios": righe}


@router.get("/api/projections/budget-flows")
def flussi_dal_budget(year: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Il budget di un anno come flussi mensili: una proposta, non si salva niente.

    L'importo e' la media dei dodici mesi: un'assicurazione pagata a marzo
    diventa un dodicesimo al mese, che su dieci anni e' la stessa cosa.
    """
    flussi = []
    for tipo, verso in (("Income", "income"), ("Expenses", "expense")):
        for voce in budget_annual(year, tipo, session, BASE_CURRENCY)["items"]:
            importo = (D(str(voce["plannedTotal"])) / 12).quantize(D("0.01"))
            if importo > 0:
                flussi.append(FlowItem(id=f"budget-{verso}-{voce['categoryId']}", name=voce["categoryLabel"],
                                       kind=verso, amount=importo).model_dump(mode="json"))
    return {"year": year, "flows": flussi}


def _salva(session: Session, riga: ProjectionScenario, dati: dict[str, Any]) -> dict[str, Any]:
    riga.data = json.dumps(dati, ensure_ascii=False)
    session.add(riga)
    session.commit()
    return {"id": riga.id}


@router.put("/api/projections/base")
def salva_base(payload: BasePayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    dati = _documento(payload.data).model_dump(mode="json")
    # Gli scenari si appoggiano alla base: una voce tolta da qui puo' lasciarne
    # uno con una modifica a qualcosa che non esiste piu'.
    for scenario in _scenari(session):
        try:
            _documento(dati, _dati(scenario))
        except HTTPException as errore:
            raise HTTPException(409, detail="projectionBaseInUse") from errore
    return _salva(session, _base(session) or ProjectionScenario(name="", is_base=True, position=0), dati)


@router.post("/api/projections/scenarios", status_code=201)
def crea_scenario(payload: ScenarioPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    _documento(_dati(_base(session)), payload.data)
    ultima = session.scalar(select(func.max(ProjectionScenario.position))) or 0
    return _salva(session, ProjectionScenario(name=payload.name.strip(), is_base=False, position=ultima + 1), payload.data)


def _scenario(session: Session, scenario_id: int) -> ProjectionScenario:
    riga = session.get(ProjectionScenario, scenario_id)
    if riga is None or riga.is_base:
        raise HTTPException(404, detail="projectionNotFound")
    return riga


@router.put("/api/projections/scenarios/{scenario_id}")
def salva_scenario(scenario_id: int, payload: ScenarioPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    riga = _scenario(session, scenario_id)
    _documento(_dati(_base(session)), payload.data)
    riga.name = payload.name.strip()
    return _salva(session, riga, payload.data)


@router.delete("/api/projections/scenarios/{scenario_id}")
def cancella_scenario(scenario_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    session.delete(_scenario(session, scenario_id))
    session.commit()
    return {"deleted": scenario_id}


def register_projection_routes(app) -> None:
    app.include_router(router)
