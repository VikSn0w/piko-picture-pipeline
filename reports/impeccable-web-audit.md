# Pony Studio — audit tecnico web con la rubrica Impeccable

Commit esaminato: `5f85193`. Preview locale della build, Chromium, risposte API e immagine sintetiche. Focus Create / Gallery / Revise, inclusa capability Masker simulata. Nessun deploy o modifica al frontend. Launcher Impeccable: Permission denied; detector e storage CLI non eseguiti. Nessun PRODUCT.md/DESIGN.md trovato in root o frontend.

## Score indicativo: 10/20 — interventi significativi

| Dimensione | Score | Evidenza |
|---|---:|---|
| Accessibilità | 2/4 | Gruppo radio senza navigazione con frecce |
| Performance | 2/4 | Le celle web puntano ai PNG originali anche se in lazy loading |
| Theming | 2/4 | Token di base con valori letterali ripetuti nei pannelli |
| Responsive | 2/4 | CTA fuori vista nel pannello mobile e tratto attivo dopo pointercancel |
| Integrità | 2/4 | Flusso coerente, ma incongruenze tra semantica e interazione e titolo da scaffolding |

**Integrità: non promossa per una rifinitura di rilascio.** L'identità dello studio è coerente; i limiti sono nella realizzazione dei controlli, non nella direzione visiva. Nessun risultato del detector attribuito alla CLI.

## Finding (0 P0, 3 P1, 2 P2, 1 P3)

- **P1 — Tratto non interrotto.** `MaskCanvas.tsx:175`, responsive. In Chromium, simulando `pointerdown → pointercancel → pointermove`, il canvas ha continuato a dipingere (alpha 255 sul nuovo tratto). Manca cleanup su annullamento/perdita del capture. Ripristinare la maschera dall'undo e ignorare pointer ID estranei. `/impeccable harden`.
- **P1 — Radio non operabili con frecce.** `RevisePanel.tsx:110`, accessibilità. Freccia destra da Repaint area lascia focus e selezione invariati. Usare radio nativi stilizzati oppure implementare navigazione e roving tabindex del pattern ARIA. `/impeccable harden`.
- **P1 — Originali nella griglia web.** `GalleryPage.tsx:117`, performance. `img.src` punta all'originale; lazy loading ritarda il download ma non lo riduce. Usare la route WebP per le celle, lasciando originali per viewer/export e gestendo placeholder/errori. `/impeccable optimize`.
- **P2 — Comandi Revise dispersi su mobile.** `App.css:840,889`, responsive. A 390×844, pannello 357 px utili / 1025 scrollabili, CTA raggiungibile dopo 668 px di scroll interno. Pulsanti maschera 33×29 px, sopra il minimo dimensionale AA ma sotto il target di usabilità 44×44. Tenere l'azione a portata di mano e allargare i controlli principali. `/impeccable adapt`.
- **P2 — Token parziali.** `App.css:641,657,848,852,873,885`, theming. Il colore secondario è ripetuto a mano nei pannelli, con rischio di divergenza durante il polish. Estrarre token semantici per testo secondario e superfici mantenendo il tema scuro. `/impeccable document`.
- **P3 — Titolo della scheda generico.** Titolo DOM `🐴 frontend`, integrità. Sostituire con Pony Studio per riconoscibilità. `/impeccable polish`.

## Positivi e limiti

Landmark `main`, struttura funzionale Create → Gallery → Revise, dialog nativo e fallback manuale per il Masker; nessun overflow orizzontale nel dialog osservato a 390 px. Contrasto del testo secondario misurato nel pannello Revise: 5,85:1. L'iniezione touch via CDP è andata in timeout: la riproduzione di pointercancel usa eventi DOM sintetici, non iPad/Pencil o dispositivi reali. Nessuna certificazione WCAG né profiling su rete reale.

## Azioni consigliate

1. `/impeccable harden`: input del canvas e tastiera.
2. `/impeccable optimize`: miniature per la galleria web.
3. `/impeccable adapt`: controlli e CTA di Revise su mobile.
4. `/impeccable document`: token semantici.
5. `/impeccable polish`: dettagli del rilascio, poi ripetere l'audit.
