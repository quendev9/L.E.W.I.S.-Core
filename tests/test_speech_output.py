import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from voice import speech_output

_ORIGINAL_GET_KOKORO = speech_output._get_kokoro


class FakeSpeechEngine:
    def __init__(self, completed=True, finish_on_iterate=True):
        self.callbacks = {}
        self.completed = completed
        self.finish_on_iterate = finish_on_iterate
        self.busy = False
        self.spoken_text = None

    def connect(self, event, callback):
        self.callbacks[event] = callback
        return event

    def disconnect(self, token):
        self.callbacks.pop(token, None)

    def say(self, text):
        self.spoken_text = text
        self.busy = True
        self.callbacks["started-utterance"]("test")

    def startLoop(self, use_driver_loop):
        pass

    def iterate(self):
        if self.finish_on_iterate:
            self.busy = False
            self.callbacks["finished-utterance"]("test", self.completed)
        else:
            self.busy = False

    def isBusy(self):
        return self.busy

    def endLoop(self):
        pass

    def stop(self):
        self.completed = False


class SpeechOutputTests(unittest.TestCase):
    def test_prepare_speech_removes_markdown_without_losing_content(self):
        markdown = (
            "# Release notes\n\n"
            "**Bold** and *italic* text, plus ~~removed~~ text.\n"
            "[Documentation](https://example.com/guide?q=42)\n"
            "- First item\n"
            "2. Second item with 12 steps.\n"
            "> Quoted text.\n"
            "`openai/gpt-oss-120b`\n"
            "```python\nprint('value 42')\n```"
        )

        spoken = speech_output._prepare_speech(markdown)

        self.assertIn("Release notes", spoken)
        self.assertIn("Bold and italic text", spoken)
        self.assertIn("removed text", spoken)
        self.assertIn(
            "Documentation (https://example.com/guide?q=42)",
            spoken,
        )
        self.assertIn("First item", spoken)
        self.assertIn("2. Second item with 12 steps.", spoken)
        self.assertIn("Quoted text.", spoken)
        self.assertIn("openai/gpt-oss-120b", spoken)
        self.assertIn("print('value 42')", spoken)
        self.assertNotIn("#", spoken)
        self.assertNotIn("**", spoken)
        self.assertNotIn("```", spoken)
        self.assertNotIn("`", spoken)

    def test_local_speech_reports_start_and_completed_utterance(self):
        engine = FakeSpeechEngine()
        playback_started = Mock()

        with (
            patch.object(speech_output, "_get_engine", return_value=engine),
            patch.object(speech_output, "log_event"),
        ):
            completed = speech_output._speak_local(
                "A bold response.",
                on_playback_start=playback_started,
            )

        self.assertTrue(completed)
        self.assertEqual(engine.spoken_text, "A bold response.")
        playback_started.assert_called_once_with()
        self.assertEqual(engine.callbacks, {})

    def test_speak_uses_local_voice_and_propagates_failure(self):
        with (
            patch.object(speech_output, "_speak_local", return_value=True) as speak_local,
        ):
            self.assertTrue(
                speech_output.speak("A bold response.", engine="pyttsx3")
            )

        speak_local.assert_called_once()

    def test_speak_does_not_report_success_when_local_engine_fails(self):
        with (
            patch.object(
                speech_output,
                "_speak_local",
                side_effect=RuntimeError("No Windows speech voice is available."),
            ),
            patch.object(speech_output, "log_event") as log_event,
            patch("builtins.print") as print_error,
        ):
            self.assertFalse(speech_output.speak("A response.", engine="pyttsx3"))

        self.assertIn("No Windows speech voice is available.", str(print_error.call_args))
        self.assertIn("No Windows speech voice is available.", str(log_event.call_args))

    def test_local_engine_uses_one_thread_across_callers(self):
        worker_threads = []
        results = []

        def fake_speak(text, cancel_event=None, on_playback_start=None):
            worker_threads.append(threading.current_thread().ident)
            return True

        def call_speak():
            results.append(speech_output.speak("A response.", engine="pyttsx3"))

        with patch.object(speech_output, "_speak_local", side_effect=fake_speak):
            callers = [
                threading.Thread(target=call_speak),
                threading.Thread(target=call_speak),
            ]
            for caller in callers:
                caller.start()
            for caller in callers:
                caller.join(timeout=2)

        self.assertEqual(results, [True, True])
        self.assertEqual(len(set(worker_threads)), 1)

    def test_local_speech_reports_interruption_as_incomplete(self):
        cancel_event = threading.Event()
        engine = FakeSpeechEngine(completed=False)
        engine.iterate = lambda: (
            cancel_event.set(),
            setattr(engine, "busy", False),
            engine.callbacks["finished-utterance"]("test", False),
        )

        with (
            patch.object(speech_output, "_get_engine", return_value=engine),
            patch.object(speech_output, "log_event"),
        ):
            completed = speech_output._speak_local(
                "A response.",
                cancel_event=cancel_event,
            )

        self.assertFalse(completed)

    def test_local_speech_rejects_missing_completion_event(self):
        engine = FakeSpeechEngine(finish_on_iterate=False)

        with (
            patch.object(speech_output, "_get_engine", return_value=engine),
            patch.object(speech_output, "log_event"),
        ):
            with self.assertRaisesRegex(RuntimeError, "without completing"):
                speech_output._speak_local("A response.")


if __name__ == "__main__":
    unittest.main()

class FakeKokoro:
    """Mock Kokoro ONNX for testing."""
    def __init__(self, sample_rate=24000, fail=False, voices=None):
        self.sample_rate = sample_rate
        self.fail = fail
        self.created = []
        self.voices = voices or {"bm_lewis": None}

    def create(self, text, voice=None, speed=None, lang=None):
        if self.fail:
            raise RuntimeError("kokoro model failure")
        self.created.append((text, voice, speed, lang))
        import numpy as np
        return np.zeros(int(self.sample_rate * 0.1), dtype=np.float32), self.sample_rate

    async def create_stream(self, text, voice=None, speed=None, lang=None, **kwargs):
        """Async generator mock for Kokoro create_stream()."""
        if self.fail:
            raise RuntimeError("kokoro model failure")
        self.created.append((text, voice, speed, lang))
        import numpy as np
        chunk = np.zeros(int(self.sample_rate * 0.1), dtype=np.float32)
        yield (chunk, self.sample_rate)


class KokoroSpeechOutputTests(unittest.TestCase):
    def setUp(self):
        self.fake_kokoro = FakeKokoro()
        patcher = patch.object(speech_output, "_get_kokoro", return_value=self.fake_kokoro)
        patcher.start()
        self.sounddevice = patch.object(speech_output, "sd").start()
        self.sounddevice.get_stream.return_value = SimpleNamespace(active=False)
        speech_output._KOKORO = None

    def tearDown(self):
        patch.stopall()

    def test_kokoro_initialization_uses_project_model_paths(self):
        speech_output._KOKORO = None
        with (
            patch.object(speech_output.kokoro_onnx, "Kokoro") as kokoro_class,
            patch.object(speech_output, "log_event"),
        ):
            instance = _ORIGINAL_GET_KOKORO()

        model_path, = kokoro_class.call_args.args
        self.assertEqual(
            model_path,
            str(speech_output._PROJECT_ROOT / "models" / "kokoro" / "kokoro-v0_19.int8.onnx"),
        )
        self.assertEqual(
            kokoro_class.call_args.kwargs["voices_path"],
            str(speech_output._PROJECT_ROOT / "models" / "kokoro" / "voices.bin"),
        )
        self.assertIs(instance, kokoro_class.return_value)

    def test_kokoro_uses_defaults_when_engine_selected(self):
        playback_started = Mock()
        result = speech_output.speak(
            "Hello LEWIS.", engine="kokoro", on_playback_start=playback_started
        )
        self.assertTrue(result)
        self.assertEqual(len(self.fake_kokoro.created), 1)
        text, voice, speed, lang = self.fake_kokoro.created[0]
        self.assertEqual(text, "Hello LEWIS.")
        self.assertEqual(voice, "bm_lewis")
        self.assertEqual(speed, 1.10)
        self.assertEqual(lang, "en-gb")
        playback_started.assert_called_once()
        self.sounddevice.play.assert_called_once()
        self.assertEqual(
            self.sounddevice.play.call_args.kwargs["samplerate"],
            self.fake_kokoro.sample_rate,
        )

    def test_kokoro_uses_configured_voice_language_speed(self):
        speech_output.speak(
            "Hello.", engine="kokoro", voice_id="bf_emma", language="en-au", speed=1.25
        )
        self.assertEqual(len(self.fake_kokoro.created), 1)
        _, voice, speed, lang = self.fake_kokoro.created[0]
        self.assertEqual(voice, "bf_emma")
        self.assertEqual(speed, 1.25)
        self.assertEqual(lang, "en-au")

    def test_pyttsx3_used_when_engine_is_pyttsx3(self):
        with patch.object(speech_output, "_speak_local") as local:
            local.return_value = True
            speech_output.speak("Hello.", engine="pyttsx3")
            local.assert_called_once()

    def test_cancellation_before_generation(self):
        cancel_event = threading.Event()
        cancel_event.set()
        result = speech_output.speak("Hello.", engine="kokoro", cancel_event=cancel_event)
        self.assertFalse(result)
        self.assertEqual(len(self.fake_kokoro.created), 0)

    def test_long_response_is_chunked(self):
        long_text = ". ".join(
            f"Sentence number {i} has enough words to exercise the Kokoro chunking limit"
            for i in range(12)
        )
        with patch.object(speech_output, "_speak_local") as local:
            local.return_value = True
            speech_output.speak(long_text, engine="kokoro")
        self.assertGreater(len(self.fake_kokoro.created), 1)
        self.assertTrue(all(
            len(chunk[0]) <= speech_output._KOKORO_MAX_CHARS + 1
            for chunk in self.fake_kokoro.created
        ))

    def test_kokoro_playback_failure_logs_and_uses_local_fallback(self):
        self.sounddevice.play.side_effect = RuntimeError("No output device")
        with (
            patch.object(speech_output, "_speak_local", return_value=True) as local,
            patch.object(speech_output, "log_event") as log_event,
        ):
            result = speech_output.speak("Hello.", engine="kokoro")

        self.assertTrue(result)
        local.assert_called_once()
        self.assertTrue(any(
            "KOKORO FAILED, FALLING BACK TO PYTTSX3" in str(call)
            for call in log_event.call_args_list
        ))

    def test_cancellation_during_kokoro_playback_stops_audio(self):
        cancel_event = threading.Event()
        self.sounddevice.get_stream.return_value = SimpleNamespace(active=True)
        with patch.object(speech_output, "log_event"):
            result = speech_output.speak(
                "Hello.",
                engine="kokoro",
                cancel_event=cancel_event,
                on_playback_start=cancel_event.set,
            )

        self.assertFalse(result)
        self.sounddevice.stop.assert_called_once()
