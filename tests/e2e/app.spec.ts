import { expect, test, type Page } from '@playwright/test';

/*
 * Pochi flussi, quelli che si sono rotti davvero: pagine che restavano bianche,
 * moduli che non salvavano, pannelli che non comparivano. Tutto sullo stack di
 * test; ogni test lascia i dati coerenti per il successivo.
 */

const PAGINE = ['Panoramica', 'Budget', 'Movimenti', 'Obiettivi', 'Patrimonio', 'Debiti', 'Investimenti',
  'Insieme', 'Appunti', 'Proiezioni', 'Pensionamento e FIRE', 'Report', 'Impostazioni'];

function raccogliErrori(page: Page): string[] {
  const errori: string[] = [];
  page.on('pageerror', (errore) => errori.push(`pagina: ${errore.message}`));
  page.on('console', (messaggio) => { if (messaggio.type() === 'error') errori.push(`console: ${messaggio.text()}`); });
  return errori;
}

async function apri(page: Page, voce: string) {
  // Il menu laterale: le sezioni stanno nel <nav>, Impostazioni sotto, fuori.
  await page.locator('aside').getByRole('button', { name: voce, exact: true }).click();
}

async function avvia(page: Page) {
  await page.goto('/');
  await expect(page.getByText('Dati aggiornati')).toBeVisible();
}

test('ogni pagina del menu si apre senza errori', async ({ page }) => {
  const errori = raccogliErrori(page);
  await avvia(page);
  for (const voce of PAGINE) {
    await apri(page, voce);
    await expect(page.getByRole('heading', { level: 1 }).first(), voce).toBeVisible();
    await expect(page.getByText('Anteprima locale'), voce).toHaveCount(0);
  }
  expect(errori).toEqual([]);
});

test('la lingua della pagina segue quella scelta, non resta l\'italiano del layout', async ({ page }) => {
  // `app/layout.tsx` dichiara la pagina in italiano una volta sola, e da li' non
  // si muoveva: scegliendo il tedesco, il lettore di schermo leggeva il tedesco
  // con la pronuncia italiana. La lingua la allinea il browser, che e' l'unico a
  // sapere quale hai scelto (la scelta sta in localStorage).
  await avvia(page);
  await expect(page.locator('html')).toHaveAttribute('lang', 'it-IT');
  await page.getByRole('button', { name: 'Profilo' }).click();
  // Il testo del pulsante e' minuscolo: l'uppercase e' solo una classe CSS.
  await page.getByRole('button', { name: 'de', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'de-DE');
  expect(await page.getByRole('button', { name: 'Profil' }).count()).toBe(1);
});

test('FIRE: profilo salvato, flusso aggiunto, la pagina mostra il piano', async ({ page }) => {
  const errori = raccogliErrori(page);
  await avvia(page);
  // I dati del piano si compilano nella seconda scheda della pagina del piano,
  // non piu' in Impostazioni: gli ingressi stanno accanto all'uscita che
  // producono. La scheda si chiama "Profilo e flussi" perche' "Impostazioni" e'
  // gia' la voce della barra laterale.
  await apri(page, 'Pensionamento e FIRE');
  const schede = page.locator('#fire-tabs');
  await schede.getByRole('button', { name: 'Profilo e flussi' }).click();
  await page.getByLabel('Anno di nascita').fill('1998');
  await page.getByRole('button', { name: 'Salva profilo' }).click();
  await expect(page.getByText('Profilo salvato.')).toBeVisible();

  // Qui i flussi sono ancora zero, ed e' l'unico momento in cui la condizione
  // e' vera: l'eta' di ritiro non muove niente, e la pagina deve dirlo invece
  // di ripetere cinque volte lo stesso numero.
  await schede.getByRole('button', { name: 'Piano' }).click();
  await page.locator('#fire-lever').selectOption('retirementAge');
  await expect(page.getByText('Questa leva non muove il tuo piano')).toBeVisible();

  await schede.getByRole('button', { name: 'Profilo e flussi' }).click();
  await page.getByRole('button', { name: 'Aggiungi flusso' }).click();
  await page.getByLabel('Nome', { exact: true }).fill('AVS');
  await page.getByLabel('Importo annuo').fill('20000');
  await page.getByRole('button', { name: 'Salva flusso' }).click();
  await expect(page.getByText('Flusso salvato.')).toBeVisible();

  // Tornando al piano i numeri sono quelli nuovi, non quelli di prima: la
  // pagina non si smonta piu' a ogni cambio di sezione, e il ricarico lo fa la
  // scheda.
  await schede.getByRole('button', { name: 'Piano' }).click();
  await expect(page.getByText('Capitale necessario').first()).toBeVisible();
  expect(errori).toEqual([]);
});

test('FIRE: il piano non si ricalcola a ogni rientro, e il tasto lo rifa', async ({ page }) => {
  // Il piano costa quasi un secondo di server - il motore, le quattro leve e
  // 5000 percorsi - e uscire dalla sezione per rientrarci non deve rifarlo. Il
  // conteggio guarda solo `/api/fire` esatto: la leva dell'eta' di ritiro
  // chiama `/api/fire/pension-shift`, che e' un'altra cosa.
  const errori = raccogliErrori(page);
  await avvia(page);
  let richieste = 0;
  page.on('request', (richiesta) => { if (richiesta.url().endsWith('/api/fire')) richieste += 1; });

  await apri(page, 'Pensionamento e FIRE');
  await expect(page.getByRole('button', { name: 'Ricalcola' })).toBeVisible();
  expect(richieste).toBe(1);

  await apri(page, 'Movimenti');
  await apri(page, 'Pensionamento e FIRE');
  await expect(page.getByRole('button', { name: 'Ricalcola' })).toBeVisible();
  // Rientrata la sezione, la risposta arriva dalla memoria: nessuna richiesta.
  expect(richieste).toBe(1);

  await page.getByRole('button', { name: 'Ricalcola' }).click();
  await expect.poll(() => richieste).toBe(2);

  // Dalle impostazioni invece si torna con il conto rifatto: li' si cambiano
  // proprio i dati che il piano usa, e il numero di prima sarebbe la bugia
  // peggiore.
  const schede = page.locator('#fire-tabs');
  await schede.getByRole('button', { name: 'Profilo e flussi' }).click();
  await schede.getByRole('button', { name: 'Piano' }).click();
  await expect.poll(() => richieste).toBe(3);

  expect(errori).toEqual([]);
});

test('Movimenti: una spesa si salva; un trasferimento al broker mostra il collegamento al ledger', async ({ page }) => {
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Movimenti');
  await page.getByRole('button', { name: 'Nuovo movimento' }).first().click();
  const dialogo = page.getByRole('dialog');
  // Gli id dei campi: il nome accessibile di una tendina include l'opzione scelta.
  await dialogo.locator('#movement-amount').fill('12.50');
  await dialogo.locator('#movement-account').selectOption('Banca');
  await dialogo.locator('#movement-details').fill('Spesa e2e');
  await dialogo.getByRole('button', { name: 'Salva movimento' }).click();
  await expect(dialogo).toBeHidden();
  await expect(page.getByText('Spesa e2e').first()).toBeVisible();
  // Una spesa ha il segno meno; un trasferimento fra conti propri no.
  await expect(page.getByText(/^−12,50\s*€$/).first()).toBeVisible();
  await expect(page.getByText(/^250,00\s*€$/).first()).toBeVisible();
  await expect(page.getByText(/^−250,00\s*€$/)).toHaveCount(0);

  await page.getByRole('button', { name: 'Modifica Versamento broker e2e' }).click();
  await dialogo.locator('#movement-type').selectOption('Investment');
  await expect(dialogo.getByText('Operazioni collegate')).toBeVisible();
  await expect(dialogo.getByText(/viene salvato come Investimento/)).toBeVisible();
  await dialogo.getByRole('button', { name: 'Annulla' }).click();

  // Il tipo scelto nel movimento precedente non deve decidere le categorie del
  // successivo: aprendo la spesa, restavano quelle (nessuna) dell'investimento.
  await page.getByRole('button', { name: 'Modifica Spesa e2e' }).click();
  await expect(dialogo.locator('#movement-type')).toHaveValue('Expenses');
  await expect(dialogo.locator('#movement-category')).toBeEnabled();
  await expect(dialogo.locator('#movement-category option', { hasText: 'Groceries' })).toHaveCount(1);
  await dialogo.getByRole('button', { name: 'Annulla' }).click();

  // Registrando anche nel ledger, lo strumento si sceglie fra quelli che ci sono.
  await page.getByRole('button', { name: 'Nuovo movimento' }).first().click();
  await dialogo.locator('#movement-type').selectOption('Investment');
  await dialogo.locator('#movement-account').selectOption('Banca');
  await dialogo.getByLabel('Registra anche nel registro').check();
  const strumento = dialogo.locator('input[list="strumenti-esistenti"]');
  await expect(strumento).toBeVisible();
  await expect(dialogo.locator('#strumenti-esistenti option[value="ETF e2e"]')).toHaveCount(1);
  await strumento.fill('ETF e2e');
  await dialogo.getByRole('button', { name: 'Annulla' }).click();

  // Una spesa gia' salvata diventa un investimento creando l'operazione dal
  // modulo di modifica. Senza conto broker di destinazione non parte nessun
  // salvataggio (a video arrivava il codice "movementIncomplete"); con il conto
  // l'operazione si crea e si collega.
  await page.getByRole('button', { name: 'Modifica Spesa e2e' }).click();
  await dialogo.locator('#movement-type').selectOption('Investment');
  await dialogo.getByRole('button', { name: '+ Crea', exact: true }).click();
  const nomeOperazione = dialogo.getByLabel('Strumento', { exact: true });
  await expect(nomeOperazione).toHaveAttribute('list', 'strumenti-esistenti');
  await nomeOperazione.fill('ETF e2e');
  await dialogo.getByRole('button', { name: 'Crea e collega' }).click();
  expect(await dialogo.locator('#movement-destination').evaluate((campo) => campo.matches(':invalid'))).toBe(true);
  await expect(dialogo.getByText('movementIncomplete')).toHaveCount(0);
  await dialogo.locator('#movement-destination').selectOption('Broker');
  await dialogo.getByRole('button', { name: 'Crea e collega' }).click();
  await expect(dialogo.locator('li', { hasText: 'ETF e2e' })).toBeVisible();
  await dialogo.getByRole('button', { name: 'Annulla' }).click();
  expect(errori).toEqual([]);
});

test('Patrimonio: una valuta si scrive, non si sceglie da una lista chiusa', async ({ page }) => {
  // La tendina offriva dieci codici e si poteva solo scegliere fra quelli,
  // mentre qualunque codice quotato funziona: "PLN" non e' in elenco apposta.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Patrimonio');
  await page.getByRole('button', { name: 'Valute', exact: true }).click();
  // La card intera, non il modulo: le valute scelte sono pastiglie sopra il
  // campo, non dentro il modulo che le aggiunge.
  const card = page.locator('[data-slot="card"]').filter({ has: page.getByLabel('Aggiungi') });
  await card.getByLabel('Aggiungi').fill('PLN');
  await card.getByRole('button', { name: 'Aggiungi' }).click();
  await expect(card.getByRole('button', { name: 'PLN' })).toBeVisible();
  // Niente residui: la valuta si toglie e lo stack di prova resta com'era.
  await card.getByRole('button', { name: 'PLN' }).click();
  await expect(card.getByRole('button', { name: 'PLN' })).toHaveCount(0);
  expect(errori).toEqual([]);
});

test('Debiti: una linea di credito si configura e si salva', async ({ page }) => {
  // Il modulo di una linea non ha i campi del piano: arrivavano come la stringa
  // "null" e il salvataggio veniva rifiutato.
  const errori = raccogliErrori(page);
  await avvia(page);
  // Un movimento sul conto, così la linea ha qualcosa da elencare. Numero
  // tondo e inventato, e si cancella a fine prova: lo stack di test resta
  // com'era.
  const creato = await page.request.post('/api/transactions', { data: {
    occurred_on: new Date().toISOString().slice(0, 10), transaction_type: 'Expenses',
    amount: 120, account_name: 'Fido', details: 'Spesa sul fido e2e' } });
  expect(creato.ok()).toBe(true);
  const movimento = await creato.json() as { id: number };
  await apri(page, 'Debiti');
  await page.getByRole('button', { name: 'Configura debito' }).click();
  const dialogo = page.getByRole('dialog');
  await dialogo.locator('select[name="kind"]').selectOption('credit_line');
  await dialogo.locator('input[name="credit_limit"]').fill('30000');
  await dialogo.locator('input[name="annual_rate"]').fill('1.5');
  await dialogo.getByRole('button', { name: 'Salva', exact: true }).click();
  await expect(dialogo).toBeHidden();
  await expect(page.getByText('Impossibile salvare le condizioni del debito.')).toHaveCount(0);
  await expect(page.getByText('Linee di credito')).toBeVisible();
  // Stessa azione, stesso nome sui due tipi di debito: sulla linea il pulsante
  // diceva "Modifica", come se fosse un'altra cosa. E la statistica in alto non
  // porta il nome del pulsante: dice quante passivita' hanno un piano.
  await expect(page.getByRole('button', { name: 'Configura debito' })).toHaveCount(1);
  await expect(page.getByText('Debiti con un piano')).toBeVisible();
  // Il registro di un prestito fa aprire il movimento; la linea lo elencava e
  // basta, quindi "Da classificare" non si poteva togliere da qui.
  await page.getByRole('button', { name: 'Mostra dettaglio' }).click();
  await page.getByRole('button', { name: 'Modifica', exact: true }).click();
  const modulo = page.getByRole('dialog');
  await expect(modulo.getByText('Modifica movimento')).toBeVisible();
  await expect(modulo.getByLabel('Descrizione', { exact: true })).toHaveValue('Spesa sul fido e2e');
  await page.keyboard.press('Escape');
  await expect(modulo).toBeHidden();
  expect(await (await page.request.delete(`/api/transactions/${movimento.id}`)).ok()).toBe(true);
  expect(errori).toEqual([]);
});

test('Impostazioni: una preferenza resta dopo aver ricaricato', async ({ page }) => {
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Impostazioni');
  const colore = page.getByLabel('Colore principale');
  await colore.selectOption('Green');
  await expect(page.getByText('Salvataggio…')).toHaveCount(0);
  await page.reload();
  await expect(page.getByText('Dati aggiornati')).toBeVisible();
  await apri(page, 'Impostazioni');
  await expect(page.getByLabel('Colore principale')).toHaveValue('Green');
  expect(errori).toEqual([]);
});

test('Regole di categorizzazione: la regola scritta in Movimenti decide la categoria di un import', async ({ page }) => {
  // E' l'unico giro completo della funzione, e sta qui perche' e' l'unico posto
  // in cui regole e import si toccano: la regola si scrive dove si categorizza,
  // e si vede all'opera nell'anteprima subito dopo.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Movimenti');
  // Le regole hanno una scheda loro, accanto a Movimenti e Ricorrenze.
  await page.getByRole('button', { name: 'Regole', exact: true }).click();
  const card = page.locator('[data-slot="card"]', { has: page.getByText('Regole di categorizzazione') });
  await card.getByLabel('Testo da cercare').fill('supermercato e2e regola');
  // Il nome accessibile di una tendina si porta dietro le sue opzioni, quindi
  // qui si sceglie per posizione: nel modulo la categoria e' la prima.
  await card.locator('form select').first().selectOption('Groceries');
  await card.getByRole('button', { name: 'Aggiungi', exact: true }).click();
  await expect(card.getByRole('cell', { name: 'supermercato e2e regola', exact: true })).toBeVisible();

  // Il terzo tasto c'e' e apre la sua scelta di file. L'import vero di un
  // backup non si prova qui: servirebbe un database SQLite costruito in un
  // test end-to-end, cioe' un file binario nel posto sbagliato - la lettura e
  // il salvataggio hanno i loro test, con un `.bak` fatto su misura.
  await expect(page.getByRole('button', { name: 'Importa da FastBudget' })).toBeVisible();

  const scelta = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Importa da CSV' }).click();
  // Una data lontana da quelle delle altre scene: un movimento uguale per
  // importo e giorno farebbe scattare il controllo dei doppioni nell'import che
  // viene dopo, e quella riga arriverebbe li' gia' deselezionata.
  await (await scelta).setFiles({
    name: 'estratto.csv', mimeType: 'text/csv',
    buffer: Buffer.from('data,descrizione,importo\n15/04/2026,Supermercato e2e regola,-45.20\n'),
  });
  const anteprima = page.getByRole('dialog');
  await anteprima.getByLabel('Conto per tutte le righe').selectOption('Banca');
  // La regola ha gia' deciso, e lo dice: la categoria si vede scritta, e sotto
  // c'e' il pattern da cui viene. Le maiuscole non contano.
  await expect(anteprima.getByLabel('Categoria', { exact: true }).first()).toHaveValue('Groceries');
  await expect(anteprima.getByText('da: supermercato e2e regola')).toBeVisible();
  await anteprima.getByRole('button', { name: /^Conferma e aggiungi/ }).click();
  await expect(anteprima).toBeHidden();

  // Ed e' la categoria che si salva: se il salvataggio la buttasse via perche'
  // nessuno l'ha scelta a mano, la regola non avrebbe deciso niente.
  const risposta = await page.request.get('/api/transactions?limit=500');
  const righe = ((await risposta.json()) as { items: Array<{ details: string | null; category: string }> }).items;
  expect(righe.find((riga) => riga.details === 'Supermercato e2e regola')?.category).toBe('Groceries');
  expect(errori).toEqual([]);
});

test('Registro: uno split 2:1 raddoppia le quote e non tocca il costo', async ({ page }) => {
  // Uno split non aggiunge righe al portafoglio: cambia i numeri della
  // posizione, ed e' li' che si guarda. Percio' il giro e' acquisto, split dal
  // modulo, e di nuovo la tabella delle posizioni.
  const errori = raccogliErrori(page);
  const strumento = await page.request.post('/api/investments/instruments', { data: { name: 'Split e2e' } });
  expect(strumento.ok()).toBe(true);
  const acquisto = await page.request.post('/api/investments/ledger', { data: {
    occurred_on: '2026-02-10', name: 'Split e2e', transaction_type: 'Buy',
    amount: 1000, units: 10, price: 100, currency: 'EUR' } });
  expect(acquisto.ok(), await acquisto.text()).toBe(true);

  await avvia(page);
  await apri(page, 'Investimenti');
  const posizioni = page.locator('[data-slot="card"]', { has: page.getByText('Posizioni', { exact: true }) });
  const riga = posizioni.getByRole('row', { name: /Split e2e/ });
  await expect(riga.getByRole('cell').nth(1)).toHaveText('10');
  await expect(riga.getByRole('cell').nth(2)).toHaveText(/^1000,00\s*€$/);

  await page.getByRole('button', { name: 'Registro', exact: true }).click();
  await page.getByRole('button', { name: 'Nuova operazione' }).click();
  const dialogo = page.getByRole('dialog');
  await dialogo.locator('select[name="transaction_type"]').selectOption('Split');
  await dialogo.locator('input[name="name"]').fill('Split e2e');
  // Col tipo Split il campo si chiama "Rapporto": 2 = due quote nuove per una
  // vecchia. L'importo non si scrive, uno split non si paga.
  await dialogo.locator('input[name="units"]').fill('2');
  await dialogo.getByRole('button', { name: 'Salva', exact: true }).click();
  // Il modulo si chiude solo se il salvataggio e' andato: un rapporto rifiutato
  // lo lascerebbe aperto con il messaggio sotto.
  await expect(dialogo).toBeHidden();

  await page.getByRole('button', { name: 'Portafoglio', exact: true }).click();
  await expect(riga.getByRole('cell').nth(1)).toHaveText('20');
  await expect(riga.getByRole('cell').nth(2)).toHaveText(/^1000,00\s*€$/);
  expect(errori).toEqual([]);
});

test('Budget: la card del risparmio del mese guarda solo il mese', async ({ page }) => {
  // Mostrava entrate e spese dell'anno fino a quel mese sotto il titolo "il mese".
  const errori = raccogliErrori(page);
  const oggi = new Date();
  const anno = oggi.getFullYear(), mese = oggi.getMonth() + 1, altro = mese > 1 ? mese - 1 : mese + 1;
  for (const [m, tipo, categoria, importo] of [[mese, 'Income', 'Salary', 250], [mese, 'Expenses', 'Housing', 147.11],
    [altro, 'Income', 'Salary', 1736], [altro, 'Expenses', 'Housing', 1287.44]] as const) {
    const risposta = await page.request.post('/api/budgets', { data: { year: anno, month: m, budget_type: tipo, category: categoria, amount: importo } });
    expect(risposta.ok()).toBe(true);
  }
  await avvia(page);
  await apri(page, 'Budget');
  await page.getByRole('button', { name: 'Risparmi', exact: true }).click();
  await page.getByRole('button', { name: 'Piano', exact: true }).click();
  const card = page.locator('[data-slot="card"]', { has: page.getByText('Quanto mette da parte il mese') });
  await expect(card.getByText(/^250,00\s*€$/)).toBeVisible();
  await expect(card.getByText(/^147,11\s*€$/)).toBeVisible();
  await expect(card.getByText(/102,89/).first()).toBeVisible();
  await expect(card.getByText(/1\.986,00/)).toHaveCount(0);
  expect(errori).toEqual([]);
});

test('Budget: i due pulsanti di copia dicono che copiano, non dove si va', async ({ page }) => {
  // Si chiamavano "Mese precedente" e "Anno precedente", come i comandi che
  // spostano il periodo guardato: chi li premeva si aspettava di cambiare
  // mese, e invece il piano di quel mese veniva copiato sopra quello corrente.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Budget');
  await page.getByRole('button', { name: 'Piano', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Copia dal mese precedente' })).toBeVisible();
  await expect(page.getByRole('button', { name: "Copia dall'anno precedente" })).toBeVisible();
  expect(errori).toEqual([]);
});

test('Budget: le schede che non leggono un comando non lo mostrano', async ({ page }) => {
  // Spese/Entrate/Risparmio e il periodo stanno in alto su tutte le schede,
  // ma l'albero delle categorie mostra spese ed entrate insieme e le entrate
  // tardive sono due impostazioni: li' i due comandi restavano accesi senza
  // cambiare quello che si stava guardando.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Budget');
  const tipo = page.getByRole('group', { name: 'Tipo' });
  const periodo = page.getByRole('toolbar', { name: 'Periodo' });
  await expect(tipo).toBeVisible();
  await expect(periodo).toBeVisible();

  await page.getByRole('button', { name: 'Categorie', exact: true }).click();
  await expect(page.getByLabel('Nuova categoria principale').first()).toBeVisible();
  await expect(tipo).toHaveCount(0);
  await expect(periodo).toHaveCount(0);

  await page.getByRole('button', { name: 'Entrate tardive', exact: true }).click();
  // La linguetta e l'intestazione dentro dicono la stessa cosa: si prova il
  // testo che c'e' adesso, o la prova si rompe da sola.
  await expect(page.getByText('Sposta entrate tardive')).toBeVisible();
  await expect(tipo).toHaveCount(0);
  await expect(periodo).toHaveCount(0);
  expect(errori).toEqual([]);
});

test('Budget: le valute si leggono una per volta', async ({ page }) => {
  // La richiesta di un utente: la stessa categoria con un piano in euro e uno in
  // franchi, senza cambio di mezzo. Il seme e2e e' tutto in euro, quindi la
  // linguetta esiste solo perche' questo test la fa nascere - ed e' la prova
  // che con una valuta sola non compare.
  const errori = raccogliErrori(page);
  const oggi = new Date();
  const anno = oggi.getFullYear(), mese = oggi.getMonth() + 1;
  const inFranchi = await page.request.post('/api/budgets', { data: {
    year: anno, month: mese, budget_type: 'Expenses', category: 'Housing', amount: 777, currency: 'CHF' } });
  expect(inFranchi.ok()).toBe(true);
  const piano = await inFranchi.json() as { id: number };

  try {
    await avvia(page);
    await apri(page, 'Budget');
    const valuta = page.getByRole('group', { name: 'Valuta' });
    await expect(valuta).toBeVisible();
    await page.getByRole('button', { name: 'Piano', exact: true }).click();

    // Sulla scheda dei franchi il piano c'e', ed e' scritto in franchi: la
    // stessa cifra senza valuta accanto sarebbe la sola cosa che questo
    // lavoro doveva togliere di mezzo.
    await valuta.getByRole('button', { name: 'CHF', exact: true }).click();
    await expect(page.getByText(/^777,00\s*CHF$/).first()).toBeVisible();

    // Sulla scheda degli euro quei franchi non ci sono, e nemmeno al contrario:
    // e' il numero che non deve passare da una linguetta all'altra.
    await valuta.getByRole('button', { name: 'EUR', exact: true }).click();
    await expect(page.getByText(/777,00/)).toHaveCount(0);
    expect(errori).toEqual([]);
  } finally {
    // Il piano si toglie: gli altri test girano su questo stesso stack, e un
    // seme che cambia sotto i piedi e' un rosso che si legge dalla parte
    // sbagliata.
    await page.request.delete(`/api/budgets/${piano.id}`);
  }
});

test('Obiettivi: una tappa si aggiunge dall\'elenco, resta dopo il ricarico e si toglie', async ({ page }) => {
  // Il corpo del modulo e' l'unica cosa che nessun test di contratto vede: il
  // contratto costruisce il FormData da solo, quindi un campo `name` scritto
  // male nella card passerebbe. Qui si passa dal browser vero.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Obiettivi');
  await page.getByRole('button', { name: 'Nuovo obiettivo' }).click();
  const modulo = page.getByRole('dialog');
  await modulo.getByLabel('Nome', { exact: true }).fill('Vacanza e2e');
  await modulo.getByLabel('Importo iniziale').fill('0');
  await modulo.getByLabel('Obiettivo', { exact: true }).fill('10000');
  await modulo.getByRole('button', { name: 'Salva obiettivo' }).click();
  const card = page.locator('[data-slot="card"]', { has: page.getByText('Vacanza e2e') });
  await expect(card).toBeVisible();

  await card.getByRole('button', { name: 'Aggiungi una tappa' }).click();
  await card.getByLabel('Nome della tappa').fill('Biglietti e2e');
  await card.getByLabel('Importo della tappa').fill('2500');
  await card.getByRole('button', { name: 'Aggiungi una tappa' }).click();
  await expect(card.getByText('Biglietti e2e')).toBeVisible();

  // Dopo il ricarico c'e' ancora: e' stato salvato, non solo disegnato.
  await page.reload();
  await expect(page.getByText('Dati aggiornati')).toBeVisible();
  await apri(page, 'Obiettivi');
  const dopo = page.locator('[data-slot="card"]', { has: page.getByText('Vacanza e2e') });
  await expect(dopo.getByText('Biglietti e2e')).toBeVisible();

  // La tappa si cancella dopo una conferma, e la conferma nomina la tappa:
  // e' l'unica cosa che dice quale delle righe sta per sparire.
  let confermaTappa = '';
  page.once('dialog', (dialogo) => { confermaTappa = dialogo.message(); void dialogo.accept(); });
  await dopo.getByRole('button', { name: 'Elimina Biglietti e2e' }).click();
  await expect(dopo.getByText('Biglietti e2e')).toHaveCount(0);
  expect(confermaTappa).toContain('Biglietti e2e');
  expect(errori).toEqual([]);

  // Una tappa piu' grande dell'obiettivo non e' una tappa: l'app dice perche'.
  // Questo passo sta in fondo apposta: il 422 e' voluto, ma il browser lo
  // registra come errore di rete, e sporcherebbe il controllo qui sopra.
  await dopo.getByRole('button', { name: 'Aggiungi una tappa' }).click();
  await dopo.getByLabel('Nome della tappa').fill('Troppo grande e2e');
  await dopo.getByLabel('Importo della tappa').fill('20000');
  await dopo.getByRole('button', { name: 'Aggiungi una tappa' }).click();
  await expect(dopo.getByText('Una tappa non può valere più dell’obiettivo.')).toBeVisible();
  await expect(dopo.getByText('Troppo grande e2e')).toHaveCount(0);
});

test('Analisi: il periodo si dichiara, e cambiandolo i totali cambiano', async ({ page }) => {
  // La scena che tiene insieme il periodo nuovo: la pagina si apre sugli ultimi
  // dodici mesi, dice quali sono, e cambiando periodo i numeri cambiano davvero.
  // Per vederlo serve una spesa che cade dentro una finestra e non nell'altra:
  // qui sono due, una nel mese di oggi e una nello stesso mese dell'anno scorso.
  // La prima sta in tutte e due le finestre; la seconda sta nell'anno e mai
  // negli ultimi dodici mesi, che sono dodici esatti - dicembre compreso, il
  // mese in cui le due finestre si toccano. I numeri sono tondi e inventati.
  const errori = raccogliErrori(page);
  const oggi = new Date();
  const anno = oggi.getFullYear();
  const mese = String(oggi.getMonth() + 1).padStart(2, '0');
  // La riga vecchia serve solo a dire che i dati cominciano prima del periodo
  // precedente: senza, il confronto non si fa e la tabella mostra dei trattini.
  const righe = [[`${anno - 3}-01-10`, 1], [`${anno - 1}-${mese}-05`, 500], [`${anno}-${mese}-05`, 300]] as const;
  for (const [giorno, importo] of righe) {
    const risposta = await page.request.post('/api/transactions', { data: {
      occurred_on: giorno, transaction_type: 'Expenses', category: 'Housing', amount: importo, account_name: 'Banca' } });
    expect(risposta.ok(), await risposta.text()).toBe(true);
  }

  await avvia(page);
  await page.getByRole('button', { name: 'Andamento annuale' }).click();
  const anni = page.getByLabel('Anno', { exact: true });
  await expect(anni).toHaveValue('last12');
  // E la finestra la dichiara con le sue due date: dodici mesi che finiscono con
  // il mese di oggi, e non l'anno solare in corso. E' la riga che il test
  // controlla con un conto suo, senza chiedere al backend quali date fossero.
  const giorno = (data: Date) => `${String(data.getDate()).padStart(2, '0')}/${String(data.getMonth() + 1).padStart(2, '0')}/${data.getFullYear()}`;
  const inizio = new Date(anno, oggi.getMonth() - 11, 1);
  const fine = new Date(anno, oggi.getMonth() + 1, 0);
  await expect(page.getByText(`dal ${giorno(inizio)} al ${giorno(fine)}`)).toBeVisible();
  const confronto = page.locator('[data-slot="card"]', { has: page.getByText('Le categorie, confrontate') });
  const casa = confronto.getByRole('row', { name: /Housing/ });
  await expect(casa.getByRole('cell').nth(1)).toHaveText(/^300\s*€$/);
  // La mediana e' quella degli ultimi dodici mesi, e viaggia con quanti mesi
  // l'hanno formata: un mese su dodici lo si legge invece di dedurlo.
  await expect(casa).toContainText('mesi con movimenti: 1/12');

  await anni.selectOption(String(anno - 1));
  await expect(page.getByText(`dal 01/01/${anno - 1} al 31/12/${anno - 1}`)).toBeVisible();
  await expect(casa.getByRole('cell').nth(1)).toHaveText(/^500\s*€$/);

  // E le schede mensili scorrono con la finestra: l'ultimo mese dell'asse e'
  // quello su cui la finestra finisce. Con gli ultimi dodici mesi e' il mese di
  // oggi, con l'anno scelto e' dicembre. E' il difetto che si vedeva: la pagina
  // dichiarava una finestra e disegnava i grafici di un altro anno.
  const MESI = ['Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu', 'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic'];
  const etichetta = (data: Date) => `${MESI[data.getMonth()]} ${String(data.getFullYear() % 100).padStart(2, '0')}`;
  const scheda = page.locator('[data-slot="card"]', { has: page.getByText('Budget vs tracciato per mese') });
  const ultimoMese = () => expect.poll(async () => (await scheda
    .locator('svg .recharts-cartesian-axis-tick-value').allTextContents())
    .filter((testo) => /^[A-Z][a-z]{2} \d{2}$/.test(testo)).at(-1));
  await ultimoMese().toBe(`Dic ${String((anno - 1) % 100).padStart(2, '0')}`);
  // E la scheda dice il periodo, non un anno: l'anno scritto accanto a un asse
  // che scorre e' la riga che non torna.
  await expect(scheda).toContainText('del periodo dichiarato in alto');

  await anni.selectOption('last12');
  await expect(casa.getByRole('cell').nth(1)).toHaveText(/^300\s*€$/);
  await ultimoMese().toBe(etichetta(fine));
  expect(errori).toEqual([]);
});

test('Debiti: "Nuovo debito" apre il modulo sul gruppo Passività', async ({ page }) => {
  // Il pulsante promette un debito. Se il modulo si apre su "Banca" (il gruppo
  // predefinito della tendina), chi salva senza guardare crea un conto bancario
  // e la pagina Debiti resta com'e': il debito non compare e nessuno lo dice.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Debiti');
  await page.getByRole('button', { name: 'Nuovo debito' }).first().click();
  await expect(page.locator('#account-group')).toHaveValue('liability');
  // E il modulo lo sa: la riga sotto il saldo parla di una passività.
  await expect(page.getByText('scrivi l\'importo col segno meno')).toBeVisible();
  await page.getByRole('button', { name: 'Annulla' }).click();
  expect(errori).toEqual([]);
});

test('Appunti: la sezione si scrive, non si sceglie da una lista chiusa', async ({ page }) => {
  // La sezione era una tendina con una voce sola - la parola italiana
  // "Appunti" - in tutte e cinque le lingue: un appunto su un altro argomento
  // non aveva dove stare. Ora si scrive, e quello che si scrive si rilegge
  // sulla card.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Appunti');
  await page.getByRole('button', { name: 'Nuovo appunto' }).click();
  // Tutto dentro il dialogo: "Testo" e' anche dentro l'etichetta della casella
  // di ricerca ("Cerca in titoli e testo"), e fuori dal dialogo sono due campi.
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Sezione', { exact: true }).fill('Casa');
  await dialogo.getByLabel('Titolo', { exact: true }).fill('Tetto da rifare');
  await dialogo.getByLabel('Testo', { exact: true }).fill('Chiedere due preventivi.');
  await dialogo.getByRole('button', { name: 'Salva' }).click();
  const card = page.locator('[data-slot="card"]', { has: page.getByText('Tetto da rifare') });
  await expect(card).toContainText('Casa');
  expect(errori).toEqual([]);
});

test('Le valute si scelgono in Patrimonio e valgono per tutte le pagine', async ({ page }) => {
  // La richiesta: le valute del budget non sono piu' quelle in cui si e' gia'
  // scritto qualcosa, sono quelle scelte in Patrimonio > Valute - l'unico posto
  // dove si scelgono. La prova e' un giro completo su una valuta che nel seme
  // non c'e' (SEK): nasce li', compare nelle altre pagine senza che esista un
  // solo movimento o piano in corone, e alla fine si toglie e sparisce da tutte.
  const errori = raccogliErrori(page);
  await avvia(page);
  await apri(page, 'Patrimonio');
  await page.getByRole('button', { name: 'Valute', exact: true }).click();
  const card = page.locator('[data-slot="card"]').filter({ has: page.getByLabel('Aggiungi') });
  await card.getByLabel('Aggiungi').fill('SEK');
  await card.getByRole('button', { name: 'Aggiungi', exact: true }).click();
  await expect(card.getByRole('button', { name: 'SEK', exact: true })).toBeVisible();

  // La linguetta del budget arriva con l'elenco, non con i dati: in corone non
  // c'e' nessun piano, e la linguetta c'e' lo stesso.
  await apri(page, 'Budget');
  const valute = page.getByRole('group', { name: 'Valuta' });
  await expect(valute.getByRole('button', { name: 'SEK', exact: true })).toBeVisible();

  // Il menu della valuta di un conto legge lo stesso elenco.
  await apri(page, 'Patrimonio');
  await page.getByRole('button', { name: 'Conti', exact: true }).click();
  await page.getByRole('button', { name: 'Nuovo conto' }).click();
  await expect(page.locator('#account-currency option[value="SEK"]')).toHaveCount(1);

  // La Panoramica invece non la offre: della corona non si conosce il cambio, e
  // una pillola che porta a un errore e' peggio di una pillola che non c'e'.
  // Su questo stack non c'e' un cambio per nessuna valuta - il seme e' tutto in
  // euro - quindi la striscia non compare affatto. Il giorno in cui il seme
  // avra' un cambio, questa riga va riscritta cliccando la pillola: e' un rosso
  // che serve.
  await page.getByRole('button', { name: 'Annulla' }).click();
  await apri(page, 'Panoramica');
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  await expect(page.getByRole('group', { name: 'Valuta' })).toHaveCount(0);

  // Tolta dall'elenco, sparisce da tutte e due le pagine: e' il giro di ritorno
  // che chiude la prova, e lascia lo stack com'era.
  await apri(page, 'Patrimonio');
  await page.getByRole('button', { name: 'Valute', exact: true }).click();
  await card.getByRole('button', { name: 'SEK', exact: true }).click();
  await expect(card.getByRole('button', { name: 'SEK', exact: true })).toHaveCount(0);
  await apri(page, 'Budget');
  await expect(page.getByRole('group', { name: 'Valuta' }).getByRole('button', { name: 'SEK', exact: true })).toHaveCount(0);
  expect(errori).toEqual([]);
});
