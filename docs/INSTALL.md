# Installare Piko Picture Pipeline (web) e i modelli nei posti giusti

Guida dal server vuoto alla prima immagine. Ogni comando qui sotto è quello usato in produzione; dove non l'ho potuto verificare lo dico.
Per l'app iPhone/iPad vedi `INSTALL.md` nel repo `piko-picture-pipeline-ios`.

## 1. Come è fatto (due macchine, quattro porte)

```
 Browser / app iOS ──HTTPS (solo tailnet)──▶ [Macchina APP]  FastAPI :8200  + SQLite + immagini
                                                   │  tunnel SSH (solo loopback)
                                                   ▼
                                           [Macchina GPU]  ComfyUI :8188   (generazione)
                                                           AI worker :8189 (prompt, valutazione, maschere)
```

| Servizio | Dove | Porta | Esposizione |
|---|---|---|---|
| App (FastAPI + frontend) | macchina APP | `127.0.0.1:8200` | solo tramite Tailscale Serve, mai Funnel |
| ComfyUI | macchina GPU | `127.0.0.1:8188` → tunnel `127.0.0.1:18188` sulla APP | nessuna, solo loopback |
| AI worker (opzionale) | macchina GPU | `127.0.0.1:8189` → tunnel `127.0.0.1:18189` sulla APP | nessuna, solo loopback |

Possono essere la stessa macchina: in quel caso salta i tunnel e lascia ComfyUI su `127.0.0.1:18188` (`backend/config.py`, costante `COMFY`).
Non aprire porte sul router e non pubblicare né ComfyUI né il worker.

## 2. Requisiti

| | Macchina GPU | Macchina APP |
|---|---|---|
| OS | Linux (provato: Ubuntu) | Linux |
| Software | Python 3.14, **ComfyUI 0.47.0** (la versione provata), driver NVIDIA | Python 3.14, Node/npm (provato: 26.x) |
| GPU | **24 GB di VRAM** (RTX 4090 provata). Meno VRAM: vedi §6 | – |
| Disco | **circa 110 GiB** per tutti i modelli (§4 e §5) | pochi GiB + immagini |

Non servono nodi custom di ComfyUI: l'app usa solo nodi nativi (ComfyUI parte con `--disable-all-custom-nodes`).

## 3. ComfyUI sulla macchina GPU

```bash
git clone https://github.com/comfyanonymous/ComfyUI ~/AI/ComfyUI
cd ~/AI/ComfyUI && python3.14 -m venv .venv
.venv/bin/pip install torch torchvision --index-url https://download.pytorch.org/whl/cu130   # provato: torch 2.14.1+cu130
.venv/bin/pip install -r requirements.txt
git checkout v0.47.0        # versione verificata; le famiglie Krea 2 e Flux 2 richiedono una ComfyUI recente
```

Avvio (in produzione è un'unità systemd di sistema `comfyui.service`, così parte al boot senza login):

```bash
.venv/bin/python main.py --listen 127.0.0.1 --port 8188 --disable-all-custom-nodes --preview-method auto
```

Tunnel verso la macchina APP (unità utente `comfyui-tunnel.service`, `loginctl enable-linger` attivo):

```bash
ssh -NT -o BatchMode=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes \
    -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -L 127.0.0.1:18188:127.0.0.1:8188 <macchina-gpu>
```

## 4. Modelli di ComfyUI: cosa va dove

Tutto sotto `ComfyUI/models/`. I **nomi dei file devono essere esattamente questi**: sono scritti in `backend/config.py` (`MODELS`, `SEPARATE_LOADERS`) e se cambiano l'app non li trova.
Un modello si usa solo se tutti i suoi file ci sono. Puoi installarne anche uno solo.

| Modello nell'app | File | Cartella | Dimensione (byte) |
|---|---|---|---|
| **Lustify v10 (Krea 2)** `lustify10` | `lustify-v10-krea-turbo-int8_convrot.safetensors` | `diffusion_models/` | 13 148 974 712 |
| | `qwen3vl_4b_fp8_scaled.safetensors` | `text_encoders/` | 5 242 467 968 |
| | `qwen_image_vae.safetensors` | `vae/` | 253 806 246 |
| **Z-Image Turbo** `zimage` | `z_image_turbo_bf16.safetensors` | `diffusion_models/` | 12 309 866 400 |
| | `qwen_3_4b.safetensors` | `text_encoders/` | 8 044 982 048 |
| | `ae.safetensors` | `vae/` | 335 304 388 |
| **FLUX.2 klein 9B** `klein` (anche pagina Edit) | `flux-2-klein-9b.safetensors` | `diffusion_models/` | 18 157 185 168 |
| | `qwen_3_8b_fp8mixed.safetensors` | `text_encoders/` | 8 664 848 742 |
| | `flux2-vae.safetensors` | `vae/` | 336 211 292 |
| **Pony Diffusion V6 XL** `pony` | `ponyDiffusionV6XL.safetensors` | `checkpoints/` | 6 938 041 050 |
| **WAI Illustrious v1.70** `wai` | `waiIllustriousSDXL_v170.safetensors` | `checkpoints/` | 6 938 040 682 |
| **Lustify v9 «Zenith»** `lustify` (SDXL; usato anche per l'upscale con dettaglio) | `lustifyNSFWCheckpoint_zenithV9.safetensors` | `checkpoints/` | 6 938 143 490 |
| **Upscale 2×/4×** (pagina Upscale, ingrandisci) | `RealESRGAN_x4plus.pth` | `upscale_models/` | 67 040 989 |

Per scegliere: Lustify v10 (12 B) è il più coerente per le persone; Klein è l'unico adatto all'Edit di una foto; i checkpoint SDXL servono anche per l'upscale con dettaglio (i modelli «turbo» non reggono il basso denoise). **Per cominciare bastano i tre file di Lustify v10 più `RealESRGAN_x4plus.pth` (circa 19 GiB).**

### Dove scaricarli (fonti verificate)

Tutti questi sono pubblici tranne dove indicato. `<base>` = `https://huggingface.co`.

| File | Origine | Note |
|---|---|---|
| `lustify-v10-krea-turbo-int8_convrot.safetensors` | `<base>/kleitpon/lustify-v10-krea-turbo-int8-convrot/resolve/main/lustify-v10-krea-turbo-int8_convrot.safetensors` | Mirror HF non ufficiale: l'hash coincide con quello pubblicato dall'autore (CivArchive). Fonte originale: pagina «LUSTIFY! v10 (Krea 2)» su Civitai, richiede un token. |
| `qwen3vl_4b_fp8_scaled.safetensors` | `<base>/Comfy-Org/Krea-2/resolve/main/text_encoders/qwen3vl_4b_fp8_scaled.safetensors` | Ufficiale Comfy-Org |
| `qwen_image_vae.safetensors` | `<base>/Comfy-Org/Krea-2/resolve/main/vae/qwen_image_vae.safetensors` | Ufficiale Comfy-Org |
| `z_image_turbo_bf16.safetensors` | `<base>/Comfy-Org/z_image_turbo/resolve/main/split_files/diffusion_models/z_image_turbo_bf16.safetensors` | Ufficiale |
| `qwen_3_4b.safetensors` | `<base>/Comfy-Org/z_image_turbo/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors` | Ufficiale |
| `ae.safetensors` | `<base>/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors` | Ufficiale |
| `flux-2-klein-9b.safetensors` | `<base>/black-forest-labs/FLUX.2-klein-9B/resolve/main/flux-2-klein-9b.safetensors` | **Repo con accesso a richiesta**: accetta la licenza sulla pagina e usa un token. Licenza **non commerciale**. |
| `qwen_3_8b_fp8mixed.safetensors` | `<base>/Comfy-Org/flux2-klein-9B/resolve/main/split_files/text_encoders/qwen_3_8b_fp8mixed.safetensors` | Ufficiale |
| `flux2-vae.safetensors` | `<base>/Comfy-Org/flux2-klein-9B/resolve/main/split_files/vae/flux2-vae.safetensors` | Ufficiale |
| `RealESRGAN_x4plus.pth` | `https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth` | Licenza BSD-3 |
| Pony V6 XL, WAI Illustrious v1.70, Lustify v9 Zenith | Pagina del modello su **civitai.com** | Richiedono un account e un token API. Il file scaricato può avere un nome diverso: **rinominalo** come nella tabella. Verifica l'hash (sotto). |

Scarica con ripresa dell'interruzione, direttamente nella cartella giusta:

```bash
cd ~/AI/ComfyUI/models/diffusion_models
curl -L -C - -O "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/diffusion_models/z_image_turbo_bf16.safetensors"
# per i file ad accesso richiesto (Klein): accedi una volta con `hf auth login` (incolla il token solo nel prompt di quel comando),
# poi:  hf download black-forest-labs/FLUX.2-klein-9B flux-2-klein-9b.safetensors --local-dir .
```

> Non scrivere mai un token in un file del progetto, in chat o nello storico della shell. I download pesanti saturano il disco e rallentano le generazioni: falli quando nessuno sta generando.

### Video (facoltativo): da immagine a video

«Animate» usa **Wan 2.2 I2V 14B** (due esperti, alto e basso rumore) con le LoRA a 4 passi: circa 29 GiB in tutto. Senza questi file l'app funziona uguale, senza il pulsante. Fonte: `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` su Hugging Face (cartella `split_files/`, senza token).

| File | Cartella in `ComfyUI/models/` | Dimensione |
|---|---|---|
| `wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors` | `diffusion_models/` | 13,3 GiB |
| `wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors` | `diffusion_models/` | 13,3 GiB |
| `wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors` | `loras/` | 1,1 GiB |
| `wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors` | `loras/` | 1,1 GiB |
| `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `text_encoders/` | 6,3 GiB |
| `wan_2.1_vae.safetensors` | `vae/` | 0,2 GiB |

**Movimento fluido (facoltativo, 32 fps):** un solo file di 21,6 MiB, `rife_v4.25.safetensors`, da `Comfy-Org/Frame-Interpolation` (`frame_interpolation/`, licenza MIT e Apache 2.0), in `ComfyUI/models/frame_interpolation/`. Senza, l'app funziona e l'opzione «Smooth motion» risponde con un errore chiaro.

Poi in `.env` sulla macchina APP: `PONY_ENABLE_VIDEO=1` e riavvia l'app. Serve ComfyUI 0.47 o più recente (nodi `WanImageToVideo`, `KSamplerAdvanced`, `CreateVideo`, `SaveVideo`) e `ffmpeg`. Su una RTX 4090 un video di 5 secondi richiede circa due minuti in Standard o High (16 fotogrammi al secondo, 32 con «Smooth motion»); la qualità «Max» non usa le LoRA e richiede molto di più (vedi `CHANGELOG.md`). Per tutto il tempo la GPU non fa altro. Le LoRA di `loras/` per Wan non compaiono tra quelle scelte dall'utente: sono usate solo da «Animate».

### Verificare che i file siano quelli giusti

`docs/models.sha256` elenca lo SHA-256 di ognuno dei file qui sopra. Dalla cartella dei modelli:

```bash
cd ~/AI/ComfyUI/models && sha256sum -c /percorso/di/piko-picture-pipeline/docs/models.sha256 --ignore-missing
```

`OK` su tutti i file presenti. `--ignore-missing` salta i modelli che hai scelto di non installare. Un `FAILED` significa file corrotto, parziale o diverso: scaricalo di nuovo. (Per i checkpoint Civitai gli hash sono quelli dei file in uso in produzione; se l'autore pubblica una versione ritoccata dello stesso nome, il tuo hash può differire: in quel caso controlla almeno la dimensione.)

### LoRA (facoltative)

Metti i file `.safetensors` in `ComfyUI/models/loras/`. L'app li elenca da sola. **Una LoRA funziona solo con la famiglia di modelli per cui è stata fatta** (una LoRA SDXL con i checkpoint SDXL, una per Z-Image con Z-Image, una per FLUX.2 klein con Klein): l'app non lo controlla, un abbinamento sbagliato dà immagini rovinate. Per orientarti dai un prefisso al nome (`klein9b_…`, `zit_…`). Il nome deve finire in `.safetensors`.

## 5. AI worker (facoltativo): generatore di prompt, valutatore, maschere

Serve a tre funzioni dell'app: **Prompt Generator** (Qwen3-4B), **Image Evaluator** (Qwen3-VL), **Image Masker** e fix automatico dei volti (SAM 3). Senza il worker l'app funziona lo stesso: quelle funzioni restano spente.

Ambiente sulla macchina GPU (versioni provate):

```bash
mkdir -p ~/AI/pony-ai-worker/models && cd ~/AI/pony-ai-worker
python3.14 -m venv .venv
.venv/bin/pip install torch==2.14.1 torchvision --index-url https://download.pytorch.org/whl/cu130
.venv/bin/pip install transformers==5.27.0 accelerate safetensors huggingface_hub fastapi==0.166.0 uvicorn==0.56.0 pydantic==2.14.4 pillow==13.0.0
cp /percorso/di/piko-picture-pipeline/ai-worker/server.py .
```

Modelli: cartelle **esatte**, perché `server.py` le carica da disco con `local_files_only` (nessun accesso alla rete a runtime).

| Funzione | Repo Hugging Face | Cartella in `~/AI/pony-ai-worker/models/` | Dimensione |
|---|---|---|---|
| Prompt Generator | `Qwen/Qwen3-4B-Instruct-2507` (Apache-2.0) | `Qwen3-4B-Instruct` | circa 7,6 GiB |
| Image Evaluator | `Qwen/Qwen3-VL-4B-Instruct` (Apache-2.0) | `Qwen3-VL-4B-Instruct` | circa 8,3 GiB |
| Image Masker / fix volti | `facebook/sam3` (**accesso a richiesta**) | `SAM3` | circa 3,3 GiB |

```bash
cd ~/AI/pony-ai-worker/models
hf download Qwen/Qwen3-4B-Instruct-2507 --local-dir Qwen3-4B-Instruct
hf download Qwen/Qwen3-VL-4B-Instruct   --local-dir Qwen3-VL-4B-Instruct
hf auth login                              # per SAM 3: prima accetta la licenza su huggingface.co/facebook/sam3
hf download facebook/sam3 --revision 3c879f39826c281e95690f02c7821c4de09afae7 --local-dir SAM3
```

La revisione di SAM 3 è **fissata** (`3c879f39…`, quella in uso): se cambia, ricontrolla il collaudo. Finito il download il login può restare o essere tolto: il worker gira offline (`HF_HUB_OFFLINE=1`).

Avvio e unità: vedi `ai-worker/README.md` (unità di sistema `pony-ai-worker.service`, ascolta solo `127.0.0.1:8189`, tunnel `18189` sulla macchina APP). Controllo:

```bash
curl -s http://127.0.0.1:8189/health        # {"busy":false,"model_present":true,...}
```

## 6. Poca VRAM

L'app libera la VRAM di ComfyUI prima di usare il worker. Con meno di 24 GB:
- I checkpoint SDXL (6,5 GiB) sono i più leggeri; **Klein 9B** (17 GiB di pesi) è il più pesante.
- Non provato su schede da meno di 24 GB: i valori di batch e risoluzione massimi (`MAX_JOB_PIXELS`, in `backend/services/gallery.py`) sono tarati sulla 4090.
- Il worker AI e ComfyUI non lavorano mai insieme: se la coda ha lavori il worker aspetta.

## 7. Macchina APP

```bash
git clone https://github.com/VikSn0w/piko-picture-pipeline.git ~/apps/pony-studio && cd ~/apps/pony-studio
python3.14 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
```

Unità systemd utente (`~/.config/systemd/user/pony-studio.service`; `loginctl enable-linger $USER` perché parta al boot):

```ini
[Service]
WorkingDirectory=%h/apps/pony-studio
Environment=PYTHONUNBUFFERED=1
ExecStart=%h/apps/pony-studio/.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8200 --no-access-log
Restart=on-failure
[Install]
WantedBy=default.target
```

Configurazione della macchina: copia `.env.example` in `.env` (ignorato da git, `chmod 600`) e adattalo: `PONY_ADMIN_USERNAME` (utente amministratore creato al primo avvio, predefinito `admin`) e `PONY_GPU_SSH_HOST` (alias SSH della macchina GPU, usato solo per leggere temperatura, potenza e memoria). L'app legge `.env` all'avvio; le variabili già presenti nell'ambiente (systemd, shell) hanno la precedenza. Le stesse variabili delle funzioni facoltative qui sotto si possono mettere nel `.env` invece che in systemd.

Funzioni facoltative: nel `.env`, oppure in `~/.config/systemd/user/pony-studio.service.d/assisted.conf`:

```ini
[Service]
# Prompt Generator (richiede il worker)
Environment=PONY_ENABLE_PROMPT_WORKER=1
# Image Evaluator
Environment=PONY_ENABLE_IMAGE_EVALUATOR=1
# Image Masker e fix automatico dei volti
Environment=PONY_ENABLE_IMAGE_MASKER=1
# Per spegnere il fix automatico dei volti anche con il masker acceso:
# Environment=PONY_DISABLE_AUTOFIX=1
# Cestino (giorni) e copie del database (giornaliere, settimanali); valori predefiniti 7, 7, 4:
# Environment=PONY_TRASH_DAYS=7
# Environment=PONY_BACKUP_DAILY=7
# Environment=PONY_BACKUP_WEEKLY=4
```

(In un file systemd un commento deve stare su una riga a sé: dopo il valore verrebbe letto come parte del valore.)

```bash
systemctl --user daemon-reload && systemctl --user enable --now pony-studio.service
journalctl --user -u pony-studio -n 50 --no-pager | grep -A2 "Temporary password"   # password temporanea dell'amministratore, mostrata UNA volta
```

Per raggiungerla da altri dispositivi: Tailscale **Serve** (mai Funnel) verso `127.0.0.1:8200`, ad esempio sulla porta 10017. Le funzioni assistite richiedono l'autenticazione multiutente attiva (`SECURITY.md`).

## 8. Verificare che funzioni

```bash
# 1. ComfyUI vede i checkpoint e le LoRA
curl -s http://127.0.0.1:18188/object_info/CheckpointLoaderSimple | python3 -c "import sys,json; print(json.load(sys.stdin)['CheckpointLoaderSimple']['input']['required']['ckpt_name'][0])"
curl -s http://127.0.0.1:18188/object_info/UNETLoader | python3 -c "import sys,json; print(json.load(sys.stdin)['UNETLoader']['input']['required']['unet_name'][0])"
# 2. L'app è su e vede la GPU (pubblico, minimale)
curl -s http://127.0.0.1:8200/api/health        # {"ok":true,"gpu_online":true,...}
# 3. Nel browser: accedi, scegli un modello, scrivi un prompt, Generate.
```

L'immagine di prova: il primo avvio di un modello può impiegare fino a un minuto (carica i pesi nella VRAM).

## 9. Problemi comuni

| Sintomo | Causa probabile |
|---|---|
| Il modello non compare, o l'invio dà errore | Manca uno dei suoi file (§4) o il nome è diverso. Controlla con `object_info` (§8) |
| `Unknown LoRA` | La LoRA non è in `models/loras/` o il nome non termina in `.safetensors` |
| `GPU backend unavailable` / `gpu_online:false` | Tunnel SSH giù o ComfyUI spento |
| `HTTP 401` dal repo `facebook/sam3` o Klein | Non hai accettato la licenza o non hai fatto `hf auth login` |
| Download Civitai `401` | Serve un token API di Civitai |
| Lustify v10 con immagini molli o a blocchi | File vecchio o sbagliato: controlla lo SHA-256 (§4) |
| Fix volti o maschere non partono | `PONY_ENABLE_IMAGE_MASKER=1` mancante, worker spento o modello `SAM3` assente |
| `FAILED` in `sha256sum -c` | File parziale o diverso: riscaricalo |
| Disco pieno durante un download | Servono circa 110 GiB; libera spazio e riprendi con `curl -C -` |

Licenze da ricordare: FLUX.2 klein è **non commerciale**; SAM 3 ha una licenza propria da accettare; Qwen (Apache-2.0) e Real-ESRGAN (BSD-3) sono liberi; i checkpoint Civitai hanno ciascuno la propria licenza d'uso.

## Modelli su un disco separato (facoltativo)

Se i modelli stanno su un secondo disco (sul nostro nodo GPU: partizione ext4 con etichetta `ai-models`, montata in `/mnt/models`, voce di fstab con `nofail`), basta spostare ogni cartella di `ComfyUI/models/` (`diffusion_models`, `text_encoders`, `checkpoints`, `loras`, `vae`, `upscale_models`, `frame_interpolation`) e `pony-ai-worker/models/` sul disco nuovo, lasciando al posto della cartella un **link simbolico**: nessun percorso nel codice cambia. Prima di cancellare gli originali, confrontali con `rsync -anc` (checksum). Se il disco non è montato all'avvio, i link restano rotti e ComfyUI parte senza modelli: per evitarlo si aggiunge `RequiresMountsFor=/mnt/models` all'unità di `comfyui.service` (richiede root).
