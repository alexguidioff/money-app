'use client';

/**
 * La striscia che sceglie una cosa fra poche: le schede di una sezione, o le
 * pillole di un intervallo.
 *
 * Erano dieci controlli diversi per la stessa scelta - quattro contenitori,
 * tre modi di segnare la voce accesa - e in tre non si capiva nemmeno quale
 * fosse accesa: il colore lo diceva a chi guarda, non a chi legge lo schermo.
 * Qui la forma e' una sola per famiglia, e la voce accesa e' detta due volte:
 * `aria-pressed` per chi legge, il colore per chi guarda.
 *
 * `label` non e' facoltativo: un gruppo di pulsanti senza nome e' un gruppo di
 * pulsanti che non si sa cosa sceglie.
 *
 * Le due famiglie sono due perche' le due scelte sono diverse: le schede
 * cambiano quello che si vede sotto (e stanno da sole, larghe), le pillole
 * scelgono un parametro dentro una card (e stanno strette accanto a un'altra
 * scritta). Non sono una striscia sola con cinque misure.
 *
 * `barra` sono le pillole messe nella barra di una pagina, accanto a schede,
 * tendine e pulsanti: stesso aspetto, ma alte 40px come tutto il resto.
 */
export function TabStrip<T extends string | number>({ id, label, value, options, onChange, variant = 'schede' }: {
  id?: string;
  label: string;
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (value: T) => void;
  variant?: 'schede' | 'pillole' | 'barra';
}) {
  const schede = variant === 'schede';
  const barra = variant === 'barra';
  return (
    <div id={id} role="group" aria-label={label}
      className={schede
        ? 'flex min-h-10 flex-wrap gap-1 rounded-xl border border-[var(--money-velo)]/6 bg-[var(--money-superficie)] p-1 shadow-sm'
        : `flex gap-1 border border-[var(--money-velo)]/6 bg-[var(--money-superficie-hover)] p-1 text-xs ${barra ? 'h-10 rounded-xl' : 'rounded-lg'}`}>
      {options.map(([voce, etichetta]) => (
        <button key={voce} type="button" aria-pressed={voce === value} onClick={() => onChange(voce)}
          className={schede
            ? `rounded-lg px-3.5 py-[3px] text-sm font-medium transition ${voce === value ? 'bg-[var(--money-deep)] text-white' : 'text-[var(--money-testo-tenue)] hover:bg-[var(--money-superficie-hover)]'}`
            : `${barra ? 'rounded-lg px-3' : 'rounded-md px-2.5'} py-1 font-medium transition ${voce === value ? 'bg-[var(--money-superficie)] text-[var(--money-marca)] shadow-sm' : 'text-[var(--money-testo-tenue)] hover:text-[var(--money-marca)]'}`}>
          {etichetta}
        </button>
      ))}
    </div>
  );
}
