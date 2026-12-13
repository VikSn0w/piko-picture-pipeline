# P³ — Design system (v2 · Liquid Glass)

Approvato da Vittorio. Sostituisce la v1 «giocosa» e la sezione «Identità attuale» di `docs/BRIEF-DESIGN.md`.
Il nome è **Piko Picture Pipeline (P³)**: «Pony Studio» non va più usato in nessun testo visibile.

## 1. Carattere del brand
Serio, premium, silenzioso. **Nero assoluto**, l'immagine generata è l'unica cosa a colori sullo schermo; i controlli
sono **vetro** che galleggia sopra le immagini. Il viola è l'unico accento; gli altri colori esistono solo come stati.
Movimenti morbidi e misurati, niente rimbalzi. Testi brevi, in inglese nell'interfaccia.
Parole chiave: *privato, locale, veloce, preciso, tuo*. Tagline: **«Freedom to generate.»**

## 2. Logo — «Moduli»
La P è costruita su una griglia di **5×7 moduli** arrotondati, il ³ su una griglia di **3×5** moduli più piccoli e
più chiari. Due rese:
- **Piatta** (file SVG qui sotto): favicon, UI piccola, stampa, README. È il riferimento.
- **Vetro** (moduli di vetro illuminati da viola, come nella storia): solo grandi dimensioni — splash, icona app, marketing. Si costruisce con la ricetta vetro del §6 o in Icon Composer.

| File | Uso |
|---|---|
| `logo/p3-mark-color-on-dark.svg` | Monogramma su fondi scuri (P `#805DDF`, ³ `#B39FFF`) |
| `logo/p3-mark-color-on-light.svg` | Monogramma su fondi chiari (³ `#5A3DB0`) |
| `logo/p3-mark-white.svg` / `-black.svg` | Monocromo |
| `logo/p3-mark-square-*.svg` | Varianti su quadrato 100×100 con margine (avatar, social) |
| `logo/p3-lockup-*.svg` | Orizzontale: monogramma + «Piko Picture Pipeline» (Unbounded 500, già in tracciati) |
| `logo/p3-mark-1024-transparent.png` | Raster del monogramma su trasparente |

Regole: area di rispetto **2 moduli**; sotto 24 px di altezza usa il favicon; non cambiare numero o posizione dei
moduli; il ³ è sempre più chiaro della P.

## 3. Icone
| File | Uso |
|---|---|
| `icons/favicon.svg`, `favicon-16/32/48.png` | Favicon disegnato sulla griglia 16 px. Sostituisce `frontend/public/favicon.svg` |
| `icons/apple-touch-icon-180.png`, `icon-192.png`, `icon-512.png` | Web app / PWA |
| `icons/app-icon-1024.png` | Icona app iPhone/iPad (piatta, fallback). Su iOS 26 va rifatta **a livelli in Icon Composer**: fondo nero, moduli come livello vetro, luce viola (lavoro per Giovanni) |
| `social/github-social-preview-1280x640.png` | Anteprima social del repo GitHub |

## 4. Colore
| Ruolo | Valore | Token |
|---|---|---|
| Sfondo app | `#000000` | `--bg` (era `#0C0C10`) |
| Superficie piena (sidebar, impostazioni) | `#0A0A0D` / `#131318` | `--surface`, `--surface-2` |
| Testo | `#F2F2F5` / `#C4C4CE` | `--text`, `--text-2` |
| **Accento** (unico) | `#805DDF` pieno · `#B39FFF` chiaro · `#5A3DB0` profondo | `--accent-fill`, `--accent`, `--accent-deep` |
| Stato ok / in corso | `#4AD496` | `--ok` |
| Rating / attenzione | `#F1BF4E` | `--warn` |
| Errore / elimina | `#FD7273` (su vetro `#FF8A8A`) | `--danger` |

Regole:
- Il viola si usa **solo** per: azione primaria (Generate), elemento selezionato o attivo, focus, logo.
- Verde, ambra e corallo **solo come stati** (job in corso, stelle, elimina/errore). Mai decorazione, mai sfondi.
- Una sola luce ambientale viola molto morbida dietro l'interfaccia (opzionale, `opacity ≤ .35`): dà profondità al nero e fa leggere il vetro anche dove non ci sono immagini.

## 5. Tipografia
Geist scartato (percepito come «font AI / starter Vercel»).

| Ruolo | Font | Dove |
|---|---|---|
| **Display** | **Unbounded** 500–700 | **solo** logo, H1 di pagina, titoli degli stati vuoti, splash, marketing |
| **Testo / UI** | **Bricolage Grotesque** 400–650 | tutto il resto: tab, bottoni, form, menu, testi |

- woff2 + licenze OFL in `fonts/`. Self-host, niente Google Fonts a runtime.
- Unbounded è larghissimo: mai bottoni, etichette o paragrafi; `letter-spacing: -0.02em … -0.03em`.
- Scala desktop: H1 Unbounded 600 26 px · H2 Bricolage 650 19 px · body Bricolage 400 15 px · small 13 px. Numeri: `tabular-nums`.

```css
@font-face{font-family:"Unbounded";src:url("/fonts/Unbounded-Variable.woff2") format("woff2");font-weight:200 900;font-display:swap}
@font-face{font-family:"Bricolage Grotesque";src:url("/fonts/BricolageGrotesque-Variable.woff2") format("woff2");font-weight:200 800;font-display:swap}
:root{
  --font: "Bricolage Grotesque", ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  --font-display: "Unbounded", "Bricolage Grotesque", ui-sans-serif, system-ui, sans-serif;
}
```

## 6. Liquid Glass — dove e come
**Dove:** solo sugli elementi che **galleggiano sopra le immagini**: topbar, barra del prompt (dock in basso), pannello
dettagli, menu, popover, toast, controlli del viewer. **Non** su liste, form lunghi, pagine di impostazioni: lì
superfici piene `--surface`.

**Regola di leggibilità (obbligatoria):** mai vetro completamente trasparente sotto il testo. Il vetro ha sempre uno
strato scuro (`rgba(14,14,20,.42)` o più): sopra un'immagine chiara altrimenti il testo sparisce (verificato sul mockup).

```css
:root{
  --glass-bg: linear-gradient(180deg, rgb(255 255 255 / .12), rgb(255 255 255 / .03)), rgb(14 14 20 / .42);
  --glass-blur: blur(26px) saturate(190%);
  --glass-shadow: inset 0 1px 0 rgb(255 255 255 / .38), inset 0 0 0 1px rgb(255 255 255 / .07), 0 12px 40px rgb(0 0 0 / .55);
}
.glass{
  background: var(--glass-bg);
  -webkit-backdrop-filter: var(--glass-blur); backdrop-filter: var(--glass-blur);
  box-shadow: var(--glass-shadow);
}
/* azione primaria / selezione: vetro tinto viola */
.glass-tint{
  background: linear-gradient(180deg, rgb(150 118 240 / .75), rgb(110 76 210 / .55));
  box-shadow: inset 0 1px 0 rgb(255 255 255 / .5), inset 0 0 0 1px rgb(255 255 255 / .12), 0 8px 30px rgb(128 93 223 / .45);
}
@supports not (backdrop-filter: blur(1px)){ .glass{ background: rgb(22 22 30 / .94); } }
@media (prefers-reduced-transparency: reduce){ .glass{ background: rgb(22 22 30); backdrop-filter: none; } }
```
- Raggi: pill per topbar, dock e bottoni (`999px`), 22–26 px per pannelli, 16 px per miniature.
- Il bordo «di luce» è solo il riflesso in alto (`inset 0 1px 0`), niente bordi colorati.
- Selezione miniatura in galleria: `outline: 2px solid var(--accent); outline-offset: 3px`.

## 7. Movimento
```css
:root{
  --ease: cubic-bezier(0.22, 1, 0.36, 1);  /* unico easing: uscita morbida */
  --dur-1: 140ms; --dur-2: 240ms; --dur-3: 420ms;
}
@media (prefers-reduced-motion: reduce){ *{animation-duration:1ms!important;transition-duration:1ms!important} }
```
- Niente rimbalzi né overshoot (`--ease-pop` della v1 è eliminato). Comparse: opacità + 8–16 px di salita + scala 0.98→1.
- **Loader:** griglia 3×3 di moduli di vetro che si accendono a spirale (una luce che passa), non uno spinner. Coda: un modulo per job, illuminato quando è in corso.
- **Stati vuoti:** monogramma a moduli in vetro, molto tenue, titolo Unbounded, una riga Bricolage, un'azione.
- Stelle: riempimento ambra con dissolvenza 200 ms, nessun pop.

## 8. Testi
- Nome completo: **Piko Picture Pipeline**; in topbar monogramma + «P³».
- `<title>`: «Piko Picture Pipeline». Meta description: «A private AI image studio that runs on your own GPU.»
- README: lockup in testa (`<picture>` con `-on-dark` / `-on-light`), tagline.

## 9. Materiali
- Mockup di riferimento della UI: `liquid-glass-mockup.png`.
- Storia Instagram (Liquid Glass): `P3-storia-glass-1440p60.mp4` (1440×2560, 60 fps, 31,5 s), sorgente
  `story/p3-story-glass.html` (canvas, `renderAt(t)`), audio `story/p3-story-glass-sfx.py` (sintetizzato, senza diritti).
- La storia v1 «giocosa» resta in `story/p3-story-source.html` solo come archivio.
- Rigenerare i file del logo: `make_brand.py` (fontTools).
