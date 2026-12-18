# Changelog

## 2026-12-18 — Nome accanto al logo

- Nella barra in alto il nome è «Piko Picture Pipeline» (Unbounded 500, 15 px) invece di «P³»; sotto i 1100 px resta solo il monogramma, come già su telefono (regola del §8 del design system). Il manifest PWA ha `short_name: "Piko"`. Il login già usava il nome intero. Solo frontend.

## 2026-12-18 — Creatore di personaggi

- **Start from an idea** (tab Personas, per le nuove schede): scrivi una frase e l'assistente (il Qwen3-4B del worker AI) propone nome, età, identity, body, outfit e avoid. Tutto resta modificabile; se i campi hanno già testo chiede conferma prima di sostituirli. Nuovo endpoint `POST /api/assisted/persona-drafts` e nuova operazione `persona` nel worker (`/leases/{id}/persona`). Un'idea che parla di minori è rifiutata prima del modello (filtro a elenco, non esaustivo).
- **Quattro candidati con il modello a scelta**: tutti e sei i checkpoint, con i loro parametri raccomandati e quattro seed diversi (la scelta viene ricordata). Il candidato che scegli diventa la reference e il suo seed finisce in «Best seeds».
- Contratto 1.33.0. Il worker AI va aggiornato e riavviato (a coda vuota).
- Provato in produzione: bozze del Qwen3-4B in circa 5 s per 4 idee nuove (JSON valido ogni volta, ruoli corretti; inventa qualche dettaglio e a volte sceglie un nome strano, per questo i campi restano modificabili) e un gattino cavaliere con Lustify v10 e Z-Image (entrambi usabili come reference). La coerenza del personaggio tra scene diverse non è stata provata.

## 2026-12-18 — Tab «Personas» e personaggi non umani

- **Nuova tab «Personas»**: elenco con miniatura della reference, editor completo (adulto o personaggio), duplica, elimina con conferma, «Use in Create» e gli ultimi render fatti con quella persona. L'editor che stava dentro Create è stato spostato qui: in Create resta il selettore con i pulsanti per inserire i segnaposto e il collegamento «Manage personas».
- **Personaggi non umani** (`kind: "character"`): animali, mascotte, creature, senza età. Gli adulti restano `kind: "person"` con età minima 18, ora imposta anche da un vincolo nella tabella.
- **`{outfit}`**: terzo blocco, per ciò che il personaggio indossa sempre. Vale anche nell'Import JSON.
- **Migrazione**: la tabella `personas` è ricostruita (provata su una copia del database vero: 3 persone intatte). Rollback: backup del database.
- **Barra in basso su telefono**: con sei voci Queue usciva dallo schermo (il padding di 16 px della versione glass vinceva su quello mobile). Corretto.
- Contratto 1.32.0. `age` può essere `null` solo per i personaggi.
- Non ancora fatto: il creatore guidato (idea in una frase, bozza dei blocchi con l'assistente, quattro candidati, scelta della reference).

## 2026-12-17 — Viewer: dettagli dell'immagine

- Aprendo un'immagine, accanto trovi il pannello «Details»: modello, dimensioni, seed, steps, CFG, sampler, clip skip, hires, LoRA con peso, tipo (upscale, revisione, edit), data e tempo, più prompt, negative e (con una persona) la scena scritta. Pulsanti per copiare seed, prompt e negative.
- Aperto di default; si chiude con un clic e la scelta è ricordata. Su schermi stretti va sotto l'immagine. Solo frontend: nessun cambio di contratto.

## 2026-12-16 — Video: movimento fluido, qualità del file, «Max motion», variazioni

- **Qualità del file:** i video sono ricodificati H.264 con CRF 12 (circa 5 Mbit/s invece di 1,5): il file pesa 3-4 volte di più (circa 4 MB per 4 s) e comprime meno la pelle. Il guadagno visibile non l'ho potuto confermare con un confronto automatico.
- **Smooth motion (32 fps):** interpolazione RIFE v4.25 (nodo nativo di ComfyUI, file da 21,6 MiB). Attiva di default nell'interfaccia; costa poche decine di secondi.
- **Max motion:** senza LoRA, 20 passi. Misurato sullo stesso clip: movimento più ampio, ma pelle meno nitida e circa 6 volte più lento (647 s contro 101 s per 4 s). Non è una qualità «superiore»: serve quando il movimento è il problema.
- **Versioni:** fino a 3 video con seed diversi in un colpo solo.
- Non fatto: upscale dei fotogrammi con RealESRGAN. Su 81+ fotogrammi a 3072×4608 la RAM non basta in un solo grafo; richiede un lavoro a blocchi.
- Contratto 1.31.0 (additivo).

## 2026-12-14 — Personas

- **Persona** (pannello in Create): schede di personaggi di fantasia adulti (nome, età ≥ 18, blocchi identità e corpo, «da non scrivere», seed migliori). Nel prompt `{identity}` e `{body}` si espandono lato server; il job salva il prompt espanso e la scena originale. Pulsanti per inserire i segnaposto. Anche nell'Import JSON: `"persona": "<nome o id>"` per job o in testa. Contratto 1.30.0 (additivo).
- Viewer dei video: mostra il **Movement** usato (con «Copy»), durata, fps, qualità, seed e l'immagine di partenza. Sotto il campo Movement di Animate, tre suggerimenti.
- L'elenco dei personaggi nell'Import si aggiorna ogni volta che il pannello si apre.

## 2026-12-14 — Animate con Wan 2.2 14B

- Il modello video passa dal 5B al **14B** (due esperti con LoRA a 4 passi): sul caso difficile (corpo in rotazione con una mano sul corpo) il 5B sfaldava il corpo e fondeva la mano nella pelle, il 14B tiene anatomia e pelle per tutti i 5 s. 16 fps; circa 2 minuti per 5 s.
- Il 5B (e il suo VAE) sono stati cancellati dal nodo GPU. Contratto 1.29.0 (additivo: cambia solo `fps`).

## 2026-12-14 — CyberRealistic Pony ritirato

- Rimosso `cyberpony` (file da 6,5 GB cancellato dal nodo GPU, profilo, lista del web, guida e hash). Lo storico resta leggibile. Contratto 1.28.0 (**non additivo**: il modello ora dà 422).

## 2026-12-14 — Da immagine a video

- **Animate** nel viewer della Gallery: si descrive il movimento, si sceglie durata (2-5 s) e qualità, e dall'immagine nasce un video MP4 (Wan 2.2 TI2V 5B, 24 fps). L'immagine resta; il video è un elemento nuovo con badge, miniatura (primo fotogramma), player nel viewer, stelle, cestino e raccolta «Videos».
- Spento di default: `PONY_ENABLE_VIDEO=1`. Massimo 2 video in coda per utente. Contratto 1.27.0 (additivo, `API_CONTRACT.md`).
- Misure su RTX 4090: 3 s a 576×1024 in 75 s, 5 s a 704×1280 in 126 s. Modelli: ~17 GiB in più sul nodo GPU.

## 2026-12-13 — Import da JSON

- Pannello **Import from JSON** in Create: si incolla un testo (o si trascina un file `.json`) con più generazioni, si vede una riga per job con gli errori spiegati (modello sconosciuto, dimensione non valida, LoRA non installata…) e si accodano i job validi in un solo batch. Nessun endpoint nuovo: usa `POST /api/generate/batch`, che rivalida tutto sul server.
- Formato: una lista di job, oppure `{"seed": "random" | "same", "seed_value": 123, "jobs": [...]}`. `random` (predefinito) dà a ogni job un seed diverso, `same` lo stesso a tutti (per confrontare). Solo `prompt` è obbligatorio; il resto prende i valori raccomandati del modello. Fino a 100 job.

## 2026-12-13 — Passata di design e accessibilità (audit + polish)

Misurata sul render reale (desktop 1440 px e telefono 390 px, tutte e cinque le pagine), non a occhio.
- **Telefono:** la barra superiore non entrava (722 px in 390) e **ogni pagina scorreva in orizzontale di 332 px**. Sotto i 900 px le schede passano in una barra in basso con icona ed etichetta (area sicura iPhone inclusa), la barra in alto tiene logo, GPU e account. Le collezioni della Gallery diventano una sola riga scorrevole invece di un muro di 290 px prima della prima immagine.
- **Accessibilità:** ogni pagina ha ora un titolo `h1` per gli screen reader; i controlli piccoli (interruttori, «Negative prompt», chiusura delle note) hanno almeno 28 px di area; con «riduci movimento» restano colore e opacità e spariscono solo i movimenti (prima azzerava ogni transizione). Contrasto e focus da tastiera verificati: nessun testo sotto 4,5:1, focus visibile su tutti i tab stop.
- **Token:** il bianco sul riempimento d'accento era scritto a mano in quattro punti, ora è `--on-accent`.

## 2026-12-13 — Fix automatico dei volti (facoltativo, spento di default)

- Interruttore «Fix faces automatically» in Create e in Edit: a immagine finita, e solo a GPU libera, SAM 3 trova il volto e una ripittura di dettaglio lo rifà **una volta**, come immagine separata (l'originale resta). Spento di default perché consuma GPU; la scelta è per dispositivo; l'interruttore non compare se il server non ha l'Image Masker.
- Niente cicli: una passata per immagine, massimo 4 immagini per job, solo job delle ultime 24 h, riprova ogni 20 s e rinuncia dopo 15 min se la GPU è occupata. Nessun volto trovato = niente. `PONY_DISABLE_AUTOFIX=1` lo spegne dal server. Contratto 1.26.0.
- Provato sul vero ComfyUI: generazione Lustify v10 → volto trovato → ripittura completata, un solo figlio, nessuna cucitura.

## 2026-12-13 — Ricette, confronto tra modelli e prima/dopo negli edit

- **Recipes** (pannello in Create): salva il modello, la dimensione, gli step, il sampler, le LoRA e il prompt attuali con un nome e riapplicali con un clic; un nome già usato aggiorna la ricetta. Il seed non si salva. Contratto 1.25.0.
- **Compare models** (pannello in Create): da 2 a 4 checkpoint sullo stesso prompt e lo stesso seed, ognuno con i propri step e sampler raccomandati; le immagini arrivano insieme in Gallery, raggruppate sotto il prompt. Sono job normali, nessun endpoint nuovo.
- **Before/After** anche per gli edit: nel viewer il cursore mette a confronto la foto originale e il risultato.

## 2026-12-13 — Cestino, backup automatici, avviso GPU e note discrete

- **Cestino:** cancellare un'immagine la sposta in `data/trash` per 7 giorni; in Gallery → **Trash** si ripristina o si elimina per sempre (con conferma in linea, senza finestre). Per questo sono sparite le finestre «Permanently delete…». I file scaduti si cancellano da soli. Contratto 1.24.0 (cambia la semantica del delete: il file resta 7 giorni sul server).
- **Backup del database:** una copia verificata ogni 24 h in `data/db-backups` (7 giornaliere + 4 settimanali), fatta dall'app stessa con l'API di backup di SQLite: nessun timer systemd nuovo sulla macchina APP. `GET /api/health` dice se la GPU è raggiungibile e se l'ultimo backup è fresco.
- **GPU irraggiungibile:** una riga discreta sotto la barra, solo dopo 8 s offline («i lavori restano in coda e partono da soli»); niente finestre.
- **Avvisi d'uso:** solo note piccole e richiudibili (per ora quella sulle foto nella pagina Edit); non bloccano nulla e una volta chiuse non tornano su quel dispositivo.

## 2026-12-13 — Edit: «Keep a face» (la persona resta riconoscibile)

- Nei primi edit «foto del 1890» il volto derivava (uomo più vecchio, baffi diversi). Due leve, provate su 6 immagini: **descrivere il volto nell'istruzione** (età, sopracciglia, baffi, «keep his face the same») e un **secondo riferimento con un primo piano** del viso. Insieme riportano età, sopracciglia, baffi e direzione della testa a quelle dell'originale. Nuova sezione **Keep a face** nella pagina Edit (scegli o aggiungi un primo piano). Contratto 1.23.0, additivo. Il volto resta un'approssimazione, non un clone; un selfie frontale e nitido funziona meglio.

## 2026-12-12 — Edit: modifica una foto con un'istruzione (Klein)

- Nuova scheda **Edit**: carichi o trascini una foto (o la scegli tra le recenti, o dalla Gallery col pulsante a matita), scrivi cosa cambiare e ottieni la stessa foto modificata, con 1–4 variazioni e una LoRA opzionale. Provato su un ritratto 1024×1536 con tre istruzioni (cambia maglia, sostituisci lo sfondo con una spiaggia, rendilo notturno): tutte seguite, persona, posa e inquadratura identiche, circa 8 s ciascuna. Risultati in «Recent edits» con prima/dopo, in Gallery sotto «Edits». Contratto 1.22.0, additivo. Limite noto: per le modifiche grandi (spostare soggetti, cambiare molto la posa) Klein è meno affidabile.

## 2026-12-12 — Character: la stessa persona in scene diverse (Klein)

- Nuovo selettore **Character** nella pagina Create (con Klein) e pulsante **Use as character** sulle schede della Gallery: salva l'immagine come riferimento, passa a Klein e precompila «The same woman». Klein riceve l'immagine come riferimento di edit (`ReferenceLatent`, ~1 MP). Provato con un volto frontale in 4 scene (cucina, spiaggia, auto, nudo con LoRA SNOFS): caschetto, forma del viso e corporatura restano riconoscibili (circa 6–7 su 10 a occhio), non è un clone: i capelli escono più chiari e il volto un po' più maturo; con un riferimento a viso piccolo e di tre quarti la coerenza era peggiore. Un riferimento frontale e nitido funziona meglio. Contratto 1.21.0, additivo.
- Il controllo sul ComfyUI vero ha trovato un parametro obbligatorio (`resolution_steps` di `ImageScaleToTotalPixels`) che i test non potevano vedere: ora c'è.
- Lustify v10 non entra in questo meccanismo: è un modello da generazione senza ingresso per riferimenti, e per una LoRA di personaggio servirebbe un addestramento che su quell'architettura (DiT da 12B) non è stato verificato.

## 2026-12-12 — Upscale + detail

- **Add detail** nella scheda Upscale (con forza regolabile) e pulsante **2+** nella Gallery: dopo RealESRGAN, raffinamento a tasselli con un checkpoint SDXL (Lustify v9 di default). Misurato su un ritratto 1024×1536 portato a 2048×3072 (12 tasselli, 45–70 s): orecchino e identità restano, pelle e ciglia più naturali; il guadagno è moderato. Provato anche con Lustify v10 «Turbo»: a forza 0,15–0,22 lascia macchie rossastre (1–2 step effettivi), a 0,35 cambia la persona, quindi i modelli distillati sono esclusi. Giunture evitate sfumando ogni tassello solo verso quelli già fatti. Contratto 1.20.0, additivo.

## 2026-12-12 — Detail pass (viso e mani) e nuovo nome

- **Redraw at full detail** nel pannello Revise: ritaglia ogni area della maschera con contesto, la ridipinge ingrandita a ~1024 px e la incolla con bordo sfumato. Provato con Lustify v10 su un viso di ~240 px: pelle, lentiggini e occhi molto più ricchi, stessa persona, spalla e sfondo intatti (con un inpaint normale alla stessa forza il guadagno è minimo). Pulsanti **Face / Hands / Eyes** a un clic: chiedono la maschera a SAM 3 e la applicano. Solo nodi core di ComfyUI. Contratto 1.19.0, additivo (`detail` nella richiesta, `detail_boxes` nelle impostazioni).
- **Piko Picture Pipeline** (P³): cambiati nome visibile, titolo, favicon e logo. Unit systemd, percorsi, chiavi di localStorage e variabili `PONY_*` restano invariati.

## 2026-12-12 — Barra «Batch progress» che non spariva

- `batch_progress` (WebSocket) restituiva l'ultimo batch dell'utente anche a lavoro finito, quindi la striscia «Batch progress 4/4» restava visibile fino al batch successivo; ora vale quanto scritto nel contratto: c'è solo finché il batch ha job in coda o in corso, poi è `null`. Con i batch che il web crea per ogni generazione da più immagini il difetto si vedeva sempre. Il web nasconde la barra anche da solo se `finished >= total`. Nessun cambio di formato.

## 2026-12-12 — Upscale di immagini proprie

- **Scheda «Upscale»**: trascina o scegli fino a 8 immagini (PNG/JPEG/WebP, fino a 2,1 MP ciascuna, circa 1448x1448), scegli 2× o 4× e il RealESRGAN le ingrandisce senza generare nulla. I risultati compaiono in «Recent upscales» (apri, scarica) e in Gallery → Upscales. Le anteprime di caricamento sono immagini `data:` generate dal canvas (la CSP non ammette `blob:`). Nuova route `POST /api/upscale`, contratto 1.18.0, additivo. Il file caricato vive in `data/uploads/` solo finché il job è attivo, poi viene cancellato.

## 2026-12-12 — Rimossi RealVisXL V5.0 e Juggernaut XL v9

- Tolti da `config.MODELS`, `PROFILES`, `ModelId`, dal worker (`ai-worker/server.py`) e dal selettore di Create. Contratto 1.17.0: chi invia `realvis`/`juggernaut` riceve 422. I 14 job storici (17 immagini) restano in Gallery con il loro nome e i loro tag; «Reuse settings» di uno di essi passa a Lustify 10 con i suoi parametri e lo segnala. File rimossi dal fisso (`models/checkpoints`): `RealVisXL_V5.0_fp16.safetensors` (6,9 GB) e `Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors` (7,1 GB); recuperabili da Hugging Face. I test dei profili «foto» ora usano Lustify.

## 2026-12-12 — FLUX.2 [klein] 9B

- **Nuovo modello `klein`** (FLUX.2 [klein] 9B, distillato, 4 step, CFG 1, euler/simple). File: transformer 18,2 GB dal repository ufficiale `black-forest-labs/FLUX.2-klein-9B` (rev. `1498bcb8`), text encoder Qwen3-8B fp8 (8,7 GB) e VAE Flux 2 da `Comfy-Org/flux2-klein-9B` (rev. `1138ce88`); SHA-256 verificati contro quelli pubblicati da Hugging Face. Licenza 9B non commerciale (uso privato). Nuovo `latent` per famiglia in `config.SEPARATE_LOADERS` (Flux 2 usa `EmptyFlux2LatentImage`). Provato sulla 4090 con il grafo dell'app: 44 s a freddo, ~3,6 s a caldo a 1024x1536, ~7,7 s con hires 1,5x. Il suo addestramento ha filtrato alcuni tipi di contenuto: con le LoRA il risultato cambia, vanno provate.
- **LoRA Klein installate** sul nodo GPU (`models/loras`, prefisso `klein9b_`): due LoRA di terzi, SHA-256 uguali a quelli di HF. Prova a 3 seed (1024x1536, peso 1): cambiano in modo netto il risultato rispetto a Klein puro; una delle due dà più aderenza al prompt di Lustify v10 su inquadratura e volto, Lustify v10 resta migliore su luce (una sola scena, tre seed).
- Contratto 1.16.0, additivo. Il worker (`ai-worker/server.py`) accetta `klein` nel Prompt Generator.

## 2026-12-12 — Filtri della Gallery lato server

- **Visibilità, voto e ordine** (`visibility`, `rating`, `sort` su `GET /api/generations/history`) ora si applicano sul server a tutta la cronologia, non solo alle pagine già caricate: «Hidden», «5 stars» o «Highest rating» trovano anche le immagini più vecchie, e il totale è giusto. Contratto 1.15.0, additivo (il default `visibility=all` lascia invariati i client esistenti).
- Le tre scelte sono fisse finché non le cambi a mano: restano salvate sul dispositivo (`pony-studio.gallery.view`) e tornano al prossimo accesso. Nessuna migrazione.
- **Nuovo design** (barra superiore, Geist, token oklch, Create/Gallery/Queue/viewer/login rifatti); build in `frontend/dist`, rollback in `frontend/dist.bak-pre-ui`.

## 2026-12-11 (dodicesima iterazione — checkpoint fotorealistici)

- **RealVisXL V5.0 e Juggernaut XL v9** nella lista dei checkpoint
  (Create, filtro Gallery, Prompt Generator). Nuovi profili: persone a
  parole, nessun tag Danbooru/score, sampler e negative dalle model card
  (RealVis: DPM++ SDE Karras, 30 step; Juggernaut: DPM++ 2M Karras, 35 step,
  CFG 5, negative minimo). Il negative include il filtro del modello, come WAI.
- **Interruttore «Safe defaults»** nel Prompt Generator (acceso di default,
  ricordato nel browser). Spento: niente tag di filtro nel
  negative, e il worker non filtra i contenuti adulti del brief. Vale per
  tutti i checkpoint.
- **Z-Image Turbo** (Tongyi-MAI, Apache-2.0) come quinto modello: non è un
  checkpoint SDXL ma DiT 6B con text encoder Qwen3-4B e VAE separati
  (`z_image_turbo_bf16`, `qwen_3_4b`, `ae`, revisione Comfy-Org `6fc90a3b`).
  Workflow dedicato per generazione, img2img e inpaint (`comfyui.loaders`),
  8 step, cfg 1, euler/simple, prompt in linguaggio naturale. Il negative
  non ha effetto a cfg 1, e il Prompt Generator non aggiunge un default safe.
- **Gallery rifatta**: barra laterale con collezioni automatiche (modelli, soggetti, stile, formato, come è stata fatta, funzioni, contenuto) combinabili tra loro, ricerca in alto su prompt/modello/note/tag, griglia più grande, tag cliccabili su ogni immagine. I tag sono automatici (`backend/services/tags.py`): impostazioni del job + parole chiave del prompt, senza AI e senza GPU. Il tag `content:nsfw` viene dalle parole chiave del prompt; il filtro dei contenuti sensibili è Hide (default) / Blur / Show, per dispositivo. Nuove tabelle derivate `job_tags` e `job_tag_index` (rollback: `DROP TABLE job_tags; DROP TABLE job_tag_index;`, si ricostruiscono da sole).
- **Selezione multipla in Gallery**: «Select» → spunte sulle immagini, «Select all shown», Hide / Show / Delete su più immagini in una volta (conferma per l'eliminazione), nuova route `POST /api/gallery/bulk`. Le immagini nascoste da un filtro escono dalla selezione.
- **Gallery live**: le nuove generazioni compaiono in Gallery senza ricaricare la pagina (il feed live le aggiunge alla cronologia già caricata; prima la cronologia si leggeva una volta sola).
- **Lustify v10 (Krea 2)**: finetune di Krea 2 Turbo (DiT da 12B, encoder Qwen3-VL 4B, VAE Qwen-Image), 8 step, CFG 1, euler/simple, da 1024 px per lato in su; prompt in frasi, nessun negative. Nuovo workflow in `comfyui.SEPARATE_LOADERS` (Krea 2 porta già il suo sampling shift). File INT8 (13,1 GB) da un mirror HF, SHA-256 identico a quello pubblicato su Civitai; text encoder FP8 e VAE dal repository ufficiale Comfy-Org/Krea-2 con hash verificato. Provato con 2 render reali (36 s a freddo, 6 s a caldo, 1024x1536).
- **Cambio di checkpoint**: Create applica steps, CFG, sampler e scheduler raccomandati del nuovo modello (prima restavano quelli del precedente: Z-Image Turbo con CFG 3,5 e 30 step, ad esempio, dà risultati sbagliati). Un test verifica che la tabella del frontend coincida con i profili del backend.
- **Lustify ZENITH v9 e CyberRealistic Pony v18**, **LoRA** (fino a 4, con peso), **clip skip** e **hires fix** in Create. Lustify v10 «Krea 2» non è SDXL (file da 12-26 GB, altra architettura): non è collegato. Il file di Lustify viene da un mirror su Hugging Face e coincide per SHA-256 con quello pubblicato dall'autore su Civitai (1a3abf0b…); CyberRealistic Pony dal repository ufficiale dell'autore. Sul fisso ci sono 4 LoRA per Z-Image Turbo (vista posteriore, ano, vulva, divaricazione) prese da un mirror di terzi (`Sentinel7/z-image`): non verificate. Il clip skip di Pony non cambia (resta 1 se non lo scegli).
- **Sampler `res_multistep`** selezionabile in Create (generazione e immagine di partenza). Provato su Z-Image a 8 e 6 step contro euler: immagini pulite, stessi tempi (3,0 s contro 3,2 s; 2,3 s a 6 step). Nessun profilo lo usa di default.
- **Negative dinamico**: oltre al negative base del profilo e alle esclusioni scritte nel brief, il backend aggiunge difetti tipici della scena con regole fisse (anatomia se ci sono persone, mani solo se la scena le usa, stile opposto, persone se non ce ne sono; mai ciò che il prompt positivo chiede). Z-Image non scrive negative (cfg 1). Provato un modello da 4B che li inventasse: contraddiceva il brief (escludeva «text» per un cartello con scritta), quindi non gli è lasciato.
- **Caricamento del modello visibile**. Prompt Generator, valutatore, correttore di prompt e Masker mostrano i passi reali (attesa GPU → liberazione VRAM → caricamento del modello → inferenza) con tempo trascorso, da `GET /api/assisted/status` e dal nuovo campo `stage` di `/health` del worker. In generazione il pannello distingue «Encoding prompt» e «Loading model into the GPU»: misurato su 4090, Z-Image a freddo spende ~17 s nel text encoder e ~25 s a caricare il modello prima del primo step, SDXL ~3 s e ~12 s.
- **Fix**: «AI worker returned an invalid response» con Z-Image: lo schema di risposta del Prompt Generator non ammetteva lo scheduler `simple`. Ora c'è un test che valida ogni profilo contro lo schema reale.
- **Prompt discorsivo per Z-Image**: il Prompt Generator compone frasi (soggetto e dettagli, ambientazione, inquadratura e luce, stile) dagli stessi campi del brief, senza chiamate extra al modello. Le due varianti cambiano ancora una sola cosa. Il worker non cambia.
- **Prima di ogni chiamata all'AI worker** il backend scarica i modelli di
  ComfyUI dalla VRAM (`/free`, coda già verificata vuota): Z-Image residente
  occupa ~13 GB e il worker rispondeva 503 «Not enough GPU memory». Il
  render successivo ricarica ciò che serve.
- Elenco dei checkpoint unico lato frontend (`services/checkpoints.ts`) e
  un test che fallisce se backend, profili e worker divergono.

## 2026-12-11 (undicesima iterazione — libreria immagini, confronto valutazioni)

- **Libreria immagini di partenza:** «Recent images» in Create elenca le
  ultime 8 caricate (`GET /api/references`); si riusano con un clic e si
  cancellano da lì (non se un job attivo le usa). «Deselect» non cancella più.
- **Confronto delle valutazioni:** per una revisione di un'immagine già
  valutata, il pannello mostra «Original 6/10 → now 8/10» e le categorie
  cambiate. Non valuta nulla da solo; punteggi indicativi.
- **Revise:** «Mask expansion» (0–64 px) e preset «Remove object».

## 2026-12-10 (decima iterazione — riferimento, budget, Masker)

- **Parti da un'immagine:** carica un file (o «Use as base» dalla Gallery) e
  genera in img2img con intensità regolabile. Upload privato, senza
  metadati, entro 1536×1536; 20 per utente. Vedi `API_CONTRACT.md` 1.3.0.
- **Budget di generazione** a 8,39 MP totali per job (misurato sulla 4090:
  2048×1024×4 ha un picco di 22,3 GiB su 24). Il 422 riporta i numeri; il
  form limita il batch alla risoluzione scelta.
- **Valutatore → Prompter:** dal pannello di valutazione, «Suggest prompt
  fixes» propone modifiche di tag al prompt (poche rimozioni, aggiunte
  positive/negative) in base ai problemi trovati. Anteprima: non accoda
  nulla; «Use in Create» copia i prompt nel form. Vedi contratto 1.4.0.
- **Image Masker** attivo (`PONY_ENABLE_IMAGE_MASKER=1`); il worker AI
  espone `/segment` con SAM 3.

## 2026-12-10 (nona iterazione — prompter per checkpoint, negative in Revise)

- Il Prompt Generator non chiede più al Qwen 4B di scrivere il prompt
  finale: estrae i fatti del brief in campi (persone per genere, soggetti,
  dettagli, azione, ambientazione, ora/meteo, inquadratura, luce, tecnica)
  e `backend/services/model_profiles.py` compone il prompt secondo la
  scheda ufficiale del checkpoint. Pony: prefisso `score_9…score_4_up`,
  `source_*`, `rating_safe`, nessun negative di qualità. WAI v17: tag
  danbooru + `masterpiece, best quality, amazing quality`, negative
  ufficiale con il filtro. Entrambi Euler a, 25 step, preset SDXL.
- Tag di conteggio (`1girl, solo`, `no humans`) derivati dai numeri; tag di
  controllo scritti dal modello rimossi; varianti che cambiano solo la luce
  o solo l'inquadratura; tecnica chiesta nel brief (acquerello, olio, …)
  imposta in modo deterministico.
- Verificato sulla 4090 con 5 brief IT/EN: prima il genere si perdeva,
  "senza persone" produceva `1girl` e le varianti si contraddicevano; ora
  no. Restava "acquerello" → `acrylic`, corretto con la regola sulla
  tecnica. 4,5–7 s per proposta.
- Verificato e scartato: aggiungere `CLIPSetLastLayer(-2)` per Pony. In
  ComfyUI l'encoder SDXL usa già il penultimo layer; A/B stesso seed quasi
  identico.
- Revise: campo negative prompt (ereditato dalla sorgente, modificabile o
  svuotabile).
- Contratto 1.2.0 (additivo): `suggested_params.width/height`,
  `euler_ancestral`.

## 2026-12-09 (ottava iterazione — Image Corrector manuale, contratto 1.1.0)

- In produzione: backup `pre-corrector-094509`, restart con 0 job attivi,
  migrazione applicata (45 job e 47 immagini invariati), fd stabili (17).

- `POST /api/generations/{id}/revise` (img2img / inpaint) e
  `GET /api/generations/{id}/revisions`. Le revisioni sono job derivati
  nella stessa coda: stati, progressi ed ETA invariati; l'originale non si
  tocca mai.
- Inpaint con `SetLatentNoiseMask` (Pony/WAI non sono checkpoint da
  inpainting) e composizione finale sull'originale con maschera sfumata:
  verificato su ComfyUI reale, differenza fuori dalla maschera = 0.
- Limiti anti-loop: 5 livelli di revisione, 4 revisioni attive per utente,
  denoise img2img ≤ 0,9, sorgente ≤ 2048×2048.
- Migrazione additiva: colonne `parent_job_id`, `mask_image` e indice
  `generations_parent`. Maschere in `data/masks/`, non servite via HTTP.
- UI: "Revise" nel visualizzatore (editor di maschera con pennello, gomma,
  undo/redo anche da tastiera, sfumatura), Before/After a tendina, striscia
  delle revisioni, etichette in galleria e in coda.
- Corretto durante il collaudo: `sigma` di `ImageBlur` oltre il massimo di
  ComfyUI (10) con sfumature > 20 px.

## 2026-12-09 (settima iterazione — Image Evaluator in produzione, Qwen3-VL-4B)

- In produzione con `PONY_ENABLE_IMAGE_EVALUATOR=1` (drop-in `assisted.conf`).
  Prova reale su copia del DB: 200 in 9,6 s via HTTP e nel browser; riserva
  rilasciata, worker di sistema tornato a ~0,5 GB di VRAM. Restart con 0 job
  attivi, fd stabili (16).

- Worker: endpoint `/leases/{id}/evaluate`, stesso lease e stessa coda GPU
  del Prompt Generator. Scelto il 4B e non l'8B: con ComfyUI che tiene ~8 GB
  residenti, l'8B in BF16 (17,5 GB) non entra nei 24 GB.
- Backend: tabella `image_evaluations` (separata da `image_gallery`, quindi
  dalle stelle), `POST/GET /api/assisted/evaluations`, capability
  `image_evaluator`, flag `PONY_ENABLE_IMAGE_EVALUATOR=1`.
- UI: pannello "Automatic evaluation" nel visualizzatore immagini.
- Verificato sulla 4090: aderenza 9/10 col prompt originale, 3/10 con un
  prompt sbagliato; 4–19 s. Trovato e corretto un difetto che lasciava ~9 GB
  di VRAM riservati dopo ogni valutazione (ora +0,5 GB, solo contesto CUDA).
- Fixture dei test spostate in `backend/conftest.py`.

## 2026-12-09 (sesta iterazione — Prompt Generator in produzione)

- Deploy del backend con `POST /api/assisted/prompts` attivo (drop-in
  `~/.config/systemd/user/pony-studio.service.d/assisted.conf`, rimuovibile
  per disattivarlo) e pannello "Prompt assistant" nella pagina Create.
- Worker Qwen3-4B sul nodo GPU come servizio di sistema `pony-ai-worker.service`
  (parte al boot); tunnel `pony-ai-worker-tunnel.service` 18189 → 8189 sul
  macchina APP. Entrambi solo loopback.
- Verificato: fumo-test su copia del DB con proposta reale via HTTP (Bearer)
  e via browser (cookie + CSRF), 8,7 s; riserva GPU rilasciata, nessun job
  accodato. In produzione: 0 job attivi al restart, fd stabili (16-18).

## Assisted Prompt Generator (dettagli tecnici)

- Anteprima `POST /api/assisted/prompts`: opt-in, autenticata, validata e
  senza invio automatico alla coda immagini.
- `GET /api/assisted/capabilities`: discovery in lettura, con versione
  dello schema e stato di configurazione; non interroga il nodo GPU.
- Il dispatcher condivide il lock di ammissione; la riserva remota è
  persistente e viene rilasciata solo dopo conferma del worker.
- Le migrazioni SQLite si eseguono all'avvio dell'app, non all'import.
  I test di autenticazione usano un database temporaneo e non avviano
  i worker collegati a ComfyUI o alla telemetria di produzione.

## 2026-12-09 (quinta iterazione — API contract per client nativo + token auth)

### Added
- **Autenticazione a token per client nativi** (`backend/auth.py`):
  nuova tabella `api_tokens` (stesso principio delle sessioni: solo
  l'hash SHA-256 è salvato). `POST /api/auth/tokens` scambia
  username+password per un bearer token di lunga durata (1 anno,
  revocabile singolarmente), pensato per il client iOS/iPadOS di
  Giovanni. `GET /api/auth/tokens` elenca i propri token (mai il valore
  grezzo), `DELETE /api/auth/tokens/{id}` revoca un dispositivo
  singolarmente. La disabilitazione di un account ora revoca anche i
  token, non solo le sessioni cookie.
- **Esenzione CSRF per il flusso a token**: `require_csrf()` salta il
  controllo quando la richiesta porta `Authorization: Bearer` — un
  bearer token non è mai allegato automaticamente da un browser (a
  differenza di un cookie), quindi è immune al CSRF per costruzione. Il
  client nativo non deve mai fingersi un browser.
- `current_user()`/`ws_current_user()` ora risolvono sia cookie di
  sessione (web) sia bearer token (nativo) in modo trasparente, stesso
  comportamento per tutte le route esistenti — zero modifiche al
  frontend web.
- **`API_CONTRACT.md`**: contratto API versionato (1.0.0) per Giovanni —
  autenticazione nativa, stati dei job, forma di ogni risposta con
  esempi JSON reali, eventi WebSocket, paginazione galleria, convenzione
  sui codici di errore, routes admin. Include `openapi.json` esportato
  dallo schema FastAPI reale (22 route).

### Verified
- 12/12 test automatici (3 nuovi: login/uso/revoca token, esenzione
  CSRF per Bearer, revoca token alla disabilitazione account).
- Fumo-test completo su copia della produzione: login cookie (web) e
  login token (nativo) in parallelo sullo stesso utente, una richiesta
  di scrittura via Bearer senza alcun header CSRF accettata, un job
  creato "da iOS" visibile nella stessa coda condivisa nel browser web
  in tempo reale via WebSocket.
- Deploy in produzione: nessuna generazione attiva al momento del
  restart, fd stabili (17-18) dopo il deploy.

## 2026-12-09 (quarta iterazione — paginazione galleria + split App.tsx)

### Added
- `services/gallery.history(user_id, limit, offset)` e
  `GET /api/generations/history`: cronologia job terminati paginata,
  separata dal feed WebSocket live (ridotto da un cap di 100 a 20 job
  recenti — i job attivi restano illimitati, la coda è singola e globale
  quindi non è mai un problema di scala).
- Split di `frontend/src/App.tsx` (1026 righe) in `types.ts`,
  `services/api.ts`, `hooks/{useLiveQueue,useGalleryHistory}.ts`,
  `components/{Sidebar,ProgressPanel,CreatePage,GalleryPage,QueuePage,
  ImageViewer,ImageControls}.tsx`. `App.tsx` ridotto a un orchestratore
  di ~230 righe.

### Verified
- 10/10 test automatici (1 nuovo: paginazione, esclusione job attivi
  dalla cronologia).
- Build frontend pulita, zero errori TypeScript.
- Fumo-test completo su copia della produzione (25 job reali): login,
  conteggio paginato in Gallery, rating sincronizzato tra griglia e
  lightbox, Queue, Create — verificato con screenshot reali del browser.
- Deploy in produzione: nessuna generazione attiva, fd stabili.

## 2026-12-09 (terza iterazione — login wall attivato + split architetturale)

### Added
- **Login wall attivato in produzione**: `auth_enabled=true`. Verificato
  prima che non ci fossero generazioni attive, admin loggato con successo,
  isolamento confermato in produzione (401 senza sessione, dati corretti
  con sessione).
- Split di `backend/generation.py` (1176 righe) in moduli più piccoli:
  `config.py` (path/endpoint condivisi), `state.py` (stato mutabile
  condiviso: `gpu_state`, `progress_data`, `missing_since`), `database.py`
  (`connect()` + tutte le migrazioni SQL consolidate), `models.py`
  (Pydantic), `services/comfyui.py` (workflow ComfyUI, coda, telemetria),
  `services/gallery.py` (persistenza job, galleria, stima batch),
  `routers/generations.py` e `routers/images.py` (route HTTP/WS).
  `generation.py` è ora uno shim che ri-esporta solo i nomi che `main.py`
  già importava — **zero modifiche a `main.py`**.

### Fixed (durante lo split)
- Bozza iniziale tentava un trucco `__setattr__` a livello di modulo per
  mantenere compatibile `generation.DB = ...` nei test: non funziona,
  Python (PEP 562) supporta `__getattr__` a livello di modulo ma non
  `__setattr__`. Risolto migrando i test a puntare `backend.config.DB`/
  `OUTPUT` direttamente, con tutti i moduli del backend che leggono questi
  valori via *attribute access* (`config.DB`), mai `from config import DB`,
  cosa che li renderebbe immuni a riassegnazioni successive (vedi
  ARCHITECTURE.md, sezione "Attenzione allo stato condiviso").
- Bozza iniziale di `services/comfyui.py` reassegnava `gpu_state` con
  `global gpu_state`, che in Python non propaga tra moduli diversi.
  Corretto a `state.gpu_state = ...` (assegnazione di attributo sul
  modulo `state`, visibile a tutti gli importatori).

### Verified
- 9/9 test automatici invariati e verdi dopo lo split.
- Fumo-test completo contro una copia della produzione (porta separata,
  mai il servizio live): login, 24 job reali, immagine autenticata
  servita correttamente, `/api/status|models|queue|gpu` tutti 200 con
  sessione e 401 senza, pannello admin funzionante, fd stabili.
- Deploy in produzione: nessuna generazione attiva al momento del
  restart, fd stabili (17) per 60s sotto traffico reale dopo il deploy.

## 2026-12-09 (seconda iterazione)

### Added
- **Login UI frontend** (`AuthGate.tsx`/`.css`, nuovo): schermata di login,
  account-bar fluttuante (nome utente, badge admin, cambio password,
  logout), dialog di cambio password obbligatorio al primo accesso
  (`must_change_password`).
- **Pannello amministrazione** (`AdminPanel.tsx`, nuovo): creazione utenti
  (password temporanea mostrata una sola volta), disabilitazione/
  riattivazione, reset password forzato — visibile solo a `role=admin`.
- `App.tsx`: ogni chiamata API ora invia `x-csrf-token` sulle richieste di
  scrittura e, su una risposta 401, notifica `AuthGate` per riportare
  l'utente al login (sessione scaduta/revocata).
- Verifica end-to-end in un browser reale, contro un'istanza di
  **preview isolata** (mai la produzione): login admin, creazione utente,
  logout, login come secondo utente → 0 job/0 immagini visibili, sonda
  IDOR diretta su `/images/<file>` e `/api/generations` bloccata (404/
  isolamento confermato).

### Fixed (trovati durante la verifica col browser)
- La risposta di `/api/auth/login` non includeva `auth_enabled`: la
  account-bar restava invisibile anche da loggati. Ora il login triggera
  un refetch di `/api/auth/me` (fonte di verità unica).
- Lo stato dei dialog (`showAdmin`, `showChangePassword`) non si
  resettava al logout: un utente non-admin poteva ritrovarsi aperto il
  pannello admin (il backend lo rifiutava comunque con 403 — nessun
  rischio di sicurezza reale, solo UI confusa). Risolto: reset esplicito
  al logout + render condizionato anche sul ruolo lato client.

### Removed
- `POST /generations/{job_id}/feedback` e il model `ImageFeedback`: dead
  code, il frontend non lo ha mai chiamato (il rating a 5 stelle vive
  in `image_gallery` da tempo). Tabella e dati `image_feedback` lasciati
  intatti, nessuna perdita di dati.

## 2026-12-09 (prima iterazione)

### Fix
- **Leak di file descriptor** in `backend/generation.py`: `connect()`
  restituiva una `sqlite3.Connection` usata come `with connect() as db:` in
  17 punti, ma il context manager nativo di `sqlite3.Connection` gestisce
  solo commit/rollback e non chiude mai la connessione. Ogni chiamata
  lasciava un fd aperto su `studio.sqlite3`; il WebSocket (`snapshot()` ogni
  ~1s per client, con un `connect()` extra per riga in `serialize()`) e il
  queue worker (tick ogni 1s) esaurivano i 1024 fd di default in pochi
  minuti → "unable to open database file" → 502. Fix: `connect()` è ora un
  `@contextmanager` che chiude sempre la connessione, zero modifiche ai
  call site esistenti. Verificato: fd stabili sotto carico WS per 20s+.
- Rimossi 11 file residui (`.bak`/`.v1`/`.v2`/`.progress.bak`) da `backend/`
  e `frontend/src/` che intasavano l'albero dei file; spostati in
  `backups/stray-files-20261209/`, nessun contenuto perso.

### Added
- **Sistema di autenticazione completo** (`backend/auth.py`, nuovo):
  - Tabelle `users`, `sessions`, `app_settings`, `audit_log` (migrazione
    additiva, non distruttiva).
  - Password con Argon2id, nessuna credenziale hardcoded.
  - Sessioni server-side revocabili (solo l'hash del token è salvato),
    cookie `HttpOnly` + `Secure` + `SameSite=Lax`.
  - CSRF double-submit cookie su tutte le route che modificano stato.
  - Rate limiting sui tentativi di login (5 per 5 minuti per IP+username).
  - Account amministratore: creazione utenti, disabilitazione/riattivazione,
    reset password, revoca sessioni, audit log.
  - Feature flag `auth_enabled` (**default: disattivato**) — il login wall
    è pronto e testato ma non attivo finché non lo si abilita
    esplicitamente via `POST /api/admin/auth/flag`.
  - Isolamento dati per `user_id` su `generations`, `image_gallery`,
    `image_feedback`; route `/images/{filename}` autenticata con controllo
    di proprietà (sostituisce la mount `StaticFiles` pubblica).
  - WebSocket `/api/ws` autenticato (chiude con code 4401 se non loggato
    quando l'auth è attiva).
  - Tutte le 10 generazioni pre-esistenti assegnate automaticamente
    all'account admin bootstrap alla prima migrazione, nessun dato
    perso.
  - `backend/test_auth.py`: 9 test automatici (login, rate limiting, CSRF,
    account disabilitati, path traversal su `/images`, isolamento completo
    tra due utenti incluso controllo IDOR) — tutti verdi contro un DB/output
    temporanei, mai contro i dati di produzione.
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`,
  `Content-Security-Policy`, `Referrer-Policy`) su tutte le risposte.
- Repo git locale inizializzato (nessun remote, solo versioning locale) con
  commit baseline pre-auth.

### Changed
- `/api/status`, `/api/models`, `/api/queue`, `/api/gpu` ora richiedono un
  utente risolto (nessun cambiamento di comportamento visibile mentre
  `auth_enabled=false`).
