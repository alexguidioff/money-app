/*
 * Le modifiche alle ipotesi delle proiezioni, fuori dal componente per poterle
 * provare: cosa si scrive nella base e cosa in uno scenario, che porta solo le
 * differenze.
 */

export type Voce = { id: string; name: string; removed: boolean; verified: boolean } & Record<string, string | number | boolean | null>;
export type Lista = 'flows' | 'events' | 'properties' | 'debts';
export type Impostazioni = Record<string, string | number | null>;
export type Documento = {
  settings: Impostazioni;
  accounts: Record<string, { bucket: string | null; balance: string | null }>;
} & Record<Lista, Voce[]>;
/** Le differenze di uno scenario: gli stessi campi, tutti facoltativi. */
export type Differenze = { settings?: Impostazioni } & Partial<Record<Lista, Array<{ id: string } & Partial<Voce>>>>;

const uguali = (a: unknown, b: unknown) => String(a ?? '') === String(b ?? '')
  // "1000" e "1000.00" sono lo stesso importo scritto in due modi.
  || (a !== '' && b !== '' && a != null && b != null && typeof a !== 'boolean' && Number(a) === Number(b));

/** I campi che cambiano rispetto all'originale. */
export function diversi<T extends Record<string, unknown>>(originale: Record<string, unknown>, nuovo: T): Partial<T> {
  return Object.fromEntries(Object.entries(nuovo).filter(([chiave, valore]) => !uguali(valore, originale[chiave]))) as Partial<T>;
}

/** Una voce scritta nella base: al posto di quella con lo stesso id, o in fondo. */
export function conVoce(base: Documento, lista: Lista, voce: Voce): Documento {
  const presente = base[lista].some((altra) => altra.id === voce.id);
  return { ...base, [lista]: presente ? base[lista].map((altra) => altra.id === voce.id ? voce : altra) : [...base[lista], voce] };
}

/**
 * La stessa voce scritta in uno scenario. Se viene dalla base si salvano solo i
 * campi cambiati, cosi' gli altri continuano a seguirla; se non ne resta
 * nessuno, la differenza sparisce.
 */
export function conDifferenza(differenze: Differenze, base: Documento, lista: Lista, voce: Voce): Differenze {
  const originale = base[lista].find((altra) => altra.id === voce.id);
  const campi = originale ? diversi(originale, voce) : voce;
  const altre = (differenze[lista] ?? []).filter((altra) => altra.id !== voce.id);
  return { ...differenze, [lista]: Object.keys(campi).length ? [...altre, { ...campi, id: voce.id }] : altre };
}

/** Toglie quello che lo scenario dice di una voce: torna com'e' nella base, o sparisce se era solo sua. */
export function senzaDifferenza(differenze: Differenze, lista: Lista, id: string): Differenze {
  return { ...differenze, [lista]: (differenze[lista] ?? []).filter((altra) => altra.id !== id) };
}
