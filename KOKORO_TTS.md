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
| onnxruntime | 1.32.0 | CPU execution |
| numpy | 2.5.5 | audio buffer support |
| sounddevice | 0.5.6 | Kokoro playback and microphone capture |
| pyttsx3 | 2.99 | local speech fallback |

No PyTorch, no CUDA, and no `soundfile` are required. The install is additive — no
existing dependency is downgraded or replaced.

## Installation (using the existing `.venv`)

From the project root (`L.E.W.I.S.-Core`), with the virtual environment activated:

```
.\.venv\Scripts\python.exe -m pip install kokoro-onnx espeakng-loader phonemizer sounddevice pyttsx3
```

This installs Kokoro, audio playback, and the local-voice fallback. Pip resolves
the lightweight Kokoro and Windows speech dependencies. Existing compatible
`numpy` and `onnxruntime` installations are reused.

## Model download requirements

Kokoro does not ship with model files. Download the Kokoro v0.19 ONNX model and
voice bundle (espeak-ng G2P variant, which matches kokoro-onnx 0.6.1) from the
kokoro-onnx `model-files` release:

- `kokoro-v0_19.int8.onnx` (quantized, ~88 MB — recommended for CPU use)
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
`models/kokoro/voices.bin` relative to the project root, even when launched from
another working directory. If either file is missing, Kokoro initialization raises
and `speak()` falls back to `pyttsx3` (with a log message).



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
- If Kokoro is unavailable (not installed, missing model files, or inference/playback fails),
  `speak()` automatically falls back to `pyttsx3` and **logs the fallback**
  (`KOKORO FAILED, FALLING BACK TO PYTTSX3`) — it never silently switches engines.
- `pyttsx3` is initialized once and reused across utterances (no re-init per short
  utterance).
- `stop_speaking()` and `was_stop_requested()` work for both engines.

## How to verify the active engine

- Check the HUD **TTS engine** setting (`kokoro` vs `pyttsx3`).
- Log events emitted by speech_output:
  - `KOKORO MODEL INIT` — one-time Kokoro model load.
  - `VOICE PLAYBACK STARTUP: Kokoro` — generated audio is being played.
  - `KOKORO DONE: chunks=<n>` — all generated chunks finished playback.
  - `KOKORO FAILED, FALLING BACK TO PYTTSX3: <error>` — fallback occurred.
- `was_stop_requested()` reports whether the last speech was interrupted.

Kokoro audio is played through the system's default output device using
`sounddevice`. Playback can be interrupted with `stop_speaking()` or a supplied
cancel event. Audio availability and performance depend on the local device.

## Limitations / decisions requiring approval

- The HUD's default engine remains `pyttsx3` (existing saved settings are preserved).
  Kokoro must be explicitly selected in the HUD to be used.
- `speed` is applied to Kokoro playback; the preserved `pyttsx3` path keeps its
  existing fixed rate (175) so existing pyttsx3 behavior is unchanged.
- On the development PC, real Kokoro model loading and `bm_lewis` / `en-gb` / `1.10`
  audio playback were verified through `speak()`. Actual `pyttsx3` fallback playback
  was also verified.
- If a compatible Kokoro installation cannot be established in a target environment,
  the code-side preparation still leaves the existing working `pyttsx3` voice intact.

## Verification commands

Run the voice test suite from the project root:

```
.\.venv\Scripts\python.exe -m unittest tests.test_speech_output tests.test_hud_voice_ptt tests.test_voice_states tests.test_speech_input
```
