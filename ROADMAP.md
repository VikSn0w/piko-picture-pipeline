# Roadmap

## Pipeline AI — proposta modelli locali (DA APPROVARE, nessun download fatto)

Valutazione per Prompt Generator / Image Evaluator / Image Masker, con
licenze verificate oggi (2026-12-09). **Non ho scaricato nulla**: aspetto
conferma prima di qualunque download di peso rilevante.

### Prompt Generator — LLM testuale leggero
**Proposta**: Qwen3-4B o Qwen3-8B Instruct (testo, non VL), GGUF
quantizzato Q4_K_M/Q5_K_M (~3–6 GB su disco, Apache 2.0, IT+EN nativi).
Gira via `llama.cpp`/`llama-cpp-python`, CPU o GPU. Alternativa
equivalente: Mistral-7B-Instruct (Apache 2.0). Nessun conflitto di
licenza per generazione di testo.

### Image Evaluator — analisi multimodale
**Proposta**: Qwen3-VL-8B-Instruct (Apache 2.0, ~17GB full / ~6GB GGUF
Q4_K_M), gira comodamente sulla RTX 4090 insieme a ComfyUI se gestito dal
GPU Resource Manager (mai contemporaneamente alla stessa generazione).
Copre aderenza al prompt, composizione, illuminazione, colori, artefatti
in un unico passaggio multimodale con output strutturato (JSON).
**HPS v2** come metrica estetica supplementare: leggero (fine-tuning di
CLIP ViT-H, poche centinaia di MB), licenza permissiva del repo
accademico (MIT-like, da ricontrollare il file LICENSE esatto prima
dell'uso, ma senza una Acceptable Use Policy restrittiva come i modelli
Meta).

### Image Masker — segmentazione
Uso privato confermato da Vittorio (2026-12-09): via libera a SAM 3 senza
ulteriori verifiche di AUP commerciale. Resta comunque valido il piano:
provare prima SAM 3 (Meta, segmentazione testo/punti/bbox, più capace),
con SAM v1 (Apache 2.0) come fallback se emergessero limiti pratici
(dimensione, velocità) non di licenza.

### Image Corrector — rigenerazione/inpainting
Nessun nuovo modello necessario in prima battuta: usa gli stessi
checkpoint SDXL già installati (Pony/WAI) via workflow ComfyUI
img2img/inpainting, con `RealESRGAN_x4plus.pth` già presente per
l'upscale. Da valutare in seguito un modello di inpainting dedicato se
la qualità con gli SDXL standard non basta.

## GPU Resource Manager — stato e limiti

- **Ammissione nel backend**: il dispatcher e i task AI usano lo stesso
  lock in-process. Un job Pony Studio già in coda precede una nuova
  inferenza; uno arrivato durante l'inferenza rimane in attesa. Il
  polling di ComfyUI e la raccolta dei risultati non sono sospesi.
- **Prima di abilitare il Prompt Generator remoto**: verificare la coda
  effettiva di ComfyUI e mantenere la riserva finché il worker conferma
  la fine del lavoro, anche dopo timeout o disconnessione. Il lock
  in-process non coordina invii diretti a ComfyUI né più processi backend.
- **Priorità**: le generazioni ComfyUI dell'utente hanno sempre priorità
  sui task ausiliari della pipeline AI (valutazione, prompt generation).
- **Caricamento/scaricamento modelli**: i modelli AI pipeline si caricano
  su richiesta e si scaricano dopo un periodo di inattività configurabile
  (non tenerli residenti in VRAM permanentemente in competizione con
  ComfyUI).
- **Monitoraggio VRAM**: riuso della telemetria `nvidia-smi` già esistente
  (`backend/services/comfyui.py` + `_read_gpu` in `main.py`) per decidere
  se c'è margine prima di caricare un modello.
- **Gestione OOM**: cattura esplicita di errori CUDA OOM, fallback a
  quantizzazione inferiore o rifiuto esplicito del task (mai un retry
  silenzioso che rischia di ripetere l'OOM).
- **Timeout**: ogni task AI pipeline ha un timeout massimo, oltre il
  quale viene abortito e segnalato come `uncertain` (stesso pattern già
  usato per i job di generazione).
- Non tocca CUDA, driver NVIDIA, GPU Unlock o SSH — solo codice
  applicativo lato Pony Studio.

## Prossimo passo immediato (non ancora fatto)

- **Cambio password admin**: la password temporanea dell'amministratore è stata
  consegnata in chat; se non ancora cambiata, farlo dal dialog che appare
  automaticamente al login (`must_change_password`).
- Audit log consultabile solo via API (`GET /api/admin/audit-log`):
  manca una vista nel pannello admin.
- ~~Decisione su SAM 3 / licenza Meta~~ **sbloccata**: uso privato,
  via libera confermata (2026-12-09). Si parte dall'implementazione
  della pipeline AI (Priorità 3/4): GPU Resource Manager prima,
  poi Prompt Generator (rischio minimo, Apache 2.0).

## Consolidamento (prossima iterazione)

- ~~Split `backend/generation.py` in `routers/`, `services/`~~ **fatto**
  (vedi CHANGELOG/ARCHITECTURE, terza iterazione) — verificato con 9 test
  + fumo-test completo su copia della produzione.
- ~~Split `frontend/src/App.tsx` in componenti/hooks/pagine~~ **fatto**
  (CHANGELOG, quarta iterazione): `types.ts`, `services/api.ts`,
  `hooks/{useLiveQueue,useGalleryHistory}.ts`,
  `components/{Sidebar,ProgressPanel,CreatePage,GalleryPage,QueuePage,
  ImageViewer,ImageControls}.tsx`. `App.tsx` ridotto da 1026 a ~230 righe
  (orchestratore).
- ~~Paginazione galleria~~ **fatto** (CHANGELOG, quarta iterazione):
  `GET /api/generations/history?limit=&offset=`, feed WebSocket ridotto
  ai job attivi + una finestra di 20 recenti invece di 100.
- Security hardening aggiuntivo: limiti di dimensione payload, quote di
  generazione per utente, fairness della coda, scadenza sessioni
  configurabile.

## Funzionalità future (da capitolato)

### Coda avanzata
Pausa/ripresa, annullamento job singolo, riordino, retry controllato,
priorità, stima tempi più accurata, gestione job incerti.

### UX
Anteprima progressiva, lightbox con frecce/zoom/pan, selezione multipla in
galleria, preset nominati import/export, responsive migliorato, notifiche.

### Elaborazione immagini
Image-to-image, inpainting, upscale automatico post-generazione, supporto
LoRA, gestione controllata dei workflow.

### Analytics
Distribuzione rating, confronto prestazioni checkpoint, tempi medi, uso
disco, confronti A/B qualità (mai addestramento automatico sui rating).

### Nodo GPU
Integrazione grafica di `pcctl` (status/on/off/reboot/boot os) con
permessi admin e conferma esplicita per operazioni disruptive — senza
duplicare la logica Wake-on-LAN/selezione OS già gestita da Luca
(Homelab Ops).
