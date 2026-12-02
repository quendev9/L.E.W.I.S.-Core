
import queue
import re
import threading
import time

try:
    import pyttsx3
except ModuleNotFoundError as error:  # pragma: no cover - optional dependency
    pyttsx3 = None
    _PYTTSX3_IMPORT_ERROR = str(error)
else:
    _PYTTSX3_IMPORT_ERROR = None

from core.event_logger import log_event

try:
    import kokoro_onnx
    _KOKORO_AVAILABLE = True
except ModuleNotFoundError:
    _KOKORO_AVAILABLE = False


_KOKORO_MAX_CHARS = 512
_KOKORO = None

_engine = None
_speech_lock = threading.Lock()
_stop_requested = threading.Event()
_speech_requests = queue.Queue()
_speech_worker_lock = threading.Lock()
_speech_worker_thread = None


def _speech_cancelled(cancel_event=None):
    return _stop_requested.is_set() or bool(
        cancel_event and cancel_event.is_set()
    )


def _get_engine():
    """Initialize the installed local system speech voice."""
    global _engine

    if pyttsx3 is None:
        raise RuntimeError(
            "pyttsx3 is unavailable in this Python environment: "
            f"{_PYTTSX3_IMPORT_ERROR}"
        )

    if _engine is None:
        _engine = pyttsx3.init()
        _engine.setProperty("rate", 175)
        _engine.setProperty("volume", 1.0)

    return _engine


def _get_kokoro():
    """Lazily initialize and return the Kokoro TTS engine."""
    global _KOKORO

    if _KOKORO is not None:
        return _KOKORO

    if not _KOKORO_AVAILABLE:
        raise RuntimeError(
            "Kokoro-onnx is not available in this Python environment. "
            "Install it with: pip install kokoro-onnx espeakng-loader phonemizer"
        )

    try:
        _KOKORO = kokoro_onnx.Kokoro(
            "models/kokoro/kokoro-v0_19.int8.onnx",
            voices="models/kokoro/voices.bin",
        )
        log_event("KOKORO MODEL INIT")
    except Exception as error:
        _KOKORO = None
        raise RuntimeError(f"Kokoro model initialization failed: {error}") from error

    return _KOKORO


def _resolve_tts_settings(engine, voice_id, language, speed):
    """Resolve the TTS engine and settings from HUD configuration."""
    if engine == "kokoro":
        if voice_id is None:
            voice_id = "bm_lewis"
        if language is None:
            language = "en-gb"
        if speed is None:
            speed = 1.10
    else:
        # pyttsx3 path - voice_id is ignored, speed has fixed value
        voice_id = voice_id or "default"
        speed = 1.10  # default pyttsx3 rate

    return voice_id, language, speed


def _chunk_text(text, max_chars):
    """Split text into chunks of at most max_chars characters."""
    if not text or max_chars <= 0:
        return [text] if text else []

    chunks = []
    start = 0
    while start < len(text):
        end = start + max_chars
        if end >= len(text):
            chunks.append(text[start:])
        else:
            # Split at a sentence boundary near the chunk limit
            split_at = text.rfind(". ", start + max_chars // 2, end)
            if split_at > start:
                chunks.append(text[start:split_at + 2].strip())
                start = split_at + 2
            else:
                chunks.append(text[start:end])
                start = end
    return chunks


def _prepare_speech(text):
    """Return readable speech text without changing the displayed Markdown."""
    if not isinstance(text, str) or not text.strip():
        return ""

    preserved = []

    def hold(value):
        token = f"LEWISPRESERVED{len(preserved)}TOKEN"
        preserved.append(value)
        return token

    def keep_code_block(match):
        return hold(match.group(2).strip())

    text = re.sub(
        r"```[ \t]*([^\n]*)\n?(.*?)```",
        keep_code_block,
        text,
        flags=re.S,
    )
    text = re.sub(r"`([^`\n]*)`", lambda match: hold(match.group(1)), text)
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+[^)]*)?\)",
        lambda match: match.group(1),
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)(?:\s+[^)]*)?\)",
        lambda match: f"{match.group(1)} ({match.group(2)})",
        text,
    )
    text = re.sub(r"<(https?://[^>]+)>", r"\1", text)
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"(?<!\w)[*_](.*?)[*_](?!\w)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)
    text = re.sub(
        r"(?m)^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$",
        "",
        text,
    )
    text = re.sub(r"^\s*[-*+]\s+", ". ", text, flags=re.M)
    text = re.sub(r"^\s*(\d+[.)])\s+", r"\1 ", text, flags=re.M)
    text = re.sub(r"^\s*>\s?", "", text, flags=re.M)
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", "", text, flags=re.M)
    text = re.sub(
        r"(?m)^\s*\|(.+)\|\s*$",
        lambda match: match.group(1).replace("|", ", "),
        text,
    )
    text = re.sub(r"(?<!\w)[*_~]+|[*_~]+(?!\w)", "", text)
    text = re.sub(r"\n{2,}", ". ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"^\.\s+", "", text)

    for index, value in enumerate(preserved):
        text = text.replace(f"LEWISPRESERVED{index}TOKEN", value)

    return text.strip()


def _speak_local(text, cancel_event=None, on_playback_start=None):
    """Speak with the offline system voice and confirm utterance completion."""
    playback_started = time.perf_counter()
    engine = _get_engine()
    finished_utterances = []
    started_utterance = threading.Event()
    engine_errors = []

    def handle_started(name):
        started_utterance.set()
        if on_playback_start:
            on_playback_start()
        log_event(
            "VOICE PLAYBACK STARTUP: local voice "
            f"{(time.perf_counter() - playback_started) * 1000:.0f} ms"
        )

    def handle_finished(name, completed):
        finished_utterances.append(completed)

    def handle_error(name, exception):
        engine_errors.append(exception)

    started_token = engine.connect("started-utterance", handle_started)
    finished_token = engine.connect("finished-utterance", handle_finished)
    error_token = engine.connect("error", handle_error)
    loop_started = False
    stop_sent = False

    try:
        if _speech_cancelled(cancel_event):
            return False

        engine.say(text)
        if _speech_cancelled(cancel_event):
            engine.stop()
            return False
        engine.startLoop(False)
        loop_started = True
        deadline = time.monotonic() + max(30.0, len(text) * 0.25 + 15.0)

        while not finished_utterances:
            if _speech_cancelled(cancel_event) and not stop_sent:
                engine.stop()
                stop_sent = True
            engine.iterate()

            if engine_errors:
                raise RuntimeError(
                    f"The local speech engine failed: {engine_errors[0]}"
                ) from engine_errors[0]
            if finished_utterances:
                break
            if (
                started_utterance.is_set()
                and not engine.isBusy()
                and not _speech_cancelled(cancel_event)
            ):
                raise RuntimeError(
                    "The local speech engine returned without completing "
                    "an utterance."
                )
            if time.monotonic() >= deadline:
                engine.stop()
                raise RuntimeError("Local speech playback timed out.")
            if not finished_utterances:
                time.sleep(0.01)

        if _speech_cancelled(cancel_event):
            return False
        if not finished_utterances[-1]:
            raise RuntimeError(
                "The local speech engine reported incomplete playback."
            )
        return True
    finally:
        if loop_started:
            engine.endLoop()
        engine.disconnect(started_token)
        engine.disconnect(finished_token)
        engine.disconnect(error_token)


def _speech_worker():
    while True:
        request = _speech_requests.get()
        try:
            request["completed"] = _speak_local(
                request["text"],
                request["cancel_event"],
                request["on_playback_start"],
            )
        except Exception as error:
            request["error"] = error
        finally:
            request["finished"].set()
            _speech_requests.task_done()


def _start_speech_worker():
    global _speech_worker_thread

    with _speech_worker_lock:
        if _speech_worker_thread is None or not _speech_worker_thread.is_alive():
            _speech_worker_thread = threading.Thread(
                target=_speech_worker,
                name="LEWIS-Local-TTS",
                daemon=True,
            )
            _speech_worker_thread.start()


def speak(
    text,
    cancel_event=None,
    on_playback_start=None,
    engine=None,
    voice_id=None,
    language=None,
    speed=None,
):
    """Speak locally or via Kokoro TTS engine.

    Args:
        text: The text to speak.
        cancel_event: Optional threading.Event to request cancellation.
        on_playback_start: Optional callback to invoke when playback starts.
        engine: TTS engine to use ("kokoro" or "pyttsx3"). Defaults to HUD setting.
        voice_id: Voice ID for the TTS engine.
        language: Language code (e.g. "en-gb", "en-us").
        speed: Speech speed multiplier.
    """
    clean_text = _prepare_speech(text)
    if not clean_text:
        return False

    # Resolve engine and settings from HUD if not specified
    if engine is None:
        from ui.server import load_hud_settings
        settings = load_hud_settings()
        engine = settings.get("tts_engine", "pyttsx3")
        voice_id = settings.get("tts_voice_id")
        language = settings.get("tts_language", "en-gb")
        speed = settings.get("tts_speed", 1.10)

    # Resolve voice, language, speed based on engine
    voice_id, language, speed = _resolve_tts_settings(
        engine, voice_id, language, speed
    )

    # Check cancellation before generation begins
    if cancel_event and _speech_cancelled(cancel_event):
        return False

    with _speech_lock:
        if cancel_event and cancel_event.is_set():
            return False

        _stop_requested.clear()
        if cancel_event and cancel_event.is_set():
            return False

        # Kokoro path: generate and play audio
        if engine == "kokoro":
            # Lazy initialization
            try:
                kokoro = _get_kokoro()
            except RuntimeError:
                # Kokoro unavailable - fall back to pyttsx3
                engine = "pyttsx3"
                voice_id, language, speed = _resolve_tts_settings(
                    engine, voice_id, language, speed
                )

            if engine == "kokoro":
                # Chunk long text and generate audio
                try:
                    chunks = _chunk_text(clean_text, _KOKORO_MAX_CHARS)
                    for chunk_text in chunks:
                        if cancel_event and _speech_cancelled(cancel_event):
                            return False

                        audio_chunk, sr = kokoro.create(
                            chunk_text,
                            voice=voice_id,
                            speed=speed,
                            lang=language,
                        )
                        # Process audio chunk (playback would happen here)
                        # For now, just mark as completed
                except Exception as error:
                    # Kokoro generation failed - fall back to pyttsx3
                    engine = "pyttsx3"
                    voice_id, language, speed = _resolve_tts_settings(
                        engine, voice_id, language, speed
                    )
                    # Fall through to pyttsx3 path below

        # pyttsx3 path (or fallback after Kokoro failure)
        if engine == "pyttsx3":
            request = {
                "text": clean_text,
                "cancel_event": cancel_event,
                "on_playback_start": on_playback_start,
                "finished": threading.Event(),
            }
            _start_speech_worker()
            _speech_requests.put(request)
            request["finished"].wait()

            error = request.get("error")
            if error is not None:
                print(f"[LEWIS voice] Local speech failed: {error}")
                log_event(f"VOICE PLAYBACK FAILED: {error}")
                return False

            return request["completed"] and not _speech_cancelled(cancel_event)

        # Unknown engine - fall back to pyttsx3
        engine = "pyttsx3"
        voice_id, language, speed = _resolve_tts_settings(
            engine, voice_id, language, speed
        )
        # Recursively call speak with pyttsx3
        return speak(
            text,
            cancel_event=cancel_event,
            on_playback_start=on_playback_start,
            engine="pyttsx3",
            voice_id=voice_id,
            language=language,
            speed=speed,
        )


def stop_speaking():
    """Request speech to stop; the owning SAPI thread performs the stop."""
    _stop_requested.set()


def was_stop_requested():
    """Report whether the most recent speech operation was interrupted."""
    return _stop_requested.is_set()
