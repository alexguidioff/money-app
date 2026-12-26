'use client';

import { useMemo } from 'react';
import { Sankey, type SankeyLinkProps, type SankeyNodeProps } from 'recharts';

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ChartContainer, ChartTooltip, type ChartConfig } from '@/components/ui/chart';
import { costruisciFlussi, type NodoFlusso, type RuoloFlusso, type VoceFlusso } from '@/lib/flussi';
import { useI18n } from '@/lib/i18n-context';

// Gli stessi colori che entrate, uscite e risparmi hanno nel resto dell'app.
const COLORE: Record<RuoloFlusso, string> = {
  entrata: 'var(--money-ok)', uscita: 'var(--money-allarme)', risparmio: 'var(--money-risparmio)', totale: 'var(--money-icona)',
};
const LARGHEZZA_NODO = 10;
const corto = (nome: string) => nome.length > 19 ? `${nome.slice(0, 18)}…` : nome;

/* Il diagramma dei flussi del periodo: entrate a sinistra, il totale in mezzo,
   spese e risparmio a destra. Ogni nodo porta il suo nome: il colore dice solo
   se e' denaro che entra, che esce o che resta. */
export function FlowChartCard({ income, expenses, currency }: { income: VoceFlusso[]; expenses: VoceFlusso[]; currency: string }) {
  const { t, formatMoney, formatCompactMoney } = useI18n();
  const flussi = useMemo(() => costruisciFlussi(income, expenses,
    { totale: t('total'), risparmio: t('savings'), daiRisparmi: t('flowFromSavings') }), [income, expenses, t]);
  if (!flussi) return null;

  // L'altezza segue la colonna piu' affollata: ogni nome ha la sua riga.
  const righe = Math.max(flussi.nodes.filter((nodo) => nodo.colonna === 'origine').length,
    flussi.nodes.filter((nodo) => nodo.colonna === 'gruppo').length, flussi.nodes.filter((nodo) => nodo.colonna === 'voce').length);
  const altezza = Math.max(300, righe * 44);

  const disegnaNodo = ({ x, y, width, height, payload }: SankeyNodeProps) => {
    const nodo = payload as unknown as NodoFlusso;
    const aSinistra = nodo.colonna === 'origine';
    return <g>
      <rect x={x} y={y} width={width} height={Math.max(height, 1)} rx={2} fill={COLORE[nodo.ruolo]} />
      <text x={aSinistra ? x - 8 : x + width + 8} y={y + height / 2} dominantBaseline="middle" textAnchor={aSinistra ? 'end' : 'start'}
        className="text-xs" stroke="var(--money-superficie)" strokeWidth={3} strokeLinejoin="round" paintOrder="stroke" style={{ fill: 'var(--money-testo)' }}>
        <title>{nodo.name}</title>
        {corto(nodo.name)}<tspan dx={6} style={{ fill: 'var(--money-testo-tenue)' }}>{formatCompactMoney(nodo.valore, currency)}</tspan>
      </text>
    </g>;
  };
  const disegnaFlusso = ({ sourceX, targetX, sourceY, targetY, sourceControlX, targetControlX, linkWidth, payload }: SankeyLinkProps) => {
    const origine = payload.source as unknown as NodoFlusso;
    const arrivo = payload.target as unknown as NodoFlusso;
    return <path d={`M${sourceX},${sourceY}C${sourceControlX},${sourceY} ${targetControlX},${targetY} ${targetX},${targetY}`} fill="none"
      stroke={COLORE[arrivo.ruolo === 'totale' ? origine.ruolo : arrivo.ruolo]} strokeWidth={Math.max(linkWidth, 1)}
      className="opacity-25 transition-opacity hover:opacity-50" />;
  };

  return (
    <Card className="border-[var(--money-velo)]/6 bg-[var(--money-superficie)] shadow-sm shadow-black/[0.025]">
      <CardHeader className="pb-2"><CardTitle className="text-[17px]">{t('flowTitle')}</CardTitle><p className="mt-1 text-xs text-[var(--money-testo-tenue)]">{t('flowSubtitle')}</p></CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <ChartContainer config={{} satisfies ChartConfig} className="aspect-auto w-full min-w-[760px]" style={{ height: altezza }} role="img" aria-label={t('flowTitle')}>
            <Sankey data={flussi} sort={false} align="left" nodeWidth={LARGHEZZA_NODO} nodePadding={24} linkCurvature={0.5}
              margin={{ top: 12, right: 170, bottom: 12, left: 170 }} node={disegnaNodo} link={disegnaFlusso}>
              <ChartTooltip content={({ active, payload }) => {
                const voce = payload?.[0];
                return active && voce ? <div className="rounded-lg border border-[var(--money-velo)]/10 bg-[var(--money-superficie)] px-2.5 py-1.5 text-xs shadow-lg">
                  <p className="text-[var(--money-testo-muto)]">{String(voce.name ?? '').replace(' - ', ' → ')}</p>
                  <p className="font-medium tabular-nums text-[var(--money-testo)]">{formatMoney(Number(voce.value), currency)}</p>
                </div> : null;
              }} />
            </Sankey>
          </ChartContainer>
        </div>
      </CardContent>
    </Card>
  );
}
