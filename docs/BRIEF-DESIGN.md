# Piko Picture Pipeline (P³): brief per Francesco

Documento per chi deve realizzare **il nuovo logo** e **un motion graphics per una storia Instagram**.
Non serve sapere programmare: qui c'è cosa fa il prodotto, com'è fatto oggi e cosa ci serve.

## 1. Cos'è, in due righe

Piko Picture Pipeline è uno studio privato per creare immagini con l'intelligenza artificiale, che gira su un computer
con una scheda video potente (RTX 4090) e si usa dal browser o dall'app iPhone/iPad. Ci si descrive un'immagine a parole,
la macchina la disegna, e poi la si può **ritoccare, cambiare, ingrandire** e organizzare in una galleria.
Il nome: *Piko* + *Picture* + *Pipeline* → tre «P», da qui **P³** (P al cubo).

Nome precedente: «Pony Studio». Non va più usato nella comunicazione.

## 2. Come funziona (il percorso di un'immagine)

1. **Create**: scrivi cosa vuoi («una donna al mercato, luce del mattino»), scegli un modello (lo «stile» del motore:
   fotorealistico, illustrato…), premi Generate. In coda può esserci un aiuto che propone un prompt migliore.
2. **La macchina lavora**: l'immagine nasce in pochi secondi sulla GPU di casa. Nessun cloud, nessun abbonamento:
   *tutto resta sul proprio computer*. Questo è il punto di forza da comunicare.
3. **Gallery**: le immagini arrivano raggruppate per prompt; si danno stelle, si taggano, si nascondono, si
   raccolgono in collezioni. Un cestino conserva le eliminazioni per 7 giorni.
4. **Ritocco** (il cuore creativo): sull'immagine si può
   - *correggere una zona* (mani, volto) disegnando una maschera con un clic: l'app ridisegna solo quella parte;
   - *Edit*: carichi una foto e scrivi «mettile una giacca rossa» o «portala in spiaggia»; la persona resta riconoscibile;
   - *Upscale*: ingrandisce 2× o 4× aggiungendo dettaglio;
   - *Compare models*: stesso prompt su 2–4 modelli, per scegliere.
5. **Ricette**: salvi un insieme di impostazioni con un nome e lo riusi con un clic.
6. **Più persone**: ogni utente ha le sue immagini, private.

Parole chiave da usare: *privato, locale, veloce, ritocco preciso, tuo.* Da evitare: «cloud», «gratis», promesse di
resa perfetta.

## 3. Com'è fatto oggi (identità attuale)

**Atmosfera**: strumento da creativi, scuro, sobrio, quasi da software professionale (pensa a Linear o Vercel),
con un solo colore vivo. Niente decorazioni: l'immagine è la protagonista.

**Colori**
| Ruolo | Esadecimale |
|---|---|
| Sfondo | `#0C0C10` |
| Superficie | `#15151A` / `#202026` |
| Testo | `#F0F0F3` (secondario `#B3B3BC`) |
| **Accento (chiaro)** | `#B39FFF` |
| **Accento (pieno, usato nel logo)** | `#805DDF` |
| Stati | ok `#4AD496`, attenzione `#F1BF4E`, errore `#FD7273` |

Il viola ha un tono appena freddo; il grigio è «grafite con una punta di viola».

**Carattere**: Geist (variabile, libero da licenza, https://vercel.com/font). Titoli in peso 600–700, spaziatura
leggermente stretta.

**Logo attuale** (provvisorio): quadrato con angoli arrotondati (28 px, raggio 8), riempimento `#805DDF`, una **P** bianca
con un **3** piccolo in apice. Funziona come icona ma è un segnaposto: lettera + numero in un tondino, poco
riconoscibile. File: `frontend/public/favicon.svg`.

**Interfaccia**: schede in alto (Create, Gallery, Edit, Upscale, Queue), pannelli con bordi quasi invisibili,
angoli arrotondati 8–16 px, animazioni brevi e morbide.

## 4. Cosa ci serve da te

### A) Nuovo logo
- Deve funzionare **piccolissimo** (favicon 16 px, icona app iPhone 1024 px con angoli tagliati dal sistema) e grande.
- Idea di partenza: **P³**, con la P e l'esponente 3 integrati in un segno unico; si può anche giocare sulle tre «P»
  (Piko, Picture, Pipeline) o sulla pipeline come flusso. Libertà totale sulla forma, purché si legga come **P³**.
- Consegna: SVG (versione colore, versione bianca, versione nera), monogramma da solo e lockup con la scritta
  «Piko Picture Pipeline» in orizzontale; PNG 1024×1024 per l'icona app (senza angoli arrotondati, li applica iOS).
- Deve stare bene su sfondo scuro `#0C0C10` e su chiaro. Accento di riferimento `#805DDF`, ma se il logo chiede
  un'altra sfumatura, proponila.

### B) Motion graphics per storia Instagram
- **Formato**: 1080 × 1920 px (9:16), MP4 H.264, 30 fps, audio facoltativo (se c'è musica, libera da diritti).
- **Durata**: 8–15 secondi (una storia singola ne tollera fino a 60, ma resta breve e ripetibile in loop).
- **Zone di sicurezza**: lascia liberi circa 250 px in alto (nome profilo) e 340 px in basso (risposta/sticker);
  testi e logo dentro i restanti 1080 × ~1330.
- **Niente filmati né schermate della piattaforma.** Nessuna registrazione dell'interfaccia, nessun mockup dell'app, nessuna
  schermata. È un pezzo di **puro motion di brand**: deve essere bello da vedere anche senza sapere cosa sia il prodotto.
- **Idea di fondo** (la traduzione visiva di «dal nulla all'immagine»; scegli tu come):
  - una forma, un gesto o una luce che *prende forma* e diventa il logo P³;
  - il passaggio da caos/rumore a immagine nitida (grana, particelle o inchiostro che si ordinano), senza mostrare immagini del prodotto;
  - le tre «P» (Piko, Picture, Pipeline) che si incastrano nel segno finale.
- **Struttura indicativa**: 0–2 s gancio forte e immediato; 2–9 s trasformazione; 9–13 s il logo si compone e resta fermo
  quasi un secondo e mezzo con il nome; 13–15 s una riga di chiusura facoltativa. Cambia pure tutto se hai una proposta migliore.
- **Immagini**: se vuoi qualche frame «fotografico» o pittorico dentro l'animazione, dillo e le generiamo noi su misura
  (solo contenuti adatti a tutti). Ma non sono richieste: va benissimo tutto grafico.
- **Tono**: sicuro, essenziale, un po' magico, mai urlato. Movimenti con ease-out morbido, niente effetti da
  «tecnologia futuristica» scontata (nessuna griglia al neon, nessun circuito).
- **Testo in storia**: facoltativo e minimo. Italiano, frasi brevi, grandi (minimo ~56 px), contrasto alto. Il logo compare almeno 1,5 s. Se vuoi una riga finale, una proposta: «Le tue immagini. Sul tuo computer.»

## 5. Materiali

- Nessuna schermata né video dell'app: non servono e non vanno usati.
- Immagini di esempio: solo se le chiedi, le generiamo in 1024 × 1536 o 1536 × 1024.
- Font e icone: Geist; le icone dell'interfaccia sono Lucide (https://lucide.dev), tratto 2 px, angoli arrotondati.

## 6. Domande aperte (da decidere insieme)
- Il logo nuovo sostituisce anche il favicon e l'icona dell'app iPhone: ok?
- La storia serve a presentare il prodotto a un pubblico esterno o è solo un contenuto per il profilo? (cambia quanto il pezzo deve «spiegare»)
- Musica: proposta nostra o tua?

Contatto per dubbi su come funziona il prodotto e per eventuali immagini su misura: Vittorio.
