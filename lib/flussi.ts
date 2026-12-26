/*
 * Da dove arrivano i soldi del periodo e dove vanno: i nodi e i collegamenti del
 * diagramma dei flussi. Parte dalle stesse righe del dettaglio per categoria,
 * cosi' le cifre del disegno sono quelle della tabella.
 */

export type VoceFlusso = { name: string; categoryId: number | null; parentId: number | null; tracked: number; trackedWithChildren: number };
export type RuoloFlusso = 'entrata' | 'uscita' | 'risparmio' | 'totale';
export type NodoFlusso = { name: string; valore: number; ruolo: RuoloFlusso; colonna: 'origine' | 'totale' | 'gruppo' | 'voce' };
export type Flussi = { nodes: NodoFlusso[]; links: Array<{ source: number; target: number; value: number }> };

const cent = (valore: number) => Math.round(valore * 100) / 100;

export function costruisciFlussi(entrate: readonly VoceFlusso[], spese: readonly VoceFlusso[],
                                 nomi: { totale: string; risparmio: string; daiRisparmi: string }): Flussi | null {
  const presenti = new Set(spese.map((voce) => voce.categoryId));
  const radici = spese.filter((voce) => voce.parentId === null || !presenti.has(voce.parentId));

  // Una categoria di spesa in negativo ha ricevuto piu' rimborsi di quanto e'
  // uscito: e' denaro che entra, e sta a sinistra. Una larghezza negativa non si
  // disegna, e saltarla farebbe risultare un risparmio diverso da quello vero.
  const origini = [
    ...entrate.filter((voce) => voce.tracked > 0).map((voce) => ({ voce, valore: cent(voce.tracked), ruolo: 'entrata' as RuoloFlusso })),
    ...radici.filter((voce) => voce.trackedWithChildren < 0).map((voce) => ({ voce, valore: cent(-voce.trackedWithChildren), ruolo: 'entrata' as RuoloFlusso })),
  ].sort((a, b) => b.valore - a.valore);
  const uscite = [
    ...radici.filter((voce) => voce.trackedWithChildren > 0).map((voce) => ({ voce, valore: cent(voce.trackedWithChildren), radice: true })),
    ...entrate.filter((voce) => voce.tracked < 0).map((voce) => ({ voce, valore: cent(-voce.tracked), radice: false })),
  ].sort((a, b) => b.valore - a.valore);
  if (!origini.length && !uscite.length) return null;

  const entrato = origini.reduce((somma, riga) => somma + riga.valore, 0);
  const uscito = uscite.reduce((somma, riga) => somma + riga.valore, 0);
  const avanzo = cent(entrato - uscito);

  const nodes: NodoFlusso[] = [];
  const links: Flussi['links'] = [];
  const nodo = (dati: NodoFlusso) => nodes.push(dati) - 1;

  const totale = nodo({ name: nomi.totale, valore: cent(Math.max(entrato, uscito)), ruolo: 'totale', colonna: 'totale' });
  for (const { voce, valore, ruolo } of origini) {
    links.push({ source: nodo({ name: voce.name, valore, ruolo, colonna: 'origine' }), target: totale, value: valore });
  }
  // Quello che le entrate non coprono arriva da quanto c'era da parte.
  if (avanzo < 0) {
    links.push({ source: nodo({ name: nomi.daiRisparmi, valore: -avanzo, ruolo: 'risparmio', colonna: 'origine' }), target: totale, value: -avanzo });
  }
  for (const { voce, valore, radice } of uscite) {
    const gruppo = nodo({ name: voce.name, valore, ruolo: 'uscita', colonna: 'gruppo' });
    links.push({ source: totale, target: gruppo, value: valore });
    const figli = radice && voce.categoryId !== null
      ? spese.filter((figlio) => figlio.parentId === voce.categoryId && figlio.tracked > 0).sort((a, b) => b.tracked - a.tracked) : [];
    // Un figlio che da solo fa tutto il padre ripeterebbe la stessa cifra.
    if (figli.length === 1 && cent(figli[0].tracked) >= valore) continue;
    for (const figlio of figli) {
      links.push({ source: gruppo, target: nodo({ name: figlio.name, valore: cent(figlio.tracked), ruolo: 'uscita', colonna: 'voce' }), value: cent(figlio.tracked) });
    }
  }
  if (avanzo > 0) {
    links.push({ source: totale, target: nodo({ name: nomi.risparmio, valore: avanzo, ruolo: 'risparmio', colonna: 'gruppo' }), value: avanzo });
  }
  return { nodes, links };
}
