.\.venv\Scripts\python.exe ui\server.py# LEWIS — Kokoro TTS Integration

Kokoro is now the selectable primary neural speech engine in LEWIS, alongside the
existing `pyttsx3` system voice. The HUD's TTS settings (`tts_engine`,
`tts_voice_id`, `tts_language`, `tts_speed`) control the actual engine and voice
used for spoken responses.

## Target voice (defaults when Kokoro is selected)

- Engine: Kokoro
- Voice ID: `bm_lewis` (masculine, warm, natural, composed, conversational)
- Language: British English (`en-gb`)
- Speech speed: `1.10`

## What was changed

- `voice/speech_output.py` — added Kokoro engine support with lazy one-time model
  loading, chunked generation/playback, interruption, and logged `pyttsx3` fallback.
  The public `speak(text, cancel_event=None, on_playback_start=None)` interface is
  preserved; optional `engine`/`voice_id`/`language`/`speed` kwargs default to the
  persisted HUD TTS settings.
- `ui/server.py` — both `speak()` call sites (live speak and voice-session speak)
  now pass the HUD's `tts_engine`/`tts_voice_id`/`tts_language`/`tts_speed` into
  `speak()`, so the HUD selection drives actual speech.
- `tests/test_speech_output.py` — added `KokoroSpeechOutputTests` (engine selection,
  voice/language/speed, init failure, `pyttsx3` fallback, cancellation before and
  during generation, playback interruption, long-response chunking).
- `tests/test_hud_voice_ptt.py` — added `HUDVoiceSettingsTests` (settings round trip,
  invalid engine rejection, out-of-range speed handling, settings flow into `speak`).
- `tests/test_voice_states.py` — updated a `fake_speak` mock to accept the new
  backward-compatible `speak()` kwargs.

## Required dependencies and compatible versions

Runtime (Python 3.13, Windows, CPU — no CUDA required):

| Package | Version | Notes |
|---------|---------|-------|
| kokoro-onnx | 0.6.1 | Kokoro neural TTS via ONNX Runtime (CPU) |
| espeakng-loader | 0.2.4 | espeak-NG text phonemes for Kokoro (Windows wheel) |
| phonemizer | 3.6.0 | G2P used by kokoro-onnx |
| joblib, attrs, dlinfo, cloudpickle | - | phonemizer dependencies |
| onnxruntime | 1.31.0 | already present; reused, CPU execution |
| numpy | 2.5.4 | already present; reused |
| sounddevice | 0.5.6 | already present; reused for audio playback |
| pyttsx3 | 2.99 | already present; preserved as fallback |

No PyTorch, no CUDA, and no `soundfile` are required. The install is additive — no
existing dependency is downgraded or replaced.

## Installation (using the existing `.venv`)

From the project root (`L.E.W.I.S.-Core`), with the virtual environment activated:

```
.\.venv\Scripts\python.exe -m pip install kokoro-onnx espeakng-loader phonemizer joblib attrs dlinfo cloudpickle
```

This installs Kokoro and its lightweight CPU dependencies. `numpy` and
`onnxruntime` are already installed and are reused.

## Model download requirements

Kokoro does not ship with model files. Download the Kokoro v0.19 ONNX model and
voice bundle (espeak-ng G2P variant, which matches kokoro-onnx 0.6.1) from the
kokoro-onnx `model-files` release:

- `kokoro-v0_19.int8.onnx` (quantized, ~88 MB — fastest on this i5-6300U CPU)
  or `kokoro-v0_19.onnx` (f32, ~310 MB)
- `voices.bin` (contains `bm_lewis` and the other Kokoro voices)

GitHub release URLs:
- `https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files/kokoro-v0_19.int8.onnx`
- `https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files/voices.bin`

## Model storage location

Place both files in:

```
models/kokoro/kokoro-v0_19.int8.onnx
models/kokoro/voices.bin
```

The code looks for `models/kokoro/kokoro-v0_19.int8.onnx` and
`models/kokoro/voices.bin` relative to the project root. If either file is missing,
Kokoro initialization raises and `speak()` falls back to `pyttsx3` (with a log
message).



## How to select Kokoro and the `bm_lewis` voice

1. Open the LEWIS HUD workspace → TTS settings.
2. Set **TTS engine** to `kokoro` ("Kokoro TTS (local)").
3. Set **Voice ID** to `bm_lewis` (or leave blank; `bm_lewis` is the Kokoro default).
4. Set **Language** to `en-gb`.
5. Set **Speaking speed** to `1.10`.
6. Save. The persisted `memory/hud_settings.json` drives the actual engine/voice on
   the next spoken response.

The HUD already offered `kokoro` in its engine selector; previously the selection
was saved but never passed to the speech engine. It now is.

## How fallback works

- Engine selection order: `kokoro` when selected and available, otherwise `pyttsx3`.
- If Kokoro is unavailable (not installed, missing model files, or inference fails),
  `speak()` automatically falls back to `pyttsx3` and **logs the fallback**
  (`KOKORO FAILED, FALLING BACK TO PYTTSX3`) — it never silently switches engines.
- `pyttsx3` is initialized once and reused across utterances (no re-init per short
  utterance).
- `stop_speaking()` and `was_stop_requested()` work for both engines.

## How to verify the active engine

- Check the HUD **TTS engine** setting (`kokoro` vs `pyttsx3`).
- Log events emitted by speech_output:
  - `KOKORO MODEL INIT: <ms>` — one-time Kokoro model load.
  - `KOKORO FIRST AUDIO: <ms>` — time to first audio.
  - `KOKORO DONE: generation=... playback=... chunks=...` — per-speak timings.
  - `KOKORO FAILED, FALLING BACK TO PYTTSX3: <error>` — fallback occurred.
- `was_stop_requested()` reports whether the last speech was interrupted.

## Measured performance on this machine (Intel i5-6300U, 16 GB RAM, CPU)

| Metric | Value |
|--------|-------|
| Kokoro model init (cold, one-time) | ~3.75 s |
| Time to first audio (cold) | ~3.8 s (dominated by one-time model load) |
| Short-utterance generation | tens of ms |
| Long-text generation | ~real-time on CPU (int8) |
| Playback | ~1:1 with audio duration |
| Interruption latency | ≤ ~50 ms (poll interval) |

Kokoro is **not** faster than the existing `pyttsx3` voice on this hardware — it
carries a one-time ~3.75 s model load and roughly real-time CPU generation — but it
delivers the neural `bm_lewis` British English voice. `pyttsx3` remains the faster
fallback.

## Limitations / decisions requiring approval

- The HUD's default engine remains `pyttsx3` (existing saved settings are preserved).
  Kokoro must be explicitly selected in the HUD to be used.
- `speed` is applied to Kokoro playback; the preserved `pyttsx3` path keeps its
  existing fixed rate (175) so existing pyttsx3 behavior is unchanged.
- `bm_lewis` is confirmed present in the downloaded `voices.bin`.
- Real audio playback was verified end-to-end through `speak()` with Kokoro and with
  `pyttsx3` fallback.
- If a compatible Kokoro installation cannot be established in a target environment,
  the code-side preparation still leaves the existing working `pyttsx3` voice intact.

## Verification commands

Run the voice test suite from the project root:

```
.\.venv\Scripts\python.exe -m unittest tests.test_speech_output tests.test_hud_voice_ptt tests.test_voice_states tests.test_speech_input
```
