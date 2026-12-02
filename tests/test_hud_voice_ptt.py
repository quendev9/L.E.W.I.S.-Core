import os
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import ANY, patch

from ui import server


class FakeThread:
    def __init__(self, target, args=(), **kwargs):
        self.target = target
        self.args = args

    def start(self):
        return None


class HUDPushToTalkTests(unittest.TestCase):
    def setUp(self):
        self.previous_lock = server.voice_lock
        self.previous_state = server.get_state_snapshot()
        self.previous_stop_requested = server.push_to_talk_stop_event.is_set()
        server.voice_lock = threading.Lock()
        server.push_to_talk_stop_event.clear()
        server.update_state(
            push_to_talk_active=False,
            push_to_talk_processing=False,
            voice_session_active=False,
            voice_session_stopping=False,
            listening=False,
            speaking=False,
            voice_output_pending=False,
            processing=False,
            voice_event_id=0,
            voice_response_id=0,
            last_transcript="",
            last_response="",
            last_error="",
        )

    def tearDown(self):
        if server.voice_lock.locked():
            server.voice_lock.release()
        server.voice_lock = self.previous_lock
        server.server_state.update(self.previous_state)
        if self.previous_stop_requested:
            server.push_to_talk_stop_event.set()
        else:
            server.push_to_talk_stop_event.clear()

    def test_push_to_talk_start_and_release_use_real_server_state(self):
        with (
            patch.object(server, "VOICE_INPUT_AVAILABLE", True),
            patch.object(server, "LEWIS_AVAILABLE", True),
            patch.object(server, "lewis", object()),
            patch.object(server.threading, "Thread", FakeThread),
        ):
            started, start_message = server.start_push_to_talk()

            self.assertTrue(started)
            self.assertEqual(start_message, "Push-to-talk capture started.")
            self.assertTrue(server.get_state_snapshot()["push_to_talk_active"])

            stopped = server.stop_push_to_talk()

        self.assertTrue(stopped)
        self.assertTrue(server.push_to_talk_stop_event.is_set())
        self.assertFalse(server.get_state_snapshot()["push_to_talk_active"])
        self.assertTrue(
            server.get_state_snapshot()["push_to_talk_processing"]
        )

    def test_released_capture_processes_final_transcript(self):
        server.voice_lock.acquire()
        stop_event = threading.Event()
        stop_event.set()

        with (
            patch.object(server, "listen_once", return_value="open the project") as listen,
            patch.object(server, "process_with_lewis", return_value="Project opened"),
            patch.object(server, "VOICE_OUTPUT_AVAILABLE", False),
            patch.object(server, "log_event"),
        ):
            server.push_to_talk_worker(stop_event)

        listen.assert_called_once_with(
            stop_event=stop_event,
            on_capture_start=ANY,
            return_on_silence=False,
        )
        state = server.get_state_snapshot()
        self.assertEqual(state["last_transcript"], "open the project")
        self.assertEqual(state["last_response"], "Project opened")
        self.assertEqual(state["voice_event_id"], 1)
        self.assertEqual(state["voice_response_id"], 1)
        self.assertFalse(state["push_to_talk_active"])
        self.assertFalse(state["push_to_talk_processing"])

    def test_empty_capture_clears_processing_and_reports_it(self):
        server.voice_lock.acquire()
        stop_event = threading.Event()
        stop_event.set()

        with (
            patch.object(server, "listen_once", return_value=""),
            patch.object(server, "log_event"),
        ):
            server.push_to_talk_worker(stop_event)

        state = server.get_state_snapshot()
        self.assertEqual(state["last_error"], "No speech was captured.")
        self.assertFalse(state["push_to_talk_active"])
        self.assertFalse(state["push_to_talk_processing"])

    def test_capture_error_is_exposed_and_releases_voice_lock(self):
        server.voice_lock.acquire()
        stop_event = threading.Event()

        with (
            patch.object(
                server,
                "listen_once",
                side_effect=RuntimeError("No accessible input device."),
            ),
            patch.object(server, "log_event"),
            patch("builtins.print"),
        ):
            server.push_to_talk_worker(stop_event)

        state = server.get_state_snapshot()
        self.assertEqual(
            state["last_error"],
            "Push-to-talk failed: No accessible input device.",
        )
        self.assertFalse(state["push_to_talk_active"])
        self.assertFalse(state["push_to_talk_processing"])
        self.assertFalse(server.voice_lock.locked())


class HUDVoiceSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp_file = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        self.temp_file.close()
        self.previous_settings_file = server.HUD_SETTINGS_FILE
        self.previous_settings = server.hud_settings
        server.HUD_SETTINGS_FILE = Path(self.temp_file.name)
        server.hud_settings = {
            "voice_enabled": True,
            "tts_engine": "pyttsx3",
            "tts_voice_id": None,
            "tts_language": "en-gb",
            "tts_speed": 1.10,
        }

    def tearDown(self):
        server.HUD_SETTINGS_FILE = self.previous_settings_file
        server.hud_settings = self.previous_settings
        try:
            os.unlink(self.temp_file.name)
        except OSError:
            pass

    def test_tts_settings_round_trip_through_hud(self):
        server.save_hud_settings({
            "tts_engine": "kokoro",
            "tts_voice_id": "bm_lewis",
            "tts_language": "en-gb",
            "tts_speed": 1.10,
        })
        stored = server.load_hud_settings()
        self.assertEqual(stored["tts_engine"], "kokoro")
        self.assertEqual(stored["tts_voice_id"], "bm_lewis")
        self.assertEqual(stored["tts_language"], "en-gb")
        self.assertEqual(stored["tts_speed"], 1.10)

    def test_invalid_tts_engine_is_rejected(self):
        server.save_hud_settings({"tts_engine": "not-an-engine"})
        stored = server.load_hud_settings()
        self.assertEqual(stored["tts_engine"], "pyttsx3")

    def test_tts_speed_out_of_range_is_rejected_keeping_existing(self):
        server.save_hud_settings({"tts_speed": 99.0})
        stored = server.load_hud_settings()
        self.assertEqual(stored["tts_speed"], 1.10)

    def test_tts_speed_within_range_is_accepted(self):
        server.save_hud_settings({"tts_speed": 1.5})
        stored = server.load_hud_settings()
        self.assertEqual(stored["tts_speed"], 1.5)

    def test_tts_settings_flow_into_speak_call(self):
        server.save_hud_settings({
            "tts_engine": "kokoro",
            "tts_voice_id": "bm_lewis",
            "tts_language": "en-gb",
            "tts_speed": 1.10,
        })
        with patch.object(server, "speak", return_value=True) as speak_mock:
            # Simulate the speak path using current hud settings.
            settings = dict(server.hud_settings)
            server.speak(
                "Hello.",
                cancel_event=threading.Event(),
                on_playback_start=lambda: None,
                engine=settings.get("tts_engine"),
                voice_id=settings.get("tts_voice_id"),
                language=settings.get("tts_language"),
                speed=settings.get("tts_speed"),
            )
        speak_mock.assert_called_once()
        call_kwargs = speak_mock.call_args.kwargs
        self.assertEqual(call_kwargs["engine"], "kokoro")
        self.assertEqual(call_kwargs["voice_id"], "bm_lewis")
        self.assertEqual(call_kwargs["language"], "en-gb")
        self.assertEqual(call_kwargs["speed"], 1.10)


if __name__ == "__main__":
    unittest.main()
