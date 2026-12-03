# Voxdesk

A local, free text-to-speech studio for the Linux desktop. Dark-mode Qt GUI,
organised into **Projects** (many chats + output folders) and **Free tasks**.
Everything runs on your machine – no accounts, no API keys, no cloud.

- Plain text and Markdown input, from one sentence to a whole book (tested with 400 KB / 70 000 words)
- Large texts are split into chunks, synthesized in a background process, cached, and
  stitched into one file or one file per chapter (`#`, `##` or `###` headings)
- Cancel any time and **Resume** later: finished chunks are cached, nothing is redone
- **Per-section tone, voice and speed** – via the *Sections & tone…* table or inline directives
- WAV / FLAC / MP3 / Ogg Opus output, optional `.srt` subtitles
- Per-project pronunciation dictionary
- Code is read smoothly: `std::option<test>` → “std option of test”
- **Your own voice**: upload or record a short clip and Chatterbox speaks in that voice
- Engines: **Kokoro-82M** (default, CPU-friendly), **Piper** (very fast, Norwegian voices),
  **Chatterbox** (expressive + voice cloning, GPU), and a *Test tones* engine for trying the app without a model

## Install

```bash
cd ~/workspace/tts
./install.sh            # creates .venv, installs Voxdesk + Kokoro + Piper, adds a menu entry
```

Or by hand:

```bash
sudo apt install espeak-ng ffmpeg          # espeak-ng: Kokoro non-English voices; ffmpeg: MP3/Opus
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[kokoro,piper]"
./install_chatterbox.sh                    # optional: voice cloning (NVIDIA GPU recommended)
voxdesk
```

On first use Kokoro downloads its model (~330 MB) from Hugging Face; after that it works offline.
Piper voices are downloaded from inside the app (pick *Piper* as engine, then the **+** next to Voice).

No GPU? Everything works on CPU. Kokoro runs several times faster than real time on a modern laptop CPU.
CPU-only PyTorch (smaller download): `pip install torch --index-url https://download.pytorch.org/whl/cpu` before the line above.

## Using it

| | |
|---|---|
| New project | **Project** button (bottom left) |
| New chat / free task | **New chat** or `Ctrl+N` – goes into the selected project, else into Free tasks |
| Generate | type/paste text or drop `.txt`/`.md` files on the chat, then `Ctrl+Enter` |
| Per-section tone | **Sections & tone…** (`Ctrl+Shift+Enter`) |
| Quick listen | **Preview** (`Ctrl+P`) speaks the first sentences with current settings |
| Play / pause | `Space` (when not typing) or `Ctrl+Space`, `Ctrl+←/→` skip 5 s |
| Edit a text | **Edit** on the text card (or double-click it); `Ctrl+S` saves, `Ctrl+Enter` saves + generates |
| Your own voice | **File ▸ Add my voice…** – upload or record 10–20 s of speech, used by Chatterbox |
| Help | `F1` |

The right panel holds the settings of the current project (engine, voice, tone, speed, pauses,
output folder, format, splitting). They are saved in the project.

### Tone for certain sections

In the *Sections & tone…* table, double-click a cell to set voice, tone or speed, or tick *Skip*.
Or write it into the text – invisible in rendered Markdown:

```markdown
<!-- tts: tone=calm -->
## Chapter 3                         ← whole chapter calm (until the next ## or #)

[[tts: voice=bm_george speed=0.9]]   ← from here to the next heading (works in plain text too)
[[tts: pause=2s]]                    ← insert a pause
[[tts: skip]]                        ← don't read this section
[[tts: reset]]                       ← back to the panel settings
[[tts: global tone=warm]]            ← whole document
```

Tones: `neutral calm warm serious excited dramatic urgent soft`. Kokoro and Piper express tone
through pacing (speed + pauses). Chatterbox also changes the delivery (exaggeration / cfg).
Kokoro can blend voices: type `af_heart,af_bella` in the voice box.

## Where things are stored

```
~/Voxdesk/
  Projects/<project>/project.toml        name, outputs, default settings
  Projects/<project>/pronunciation.tsv   word<TAB>how to say it
  Projects/<project>/chats/<chat>/chat.jsonl     append-only JSON Lines log
  Projects/<project>/chats/<chat>/texts/*.md     large inputs (> 16 KB) as sidecar files
  Projects/<project>/output/<folder>/*.wav       generated audio
  Projects/<project>/.voxdesk/cache/             chunk cache (safe to delete)
  Scratch/                                       free tasks, same layout
~/.config/voxdesk/settings.json                  app settings
```

`chat.jsonl` holds one JSON object per line and is only appended to, so a crash loses at most
the line being written and huge chats open quickly. *Compact chat file* (chat ⋯ menu) rewrites it.

## Command line

```bash
voxdesk-cli book.md -o out/ --engine kokoro --voice bf_emma --split 2 --format mp3 --srt
voxdesk-cli book.md --sections        # list detected sections and directives
```

## Development

```bash
pip install -e ".[dev]" && pytest
VOXDESK_NO_AUDIO=1 voxdesk            # run without an audio device
```

Code map: `voxdesk/text` (Markdown/plain parsing, chunking, tone), `voxdesk/store` (projects,
JSONL chats), `voxdesk/engines` (one file per engine, register in `engines/__init__.py`),
`voxdesk/worker` (background synthesis process), `voxdesk/audio` (cache, assembly, export),
`voxdesk/ui` (Qt widgets).

## Licences

Voxdesk itself: MIT. Engines: Kokoro Apache-2.0, Piper GPL-3.0 (voices vary), Chatterbox MIT.
PySide6 is LGPL.
