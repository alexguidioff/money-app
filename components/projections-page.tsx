'use client';

import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Pencil, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart';
import { Input } from '@/components/ui/input';
import { TabStrip } from '@/components/ui/tab-strip';
import { messaggioDaErrore, MessaggioUtente, responseError } from '@/lib/download';
import { useI18n } from '@/lib/i18n-context';
import { conDifferenza, conVoce, diversi, senzaDifferenza, type Differenze, type Documento, type Lista, type Voce } from '@/lib/projections';
import type { TranslationKey } from '@/lib/translations';

/**
 * Il patrimonio nei prossimi anni, uno scenario accanto all'altro.
 *
 * Due schede: il confronto, e le ipotesi che lo producono. Le ipotesi sono una
 * base comune piu' le differenze di ogni scenario: la pagina mostra lo scenario
 * intero, ma salva solo quello che cambia. I conti li fa il server, a ogni
 * salvataggio.
 */

type MeseProiezione = { date: string; netWorth: number; netWorthReal: number; liquid: number; invested: number; property: number;
  debts: number; income: number; expenses: number; taxes: number };
type Scenario = {
  id: number; name: string; data: Differenze; effective: Documento; unverified: string[];
  result: {
    initial: number | null; months: MeseProiezione[]; error: string | null;
    warnings: Array<{ code: string; month: string; value: number }>;
    missing: Array<{ section: string; name: string | null; field: string }>;
    excluded: Array<{ kind: string; name: string; amount: number | null }>;
  };
};
export type ProjectionsData = {
  today: string; configured: boolean; chfRate: number | null; base: Documento;
  accounts: Array<{ name: string; currency: string; value: number; bucket: string }>;
  scenarios: Scenario[];
};

// Blu, arancio e verde si distinguono anche per chi confonde rosso e verde; il
// tratteggio diverso li separa anche senza colore.
const LINEE = [
  { light: '#1f6fd0', dark: '#6aa6f0', tratto: undefined },
  { light: '#c2570c', dark: '#f0935a', tratto: '7 4' },
  { light: '#0f8f72', dark: '#4fc3a1', tratto: '2 3' },
  { light: '#5e6c68', dark: '#e9ece9', tratto: '10 3 2 3' },
];
const ANNI = [1, 3, 5, 10];

type Campo = { chiave: string; etichetta: TranslationKey; tipo: 'testo' | 'numero' | 'intero' | 'data' | 'verso' | 'valuta'; vuoto?: TranslationKey };
const INFLAZIONE = 'projLikeInflation' as const;
const IMPOSTAZIONI: Campo[] = [
  { chiave: 'months', etichetta: 'projMonths', tipo: 'intero' },
  { chiave: 'inflation', etichetta: 'projInflation', tipo: 'numero' },
  { chiave: 'liquidReturn', etichetta: 'projLiquidReturn', tipo: 'numero' },
  { chiave: 'investedReturn', etichetta: 'projInvestedReturn', tipo: 'numero' },
  { chiave: 'investedCost', etichetta: 'projInvestedCost', tipo: 'numero' },
  { chiave: 'cashTarget', etichetta: 'projCashTarget', tipo: 'numero', vuoto: 'projCashTargetEmpty' },
  { chiave: 'liquidityThreshold', etichetta: 'projThreshold', tipo: 'numero', vuoto: 'projNoThreshold' },
  { chiave: 'chfRate', etichetta: 'projChfRate', tipo: 'numero' },
];
const SCHEMI: Record<Lista, { titolo: TranslationKey; campi: Campo[]; nuova: Record<string, string | null> }> = {
  flows: { titolo: 'projFlows', nuova: { kind: 'expense', currency: 'EUR', everyMonths: '1' }, campi: [
    { chiave: 'kind', etichetta: 'projKind', tipo: 'verso' },
    { chiave: 'amount', etichetta: 'projAmount', tipo: 'numero' },
    { chiave: 'currency', etichetta: 'currency', tipo: 'valuta' },
    { chiave: 'everyMonths', etichetta: 'projEveryMonths', tipo: 'intero' },
    { chiave: 'start', etichetta: 'projStart', tipo: 'data', vuoto: 'projFromNow' },
    { chiave: 'end', etichetta: 'projEnd', tipo: 'data', vuoto: 'projNoEnd' },
    { chiave: 'growth', etichetta: 'projGrowth', tipo: 'numero', vuoto: INFLAZIONE }] },
  events: { titolo: 'projEvents', nuova: { currency: 'EUR' }, campi: [
    { chiave: 'date', etichetta: 'projDate', tipo: 'data' },
    { chiave: 'amount', etichetta: 'projSignedAmount', tipo: 'numero' },
    { chiave: 'currency', etichetta: 'currency', tipo: 'valuta' }] },
  properties: { titolo: 'projProperties', nuova: { worksMonths: '1' }, campi: [
    { chiave: 'price', etichetta: 'projPrice', tipo: 'numero' },
    { chiave: 'purchaseDate', etichetta: 'projPurchaseDate', tipo: 'data' },
    { chiave: 'depositPaid', etichetta: 'projDepositPaid', tipo: 'numero', vuoto: 'projNone' },
    { chiave: 'purchaseAgency', etichetta: 'projPurchaseAgency', tipo: 'numero' },
    { chiave: 'purchaseAgencyVat', etichetta: 'projPurchaseAgencyVat', tipo: 'numero' },
    { chiave: 'otherPurchaseCosts', etichetta: 'projOtherCosts', tipo: 'numero' },
    { chiave: 'purchaseTaxes', etichetta: 'projPurchaseTaxes', tipo: 'numero', vuoto: 'projNotIncluded' },
    { chiave: 'works', etichetta: 'projWorks', tipo: 'numero', vuoto: 'projNone' },
    { chiave: 'worksStart', etichetta: 'projWorksStart', tipo: 'data', vuoto: 'projNotIncluded' },
    { chiave: 'worksMonths', etichetta: 'projWorksMonths', tipo: 'intero' },
    { chiave: 'yearlyCosts', etichetta: 'projYearlyCosts', tipo: 'numero' },
    { chiave: 'costGrowth', etichetta: 'projCostGrowth', tipo: 'numero', vuoto: INFLAZIONE },
    { chiave: 'appreciation', etichetta: 'projAppreciation', tipo: 'numero' },
    { chiave: 'saleDate', etichetta: 'projSaleDate', tipo: 'data', vuoto: 'projNotSold' },
    { chiave: 'salePrice', etichetta: 'projSalePrice', tipo: 'numero' },
    { chiave: 'saleAgency', etichetta: 'projSaleAgency', tipo: 'numero' },
    { chiave: 'saleAgencyVat', etichetta: 'projSaleAgencyVat', tipo: 'numero' },
    { chiave: 'saleTaxes', etichetta: 'projSaleTaxes', tipo: 'numero', vuoto: 'projNotIncluded' }] },
  debts: { titolo: 'projDebts', nuova: {}, campi: [
    { chiave: 'principal', etichetta: 'projPrincipal', tipo: 'numero' },
    { chiave: 'rate', etichetta: 'projRate', tipo: 'numero' },
    { chiave: 'months', etichetta: 'projDebtMonths', tipo: 'intero' },
    { chiave: 'start', etichetta: 'projStart', tipo: 'data' }] },
};
const LISTE = Object.keys(SCHEMI) as Lista[];
// Con quale nome si chiede un campo che manca.
const ETICHETTE = Object.fromEntries([['settings', IMPOSTAZIONI] as const, ...LISTE.map((lista) => [lista, SCHEMI[lista].campi] as const)]
  .flatMap(([sezione, campi]) => campi.map((campo) => [`${sezione}.${campo.chiave}`, campo.etichetta]))) as Record<string, TranslationKey>;
const ESCLUSI: Record<string, TranslationKey> = {
  purchaseTaxes: 'projExcludedPurchaseTaxes', saleTaxes: 'projExcludedSaleTaxes', works: 'projExcludedWorks', liability: 'projExcludedLiability' };
const AVVISI: Record<string, TranslationKey> = { liquidity: 'projWarnLiquidity', funds: 'projWarnFunds' };
const POSTI: Array<[string, TranslationKey]> = [
  ['current', 'projBucketCurrent'], ['liquid', 'projBucketLiquid'], ['invested', 'projBucketInvested'], ['excluded', 'projBucketExcluded']];

const CARTA = 'border-[var(--money-velo)]/6 bg-[var(--money-superficie)] shadow-sm shadow-black/[0.025]';
const ETICHETTA = 'block space-y-1.5 text-xs font-medium text-[var(--money-testo-muto)]';
const TENDINA = 'h-10 w-full rounded-lg border border-input bg-[var(--money-superficie)] px-2.5 text-sm outline-none focus:border-ring';
const PRIMARIO = 'bg-[var(--money-primary)] text-white hover:bg-[var(--money-primary-hover)]';

export function ProjectionsPage({ apiUrl }: { apiUrl: string }) {
  const { t } = useI18n();
  const [dati, setDati] = useState<ProjectionsData | null>(null);
  const [errore, setErrore] = useState('');
  const [occupato, setOccupato] = useState(false);
  const [scheda, setScheda] = useState<'confronto' | 'ipotesi'>('confronto');

  const carica = useCallback(async (signal?: AbortSignal) => {
    const risposta = await fetch(`${apiUrl}/api/projections`, { signal });
    if (!risposta.ok) throw new MessaggioUtente(await responseError(risposta, t, 'projLoadError'));
    setDati(await risposta.json() as ProjectionsData);
  }, [apiUrl, t]);

  useEffect(() => {
    const controller = new AbortController();
    carica(controller.signal).catch((motivo: unknown) => {
      if (!controller.signal.aborted) setErrore(messaggioDaErrore(motivo, 'projLoadError', t));
    });
    return () => controller.abort();
  }, [carica, t]);

  /* Salva e rilegge tutto: un cambio nella base sposta ogni scenario. Dice se
     e' riuscito, perche' un modulo rifiutato deve restare aperto com'era. */
  const scrivi = async (metodo: 'POST' | 'PUT' | 'DELETE', percorso: string, corpo?: unknown): Promise<boolean> => {
    setOccupato(true); setErrore('');
    try {
      const risposta = await fetch(`${apiUrl}/api/projections/${percorso}`, { method: metodo,
        headers: { 'Content-Type': 'application/json' }, body: corpo === undefined ? undefined : JSON.stringify(corpo) });
      if (!risposta.ok) throw new MessaggioUtente(await responseError(risposta, t, 'projSaveError'));
      await carica();
      return true;
    } catch (motivo) {
      setErrore(messaggioDaErrore(motivo, 'projSaveError', t));
      return false;
    } finally {
      setOccupato(false);
    }
  };

  return <div className="space-y-5">
    <div className="flex"><TabStrip label={t('projSection')} value={scheda} onChange={setScheda}
      options={[['confronto', t('projTabCompare')], ['ipotesi', t('projTabAssumptions')]] as const} /></div>
    {errore && <p role="alert" className="rounded-xl border border-[var(--money-allarme-bordo)] bg-[var(--money-allarme-tenue)] px-4 py-2 text-sm text-[var(--money-allarme)]">{errore}</p>}
    {!dati ? !errore && <p className="py-12 text-center text-sm text-[var(--money-testo-tenue)]">{t('loading')}</p>
      : scheda === 'confronto' ? <Confronto dati={dati} onIpotesi={() => setScheda('ipotesi')} />
        : <Ipotesi dati={dati} occupato={occupato} scrivi={scrivi} apiUrl={apiUrl} onErrore={setErrore} />}
  </div>;
}

function Confronto({ dati, onIpotesi }: { dati: ProjectionsData; onIpotesi: () => void }) {
  const { t, formatEuro, formatCompactEuro, formatDate } = useI18n();
  const [reale, setReale] = useState<'nominale' | 'reale'>('nominale');
  const chiave = reale === 'reale' ? 'netWorthReal' : 'netWorth';
  const pronti = dati.scenarios.map((scenario, indice) => ({ scenario, linea: LINEE[indice % LINEE.length] }))
    .filter(({ scenario }) => scenario.result.months.length);
  const righe = useMemo(() => {
    const perData = new Map<string, Record<string, string | number>>();
    for (const { result, id } of dati.scenarios) for (const mese of result.months) {
      perData.set(mese.date, { ...perData.get(mese.date), date: mese.date, [`s${id}`]: mese[chiave] });
    }
    return [...perData.values()].sort((a, b) => String(a.date).localeCompare(String(b.date)));
  }, [dati.scenarios, chiave]);
  const mese = (giorno: string) => formatDate(`${giorno}T12:00:00`, { month: 'long', year: 'numeric' });

  if (!dati.scenarios.length) return <Card className={CARTA}><CardContent className="flex flex-col items-center gap-4 py-12 text-center">
    <p className="max-w-md text-sm text-[var(--money-testo-tenue)]">{t('projEmpty')}</p>
    <Button onClick={onIpotesi} className={PRIMARIO}>{t('projTabAssumptions')}</Button></CardContent></Card>;

  const config = Object.fromEntries(pronti.map(({ scenario, linea }) =>
    [`s${scenario.id}`, { label: scenario.name, theme: { light: linea.light, dark: linea.dark } }])) satisfies ChartConfig;
  const anni = ANNI.filter((anno) => pronti.some(({ scenario }) => scenario.result.months.length >= anno * 12));
  const riferimento = pronti[0]?.scenario;

  return <div className="space-y-5">
    {pronti.length > 0 && <Card className={CARTA}>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div><CardTitle className="text-[17px]">{t('projChartTitle')}</CardTitle><p className="mt-1 text-xs text-[var(--money-testo-tenue)]">{t(reale === 'reale' ? 'projChartReal' : 'projChartNominal')}</p></div>
        <TabStrip variant="pillole" label={t('projValues')} value={reale} onChange={setReale}
          options={[['nominale', t('projNominal')], ['reale', t('projReal')]] as const} />
      </CardHeader>
      <CardContent>
        <ul className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-xs">{pronti.map(({ scenario, linea }) => <li key={scenario.id} className="flex items-center gap-2">
          <svg aria-hidden width="26" height="6" className="text-[var(--c)] dark:text-[var(--n)]" style={{ '--c': linea.light, '--n': linea.dark } as React.CSSProperties}><line x1="0" y1="3" x2="26" y2="3" stroke="currentColor" strokeWidth="2.5" strokeDasharray={linea.tratto} /></svg>{scenario.name}</li>)}</ul>
        <ChartContainer config={config} className="aspect-auto h-[340px] w-full">
          <LineChart data={righe} accessibilityLayer margin={{ top: 8, right: 16, bottom: 4, left: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 5" />
            <XAxis dataKey="date" tickLine={false} axisLine={false} ticks={righe.map((riga) => String(riga.date)).filter((data) => data.slice(5, 7) === '12')}
              tickFormatter={(data) => String(data).slice(0, 4)} minTickGap={16} />
            <YAxis width={72} tickLine={false} axisLine={false} tickFormatter={(valore) => formatCompactEuro(Number(valore))} domain={['auto', 'auto']} />
            <ChartTooltip content={<ChartTooltipContent labelFormatter={(data) => mese(String(data))} formatter={(valore, nome) => <span className="flex w-full justify-between gap-4"><span>{config[String(nome)]?.label}</span><span className="font-medium tabular-nums">{formatEuro(Number(valore))}</span></span>} />} />
            {pronti.map(({ scenario, linea }) => <Line key={scenario.id} dataKey={`s${scenario.id}`} type="linear" stroke={`var(--color-s${scenario.id})`}
              strokeWidth={2.25} strokeDasharray={linea.tratto} dot={false} isAnimationActive={false} />)}
          </LineChart>
        </ChartContainer>
      </CardContent>
    </Card>}

    {riferimento && anni.length > 0 && <Card className={CARTA}>
      <CardHeader><CardTitle className="text-[17px]">{t('projDifferenceTitle')}</CardTitle><p className="mt-1 text-xs text-[var(--money-testo-tenue)]">{t('projDifferenceSubtitle', { name: riferimento.name })}</p></CardHeader>
      <CardContent className="overflow-x-auto"><table className="w-full min-w-[560px] text-sm">
        <thead className="text-xs text-[var(--money-testo-tenue)]"><tr><th className="py-2 text-left font-medium">{t('projScenario')}</th>{anni.map((anno) => <th key={anno} className="py-2 pl-4 text-right font-medium">{t(anno === 1 ? 'projAfterYear' : 'projAfterYears', { count: anno })}</th>)}</tr></thead>
        <tbody className="divide-y divide-[var(--money-velo)]/5">{pronti.map(({ scenario }) => <tr key={scenario.id}><th scope="row" className="py-2.5 text-left font-medium">{scenario.name}</th>
          {anni.map((anno) => {
            const qui = scenario.result.months[anno * 12 - 1]?.[chiave];
            const la = riferimento.result.months[anno * 12 - 1]?.[chiave];
            const scarto = qui !== undefined && la !== undefined ? qui - la : null;
            return <td key={anno} className="py-2.5 pl-4 text-right tabular-nums">{qui === undefined ? '—' : formatEuro(qui)}
              {scenario !== riferimento && scarto !== null && <span className={`block text-xs ${scarto < 0 ? 'text-[var(--money-allarme)]' : 'text-[var(--money-ok)]'}`}>{scarto < 0 ? '−' : '+'}{formatEuro(Math.abs(scarto))}</span>}</td>;
          })}</tr>)}</tbody>
      </table></CardContent>
    </Card>}

    <div className="grid items-start gap-5 xl:grid-cols-2">{dati.scenarios.map((scenario) => {
      const { result } = scenario;
      const minimo = result.months.reduce<MeseProiezione | null>((basso, riga) => !basso || riga.liquid < basso.liquid ? riga : basso, null);
      return <Card key={scenario.id} className={CARTA}>
        <CardHeader className="pb-2"><CardTitle className="text-[17px]">{scenario.name}</CardTitle></CardHeader>
        <CardContent className="space-y-3 text-sm">
          {result.missing.length > 0 && <div><p className="font-medium text-[var(--money-attenzione)]">{t('projMissing')}</p>
            <ul className="mt-1 list-disc pl-5 text-[var(--money-testo-tenue)]">{result.missing.map((voce) => <li key={`${voce.name}-${voce.field}`}>{voce.name ? `${voce.name}: ` : ''}{t(ETICHETTE[`${voce.section}.${voce.field}`])}</li>)}</ul></div>}
          {result.error && <p className="text-[var(--money-allarme)]">{t('projInvalid')}</p>}
          {minimo && <dl className="grid grid-cols-2 gap-3">
            <div><dt className="text-xs text-[var(--money-testo-tenue)]">{t('projToday')}</dt><dd className="font-semibold tabular-nums">{formatEuro(result.initial ?? 0)}</dd></div>
            <div><dt className="text-xs text-[var(--money-testo-tenue)]">{t('projLowestLiquidity', { month: mese(minimo.date) })}</dt><dd className={`font-semibold tabular-nums ${minimo.liquid < 0 ? 'text-[var(--money-allarme)]' : ''}`}>{formatEuro(minimo.liquid)}</dd></div>
          </dl>}
          {result.warnings.map((avviso) => <p key={avviso.code} className="rounded-lg bg-[var(--money-allarme-tenue)] px-3 py-2 text-[var(--money-allarme)]">{t(AVVISI[avviso.code], { month: mese(avviso.month), amount: formatEuro(avviso.value) })}</p>)}
          {result.excluded.length > 0 && <div className="rounded-lg bg-[var(--money-attenzione-tenue)] px-3 py-2 text-[var(--money-attenzione)]"><p className="font-medium">{t('projExcluded')}</p>
            <ul className="mt-1 list-disc pl-5">{result.excluded.map((voce) => <li key={`${voce.kind}-${voce.name}`}>{t(ESCLUSI[voce.kind], { name: voce.name })}{voce.amount !== null ? `: ${formatEuro(voce.amount)}` : ''}</li>)}</ul></div>}
          {scenario.unverified.length > 0 && <p className="text-[var(--money-testo-tenue)]">{t('projUnverifiedList', { names: scenario.unverified.join(', ') })}</p>}
        </CardContent>
      </Card>;
    })}</div>
    <p className="text-xs text-[var(--money-testo-tenue)]">{t('projDisclaimer')}</p>
  </div>;
}

type Scrivi = (metodo: 'POST' | 'PUT' | 'DELETE', percorso: string, corpo?: unknown) => Promise<boolean>;

function Ipotesi({ dati, occupato, scrivi, apiUrl, onErrore }: { dati: ProjectionsData; occupato: boolean; scrivi: Scrivi; apiUrl: string; onErrore: (testo: string) => void }) {
  const { t, formatMoney } = useI18n();
  const [scelto, setScelto] = useState<number>(0);
  const [aperta, setAperta] = useState<string | null>(null);
  // Uno scenario appena cancellato non c'e' piu': si torna alla base.
  const scenario = dati.scenarios.find((voce) => voce.id === scelto) ?? null;
  const documento = scenario?.effective ?? dati.base;

  const salva = (base: Documento, differenze: Differenze) => scenario
    ? scrivi('PUT', `scenarios/${scenario.id}`, { name: scenario.name, data: differenze })
    : scrivi('PUT', 'base', { data: base });
  const salvaVoce = async (lista: Lista, voce: Voce) => {
    if (await salva(conVoce(dati.base, lista, voce), conDifferenza(scenario?.data ?? {}, dati.base, lista, voce))) setAperta(null);
  };
  const togli = (lista: Lista, voce: Voce) => {
    const ereditata = scenario && dati.base[lista].some((altra) => altra.id === voce.id);
    if (!ereditata && !window.confirm(t('projDeleteConfirm', { name: voce.name }))) return;
    void salva({ ...dati.base, [lista]: dati.base[lista].filter((altra) => altra.id !== voce.id) },
      ereditata ? conDifferenza(scenario.data, dati.base, lista, { ...voce, removed: true }) : senzaDifferenza(scenario?.data ?? {}, lista, voce.id));
  };
  const nuovoScenario = async () => {
    const nome = window.prompt(t('projScenarioName'))?.trim();
    if (nome) await scrivi('POST', 'scenarios', { name: nome, data: {} });
  };
  const rinomina = () => {
    const nome = scenario && window.prompt(t('projScenarioName'), scenario.name)?.trim();
    if (nome) void scrivi('PUT', `scenarios/${scenario.id}`, { name: nome, data: scenario.data });
  };
  const daBudget = async () => {
    const anno = Number(dati.today.slice(0, 4));
    try {
      const risposta = await fetch(`${apiUrl}/api/projections/budget-flows?year=${anno}`);
      if (!risposta.ok) throw new MessaggioUtente(await responseError(risposta, t, 'projLoadError'));
      const { flows } = await risposta.json() as { flows: Voce[] };
      // Solo quelli che mancano: una voce gia' corretta a mano resta com'e'.
      const nuovi = flows.filter((voce) => !dati.base.flows.some((altra) => altra.id === voce.id));
      await scrivi('PUT', 'base', { data: { ...dati.base, flows: [...dati.base.flows, ...nuovi] } });
    } catch (motivo) {
      onErrore(messaggioDaErrore(motivo, 'projLoadError', t));
    }
  };

  return <div className="space-y-5">
    <div className="flex flex-wrap items-center gap-2">
      <TabStrip variant="barra" label={t('projScenario')} value={scenario?.id ?? 0} onChange={(id) => { setScelto(id); setAperta(null); }}
        options={[[0, t('projBase')] as const, ...dati.scenarios.map((voce) => [voce.id, voce.name] as const)]} />
      <Button variant="outline" disabled={occupato} onClick={() => void nuovoScenario()}><Plus className="size-4" />{t('projNewScenario')}</Button>
      {scenario && <><Button variant="outline" disabled={occupato} onClick={rinomina}><Pencil className="size-4" />{t('projRename')}</Button>
        <Button variant="outline" disabled={occupato} className="text-[var(--money-allarme)]" onClick={() => { if (window.confirm(t('projDeleteConfirm', { name: scenario.name }))) void scrivi('DELETE', `scenarios/${scenario.id}`); }}><Trash2 className="size-4" />{t('delete')}</Button></>}
    </div>
    <p className="text-xs text-[var(--money-testo-tenue)]">{t(scenario ? 'projScenarioHint' : 'projBaseHint')}</p>

    <ImpostazioniForm key={`${scenario?.id ?? 0}-${JSON.stringify(documento.settings)}`} documento={documento} base={scenario ? dati.base : null} chf={dati.chfRate} occupato={occupato}
      onSave={(settings) => void salva({ ...dati.base, settings }, { ...scenario?.data, settings: diversi(dati.base.settings, settings) as Documento['settings'] })} />

    {LISTE.map((lista) => <Card key={lista} className={CARTA}>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3"><CardTitle className="text-[17px]">{t(SCHEMI[lista].titolo)}</CardTitle>
        <div className="flex flex-wrap gap-2">{lista === 'flows' && !scenario && <Button size="sm" variant="outline" disabled={occupato} onClick={() => void daBudget()}>{t('projFromBudget', { year: dati.today.slice(0, 4) })}</Button>}
          <Button size="sm" variant="outline" disabled={occupato} onClick={() => setAperta(`${lista}:`)}><Plus className="size-4" />{t('projAdd')}</Button></div></CardHeader>
      <CardContent className="space-y-3">
        {aperta === `${lista}:` && <VoceForm lista={lista} occupato={occupato} onCancel={() => setAperta(null)} onSave={(voce) => void salvaVoce(lista, voce)}
          voce={{ id: `v${Date.now().toString(36)}`, name: '', removed: false, verified: true, ...SCHEMI[lista].nuova } as Voce} />}
        {!documento[lista].length && aperta !== `${lista}:` && <p className="text-sm text-[var(--money-testo-tenue)]">{t('projNothing')}</p>}
        <ul className="divide-y divide-[var(--money-velo)]/5">{documento[lista].map((voce) => {
          const inBase = dati.base[lista].some((altra) => altra.id === voce.id);
          const cambiata = Boolean(scenario?.data[lista]?.some((altra) => altra.id === voce.id));
          const stato = !scenario ? null : !inBase ? 'projOnlyHere' : voce.removed ? 'projRemovedHere' : cambiata ? 'projChangedHere' : null;
          if (aperta === `${lista}:${voce.id}`) return <li key={voce.id} className="py-3"><VoceForm lista={lista} voce={voce} occupato={occupato} onCancel={() => setAperta(null)} onSave={(nuova) => void salvaVoce(lista, nuova)} /></li>;
          return <li key={voce.id} className="flex flex-wrap items-center gap-2 py-2.5">
            <div className={`min-w-0 flex-1 ${voce.removed ? 'opacity-55' : ''}`}><p className={`truncate text-sm font-medium ${voce.removed ? 'line-through' : ''}`}>{voce.name}</p>
              <p className="text-xs text-[var(--money-testo-tenue)]"><Riassunto lista={lista} voce={voce} />{stato && <span className="ml-2 rounded-full bg-[var(--money-superficie-hover)] px-2 py-0.5">{t(stato)}</span>}{!voce.verified && <span className="ml-2 rounded-full bg-[var(--money-attenzione-tenue)] px-2 py-0.5 text-[var(--money-attenzione)]">{t('projUnverified')}</span>}</p></div>
            {cambiata && inBase && <Button size="icon" variant="ghost" disabled={occupato} title={t('projRestore')} aria-label={`${t('projRestore')} ${voce.name}`} onClick={() => void salva(dati.base, senzaDifferenza(scenario!.data, lista, voce.id))}><RotateCcw className="size-4" /></Button>}
            {!voce.removed && <><Button size="icon" variant="ghost" disabled={occupato} title={t('edit')} aria-label={`${t('edit')} ${voce.name}`} onClick={() => setAperta(`${lista}:${voce.id}`)}><Pencil className="size-4" /></Button>
              <Button size="icon" variant="ghost" disabled={occupato} title={t('delete')} aria-label={`${t('delete')} ${voce.name}`} onClick={() => togli(lista, voce)}><Trash2 className="size-4" /></Button></>}
          </li>;
        })}</ul>
      </CardContent>
    </Card>)}

    {!scenario && <Card className={CARTA}><CardHeader><CardTitle className="text-[17px]">{t('projAccounts')}</CardTitle><p className="mt-1 text-xs text-[var(--money-testo-tenue)]">{t('projAccountsHint')}</p></CardHeader>
      <CardContent className="overflow-x-auto"><table className="w-full min-w-[560px] text-sm"><thead className="text-xs text-[var(--money-testo-tenue)]"><tr><th className="py-2 text-left font-medium">{t('fieldAccount')}</th><th className="py-2 text-right font-medium">{t('projInMoney')}</th><th className="py-2 pl-4 text-left font-medium">{t('projCountAs')}</th><th className="py-2 pl-4 text-left font-medium">{t('projOtherBalance')}</th></tr></thead>
        <tbody className="divide-y divide-[var(--money-velo)]/5">{dati.accounts.filter((conto) => conto.value !== 0 || dati.base.accounts[conto.name]).map((conto) => {
          const scelta = dati.base.accounts[conto.name] ?? { bucket: null, balance: null };
          const cambia = (campi: Partial<typeof scelta>) => void salva({ ...dati.base, accounts: { ...dati.base.accounts, [conto.name]: { ...scelta, ...campi } } }, {});
          return <tr key={conto.name}><th scope="row" className="py-2 text-left font-medium">{conto.name}</th><td className="py-2 text-right tabular-nums">{formatMoney(conto.value, conto.currency)}</td>
            <td className="py-2 pl-4">{conto.bucket === 'liability' ? t('projBucketLiability') : <select aria-label={`${t('projCountAs')}: ${conto.name}`} disabled={occupato} value={scelta.bucket ?? conto.bucket} onChange={(event) => cambia({ bucket: event.target.value })} className={TENDINA}>{POSTI.map(([posto, etichetta]) => <option key={posto} value={posto}>{t(etichetta)}</option>)}</select>}</td>
            <td className="py-2 pl-4"><Input key={scelta.balance ?? ''} aria-label={`${t('projOtherBalance')}: ${conto.name}`} type="number" step="any" disabled={occupato} defaultValue={scelta.balance ?? ''} onBlur={(event) => { const nuovo = event.target.value || null; if (nuovo !== scelta.balance) cambia({ balance: nuovo }); }} className="h-10 bg-[var(--money-superficie)]" /></td></tr>;
        })}</tbody></table></CardContent></Card>}
  </div>;
}

/* La riga sotto il nome: quanto, ogni quanto, da quando. */
function Riassunto({ lista, voce }: { lista: Lista; voce: Voce }) {
  const { t, formatMoney, formatDate } = useI18n();
  const soldi = (valore: unknown) => valore === null || valore === undefined ? t('projToFill') : formatMoney(Number(valore), String(voce.currency ?? 'EUR'));
  const giorno = (valore: unknown) => valore ? formatDate(`${String(valore)}T12:00:00`) : t('projToFill');
  if (lista === 'flows') return <>{t(voce.kind === 'income' ? 'projKindIncome' : voce.kind === 'tax' ? 'projKindTax' : 'projKindExpense')} · {soldi(voce.amount)} · {Number(voce.everyMonths) === 1 ? t('projMonthly') : t('projEvery', { count: Number(voce.everyMonths) })}{voce.start ? ` · ${t('projFrom', { date: giorno(voce.start) })}` : ''}{voce.end ? ` · ${t('projUntil', { date: giorno(voce.end) })}` : ''}</>;
  if (lista === 'events') return <>{soldi(voce.amount)} · {giorno(voce.date)}</>;
  if (lista === 'properties') return <>{soldi(voce.price)} · {giorno(voce.purchaseDate)}{voce.saleDate ? ` → ${soldi(voce.salePrice)} · ${giorno(voce.saleDate)}` : ''}</>;
  return <>{soldi(voce.principal)} · {voce.rate ?? t('projToFill')}%</>;
}

function CampoInput({ campo, valore, onChange, suggerimento }: { campo: Campo; valore: string; onChange: (valore: string) => void; suggerimento?: string }) {
  const { t } = useI18n();
  const nota = suggerimento ?? (campo.vuoto ? t(campo.vuoto) : campo.tipo === 'numero' || campo.tipo === 'data' ? t('projToFill') : undefined);
  const comune = { value: valore, onChange: (event: { target: { value: string } }) => onChange(event.target.value) };
  // La nota sta fuori dal `<label>`, o finirebbe nel nome del campo.
  return <div className="space-y-1.5"><label className={ETICHETTA}>{t(campo.etichetta)}
    {campo.tipo === 'verso' ? <select {...comune} className={TENDINA}><option value="income">{t('projKindIncome')}</option><option value="expense">{t('projKindExpense')}</option><option value="tax">{t('projKindTax')}</option></select>
      : campo.tipo === 'valuta' ? <select {...comune} className={TENDINA}><option>EUR</option><option>CHF</option></select>
        : <Input {...comune} type={campo.tipo === 'data' ? 'date' : campo.tipo === 'testo' ? 'text' : 'number'} step={campo.tipo === 'numero' ? 'any' : campo.tipo === 'intero' ? 1 : undefined}
          min={campo.tipo === 'intero' ? 1 : undefined} required={campo.tipo === 'intero' || campo.tipo === 'testo'} className="h-10 bg-[var(--money-superficie)]" />}
  </label>{!valore && nota && <span className="block text-[11px] leading-4 text-[var(--money-testo-tenue)]">{nota}</span>}</div>;
}

const testo = (valore: unknown) => valore === null || valore === undefined ? '' : String(valore);

function VoceForm({ lista, voce, occupato, onSave, onCancel }: { lista: Lista; voce: Voce; occupato: boolean; onSave: (voce: Voce) => void; onCancel: () => void }) {
  const { t } = useI18n();
  const campi = SCHEMI[lista].campi;
  const [bozza, setBozza] = useState<Record<string, string>>(() => Object.fromEntries(['name', ...campi.map((campo) => campo.chiave)].map((chiave) => [chiave, testo(voce[chiave])])));
  const [daVerificare, setDaVerificare] = useState(!voce.verified);
  const invia = (event: FormEvent) => {
    event.preventDefault();
    // Vuoto e' `null`, da compilare: uno zero lo scrive solo chi lo intende.
    onSave({ ...voce, ...Object.fromEntries(Object.entries(bozza).map(([chiave, valore]) => [chiave, valore.trim() === '' ? null : valore.trim()])), removed: false, verified: !daVerificare } as Voce);
  };
  return <form onSubmit={invia} className="space-y-4 rounded-xl border border-[var(--money-velo)]/6 bg-[var(--money-superficie-tenue)] p-4">
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <CampoInput campo={{ chiave: 'name', etichetta: 'projName', tipo: 'testo' }} valore={bozza.name} onChange={(valore) => setBozza({ ...bozza, name: valore })} />
      {campi.map((campo) => <CampoInput key={campo.chiave} campo={campo} valore={bozza[campo.chiave]} onChange={(valore) => setBozza({ ...bozza, [campo.chiave]: valore })} />)}
    </div>
    <label className="flex items-center gap-2 text-sm text-[var(--money-testo-muto)]"><input type="checkbox" checked={daVerificare} onChange={(event) => setDaVerificare(event.target.checked)} className="size-4 accent-[var(--money-primary)]" />{t('projUnverifiedCheck')}</label>
    <div className="flex justify-end gap-2"><Button type="button" variant="outline" disabled={occupato} onClick={onCancel}>{t('cancel')}</Button><Button type="submit" disabled={occupato} className={PRIMARIO}>{t('projSave')}</Button></div>
  </form>;
}

function ImpostazioniForm({ documento, base, chf, occupato, onSave }: { documento: Documento; base: Documento | null; chf: number | null; occupato: boolean; onSave: (valori: Documento['settings']) => void }) {
  const { t, formatNumber } = useI18n();
  const [bozza, setBozza] = useState<Record<string, string>>(() => Object.fromEntries(IMPOSTAZIONI.map((campo) => [campo.chiave, testo(documento.settings[campo.chiave])])));
  return <Card className={CARTA}><CardHeader><CardTitle className="text-[17px]">{t('projSettings')}</CardTitle></CardHeader><CardContent>
    <form onSubmit={(event) => { event.preventDefault(); onSave(Object.fromEntries(Object.entries(bozza).map(([chiave, valore]) => [chiave, valore.trim() === '' ? null : valore.trim()]))); }} className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{IMPOSTAZIONI.map((campo) => <div key={campo.chiave}>
        <CampoInput campo={campo} valore={bozza[campo.chiave]} onChange={(valore) => setBozza({ ...bozza, [campo.chiave]: valore })}
          suggerimento={campo.chiave === 'chfRate' && chf !== null ? t('projChfFromMoney', { rate: formatNumber(chf, { maximumFractionDigits: 4 }) }) : undefined} />
        {base && Object.keys(diversi({ v: base.settings[campo.chiave] }, { v: bozza[campo.chiave] })).length > 0 && <span className="mt-1 block text-[11px] text-[var(--money-attenzione)]">{t('projChangedHere')}</span>}
      </div>)}</div>
      <div className="flex justify-end"><Button type="submit" disabled={occupato} className={PRIMARIO}>{t('projSave')}</Button></div>
    </form></CardContent></Card>;
}
