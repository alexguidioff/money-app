import { describe, expect, it } from 'vitest';
import { costruisciFlussi, type VoceFlusso } from '@/lib/flussi';

const NOMI = { totale: 'Totale', risparmio: 'Risparmio', daiRisparmi: 'Dai risparmi' };
const voce = (categoryId: number, name: string, tracked: number, parentId: number | null = null, conFigli = tracked): VoceFlusso =>
  ({ categoryId, name, tracked, parentId, trackedWithChildren: conFigli });

/** I collegamenti con i nomi al posto degli indici, piu' facili da leggere. */
function leggi(entrate: VoceFlusso[], spese: VoceFlusso[]) {
  const flussi = costruisciFlussi(entrate, spese, NOMI);
  return flussi?.links.map(({ source, target, value }) => `${flussi.nodes[source].name} > ${flussi.nodes[target].name}: ${value}`);
}

describe('flussi del periodo', () => {
  it('quello che entra e non si spende va nel risparmio', () => {
    expect(leggi([voce(1, 'Lavoro', 0, null, 1000), voce(2, 'Stipendio', 1000, 1)],
      [voce(3, 'Casa', 400, null, 600), voce(4, 'Bollette', 150, 3), voce(5, 'Mobili', 50, 3), voce(6, 'Svago', 0)]))
      .toEqual(['Stipendio > Totale: 1000', 'Totale > Casa: 600', 'Casa > Bollette: 150', 'Casa > Mobili: 50', 'Totale > Risparmio: 400']);
  });

  it('se si spende piu di quanto entra, la differenza arriva dai risparmi', () => {
    expect(leggi([voce(1, 'Stipendio', 100)], [voce(2, 'Spesa', 130.1)]))
      .toEqual(['Stipendio > Totale: 100', 'Dai risparmi > Totale: 30.1', 'Totale > Spesa: 130.1']);
  });

  it('una spesa rimborsata oltre il dovuto e denaro che entra', () => {
    expect(leggi([voce(1, 'Stipendio', 100)], [voce(2, 'Viaggi', -20), voce(3, 'Spesa', 50)]))
      .toEqual(['Stipendio > Totale: 100', 'Viaggi > Totale: 20', 'Totale > Spesa: 50', 'Totale > Risparmio: 70']);
  });

  it('un figlio che fa tutto il padre non si ripete', () => {
    expect(leggi([voce(1, 'Stipendio', 50)], [voce(2, 'Salute', 0, null, 50), voce(3, 'Medico', 50, 2)]))
      .toEqual(['Stipendio > Totale: 50', 'Totale > Salute: 50']);
  });

  it('senza movimenti non c e niente da disegnare', () => {
    expect(leggi([voce(1, 'Stipendio', 0)], [voce(2, 'Spesa', 0)])).toBeUndefined();
  });
});
