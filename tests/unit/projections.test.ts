import { describe, expect, it } from 'vitest';
import { conDifferenza, conVoce, diversi, senzaDifferenza, type Documento, type Voce } from '@/lib/projections';

const voce = (id: string, amount: string | null, altro: Partial<Voce> = {}): Voce =>
  ({ id, name: id, removed: false, verified: true, amount, growth: null, ...altro }) as Voce;
const BASE: Documento = { settings: {}, accounts: {}, flows: [voce('vita', '600.00')], events: [], properties: [], debts: [] };

describe('ipotesi delle proiezioni', () => {
  it('lo scenario salva solo il campo cambiato', () => {
    expect(conDifferenza({}, BASE, 'flows', voce('vita', '700')).flows).toEqual([{ id: 'vita', amount: '700' }]);
  });

  it('riscrivere lo stesso valore toglie la differenza', () => {
    expect(conDifferenza({ flows: [{ id: 'vita', amount: '700' }] }, BASE, 'flows', voce('vita', '600')).flows).toEqual([]);
  });

  it('una voce nuova si salva intera, e si toglie', () => {
    const con = conDifferenza({}, BASE, 'flows', voce('affitto', '300'));
    expect(con.flows).toEqual([voce('affitto', '300')]);
    expect(senzaDifferenza(con, 'flows', 'affitto').flows).toEqual([]);
  });

  it('svuotare un campo e una differenza, zero non e vuoto', () => {
    expect(diversi({ a: '5', b: null }, { a: null, b: '0' })).toEqual({ a: null, b: '0' });
  });

  it('nella base la voce prende il posto di quella di prima', () => {
    expect(conVoce(BASE, 'flows', voce('vita', '1')).flows.map((v) => v.amount)).toEqual(['1']);
    expect(conVoce(BASE, 'flows', voce('altro', '2')).flows).toHaveLength(2);
  });
});
