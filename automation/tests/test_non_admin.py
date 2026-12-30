"""Tests for non-admin operation, Windows UIPI detection/recovery, and asInvoker manifest packaging."""
import importlib
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from automation.core import capture, inputs, runner, window
from automation.core.inputs import InputBlockedError
from automation.core.window import ERROR_ACCESS_DENIED, SW_RESTORE, UIPI_PAUSE_REASON
from automation.tasks import coffee, combat, hilbert

REPO = Path(__file__).resolve().parents[2]


class WindowNonAdminTest(unittest.TestCase):
    def setUp(self):
        self._orig_probe_msg = window._UIPI_PROBE_MSG
        window._UIPI_PROBE_MSG = 0

    def tearDown(self):
        window._UIPI_PROBE_MSG = self._orig_probe_msg

    def test_is_uipi_blocked_true_only_on_access_denied(self):
        u32 = mock.Mock()
        u32.RegisterWindowMessageW.return_value = 0xC123
        with mock.patch.object(window, "user32", u32):
            u32.PostMessageW.return_value = 1
            with mock.patch.object(window, "_last_error", return_value=0):
                self.assertFalse(window.is_uipi_blocked(42))

            u32.PostMessageW.return_value = 0
            with mock.patch.object(window, "_last_error", return_value=ERROR_ACCESS_DENIED):
                self.assertTrue(window.is_uipi_blocked(42))

            u32.PostMessageW.return_value = 0
            with mock.patch.object(window, "_last_error", return_value=1400):
                self.assertFalse(window.is_uipi_blocked(42))

            self.assertFalse(window.is_uipi_blocked(0))
            u32.RegisterWindowMessageW.assert_called_once_with("SilverPalaceBureau.UipiProbe")

    def test_check_access_denied_reports_uipi_not_admin_terminal(self):
        with mock.patch.object(window, "_last_error", return_value=ERROR_ACCESS_DENIED):
            with self.assertRaises(PermissionError) as ctx:
                window._check(False, "SetWindowPos")
        self.assertIn(UIPI_PAUSE_REASON, str(ctx.exception))
        self.assertNotIn("admin terminal", str(ctx.exception).lower())

        with mock.patch.object(window, "_last_error", return_value=87):
            with self.assertRaises(OSError) as ctx2:
                window._check(False, "SetWindowPos")
        self.assertNotIsInstance(ctx2.exception, PermissionError)

    def test_focus_handles_attach_failure_same_thread_and_iconic(self):
        u32, k32 = mock.Mock(), mock.Mock()
        u32.GetForegroundWindow.return_value = 99
        u32.GetWindowThreadProcessId.return_value = 200
        k32.GetCurrentThreadId.return_value = 100
        u32.AttachThreadInput.return_value = 0  # denied by UIPI
        u32.IsIconic.return_value = 1

        with mock.patch.object(window, "user32", u32), \
                mock.patch.object(window, "kernel32", k32), \
                mock.patch.object(window, "is_foreground", return_value=False), \
                mock.patch.object(window.time, "sleep"):
            self.assertFalse(window.focus(77))
        u32.AttachThreadInput.assert_called_once_with(100, 200, True)
        u32.ShowWindowAsync.assert_called_once_with(77, SW_RESTORE)
        u32.BringWindowToTop.assert_called_once_with(77)
        u32.SetForegroundWindow.assert_called_once_with(77)

        # Same thread: AttachThreadInput must not be called; non-iconic skips ShowWindowAsync
        u32.reset_mock()
        u32.GetForegroundWindow.return_value = 99
        u32.GetWindowThreadProcessId.return_value = 100
        k32.GetCurrentThreadId.return_value = 100
        u32.IsIconic.return_value = 0
        with mock.patch.object(window, "user32", u32), \
                mock.patch.object(window, "kernel32", k32), \
                mock.patch.object(window, "is_foreground", return_value=True):
            self.assertTrue(window.focus(77))
        u32.AttachThreadInput.assert_not_called()
        u32.ShowWindowAsync.assert_not_called()


class InputsAndCaptureNonAdminTest(unittest.TestCase):
    def test_send_raises_input_blocked_on_err_0_or_5(self):
        u32 = mock.Mock()
        u32.SendInput.return_value = 0
        with mock.patch.object(inputs, "user32", u32):
            for err in (0, ERROR_ACCESS_DENIED):
                with mock.patch.object(inputs, "_last_error", return_value=err):
                    with self.assertRaises(InputBlockedError):
                        inputs.key_down("w")
            with mock.patch.object(inputs, "_last_error", return_value=87):
                with self.assertRaises(OSError) as ctx:
                    inputs.key_down("w")
                self.assertNotIsInstance(ctx.exception, InputBlockedError)

    def test_post_helpers_raise_input_blocked_on_access_denied(self):
        u32 = mock.Mock()
        u32.PostMessageW.return_value = 0
        calls = [
            lambda: inputs.post_activate(10),
            lambda: inputs.post_mouse_down(10, "left", 1, 2),
            lambda: inputs.post_mouse_up(10, "left", 1, 2),
            lambda: inputs.post_mouse_move(10, 1, 2),
            lambda: inputs.post_mouse_wheel(10, 1, 1, 2),
            lambda: inputs.post_key_down(10, "w"),
            lambda: inputs.post_key_up(10, "w"),
        ]
        with mock.patch.object(inputs, "user32", u32), \
                mock.patch.object(inputs, "_last_error", return_value=ERROR_ACCESS_DENIED):
            for fn in calls:
                with self.assertRaises(InputBlockedError):
                    fn()

    def test_window_roi_capture_uses_desktop_dc_and_logs_uipi_once(self):
        u32, g32 = mock.Mock(), mock.Mock()
        u32.GetDC.return_value = 111
        g32.CreateCompatibleDC.side_effect = [201, 202]
        g32.CreateCompatibleBitmap.side_effect = [301, 302]
        g32.SelectObject.return_value = 401
        u32.PrintWindow.return_value = 0

        cap = capture.WindowRoiCapture()
        with mock.patch.object(capture, "user32", u32), \
                mock.patch.object(capture, "gdi32", g32), \
                mock.patch.object(capture, "_last_error", return_value=ERROR_ACCESS_DENIED), \
                self.assertLogs(capture.log, "WARNING") as logs:
            self.assertIsNone(cap.capture_roi_bgr(55, 1920, 1080, 0, 0, 100, 100))
            self.assertIsNone(cap.capture_roi_bgr(55, 1920, 1080, 0, 0, 100, 100))
            cap.close()
        u32.GetDC.assert_called_once_with(None)
        u32.ReleaseDC.assert_called_once_with(None, 111)
        self.assertEqual(len(logs.output), 1)
        self.assertIn(UIPI_PAUSE_REASON, logs.output[0])


class RunnerNonAdminTest(unittest.TestCase):
    def test_runner_does_not_check_admin_and_warns_on_uipi_block(self):
        args = runner.add_common_args(runner.argparse.ArgumentParser()).parse_args(["--start-enabled", "--max-steps", "1"])
        u32 = mock.Mock()
        u32.GetAsyncKeyState.return_value = 0
        steps = []
        with mock.patch.object(runner, "user32", u32), \
                mock.patch.object(runner.window, "is_valid", side_effect=[False, True]), \
                mock.patch.object(runner.window, "find_game_window", return_value=77), \
                mock.patch.object(runner.window, "is_uipi_blocked", return_value=True) as probe, \
                mock.patch.object(runner.window, "is_foreground", return_value=True), \
                mock.patch.object(runner.time, "sleep"), \
                self.assertLogs(runner.log, "WARNING") as logs:
            runner.run(lambda ctx: steps.append(ctx.hwnd), args, interval=0.0, jitter=0.0)
        probe.assert_called_once_with(77)
        self.assertEqual(steps, [77])
        self.assertTrue(any(UIPI_PAUSE_REASON in line for line in logs.output))


class TaskUipiHandlingTest(unittest.TestCase):
    def test_combat_pauses_cleanly_when_uipi_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            live = Path(td)
            stop = live / "stop"
            with mock.patch.object(combat, "PromptDetector"), mock.patch.object(combat, "CombatHud"):
                assist = combat.CombatAssist(start_enabled=True, dry_run=False, no_game=False,
                                             live_dir=live, stop_file=stop)
            assist.keys = mock.Mock()
            assist.keys.poll.return_value = set()

            def stop_on_sleep(_sec):
                stop.touch()

            with mock.patch.object(combat.window, "find_game_window", return_value=42), \
                    mock.patch.object(combat.window, "is_uipi_blocked", return_value=True), \
                    mock.patch.object(combat.user32, "GetForegroundWindow", return_value=42), \
                    mock.patch.object(combat.time, "sleep", side_effect=stop_on_sleep):
                self.assertEqual(assist.run(), "stop-file")
            st = json.loads((live / "status.json").read_text(encoding="utf-8"))
            self.assertTrue(st["uipiBlocked"])
            self.assertEqual(st["pauseReason"], UIPI_PAUSE_REASON)

    def test_combat_catches_runtime_input_blocked_error(self):
        with tempfile.TemporaryDirectory() as td:
            live = Path(td)
            with mock.patch.object(combat, "PromptDetector"), mock.patch.object(combat, "CombatHud"):
                assist = combat.CombatAssist(start_enabled=True, dry_run=False, no_game=False, live_dir=live)
            with mock.patch.object(combat.inputs, "post_activate", side_effect=InputBlockedError(5, "blocked")):
                assist._hold_lmb("bg", hwnd=42, cx=100, cy=100)
            self.assertTrue(assist.uipi_blocked)
            self.assertIsNone(assist.lmb_mode)
            st = json.loads((live / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(st["state"], "paused")
            self.assertTrue(st["uipiBlocked"])
            self.assertEqual(st["pauseReason"], UIPI_PAUSE_REASON)

        # In run(), InputBlockedError inside _trigger_defense must NOT be overwritten to "watching"
        with tempfile.TemporaryDirectory() as td:
            live = Path(td)
            stop = live / "stop"
            with mock.patch.object(combat, "PromptDetector"), mock.patch.object(combat, "CombatHud"):
                assist = combat.CombatAssist(start_enabled=True, auto_lock=False, always_hold=True,
                                             dry_run=False, no_game=False, live_dir=live, stop_file=stop)
            assist.keys = mock.Mock()
            assist.keys.poll.return_value = set()
            assist.detector.detect.return_value = ("parry", {"parry_score": 0.9, "dodge_score": 0.1, "pad_score": 0.0})
            paused_status = {}

            def stop_on_uipi_sleep(sec):
                if sec >= 0.35:
                    paused_status.update(json.loads((live / "status.json").read_text(encoding="utf-8")))
                    stop.touch()

            with mock.patch.object(combat.window, "find_game_window", return_value=42), \
                    mock.patch.object(combat.window, "is_uipi_blocked", return_value=False), \
                    mock.patch.object(combat.window, "is_minimized", return_value=False), \
                    mock.patch.object(combat.window, "client_rect", return_value=(0, 0, 1920, 1080)), \
                    mock.patch.object(combat.window, "is_foreground", return_value=True), \
                    mock.patch.object(combat.user32, "GetForegroundWindow", return_value=42), \
                    mock.patch.object(combat, "is_cursor_visible", return_value=False), \
                    mock.patch.object(combat.capture, "capture_screen_bgr", return_value=mock.Mock()), \
                    mock.patch.object(combat.inputs, "mouse_down"), \
                    mock.patch.object(combat.inputs, "mouse_up"), \
                    mock.patch.object(combat.inputs, "mouse_tap", side_effect=InputBlockedError(5, "blocked")), \
                    mock.patch.object(combat.time, "sleep", side_effect=stop_on_uipi_sleep):
                self.assertEqual(assist.run(), "stop-file")
            self.assertEqual(paused_status["state"], "paused")
            self.assertTrue(paused_status["uipiBlocked"])
            self.assertEqual(paused_status["pauseReason"], UIPI_PAUSE_REASON)

    def test_hilbert_pauses_cleanly_when_uipi_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            live = Path(td)
            stop = live / "stop"
            with mock.patch.object(hilbert, "HilbertVision"), \
                    mock.patch.object(hilbert, "PromptDetector"), \
                    mock.patch.object(hilbert, "KeyEdge"), \
                    mock.patch.object(hilbert.threading, "Thread"):
                run = hilbert.HilbertRunner(live_dir=live, dry_run=False, no_game=False, stop_file=stop)
            run.keys.poll.return_value = set()
            paused_status = {}

            def stop_on_sleep(_sec):
                paused_status.update(json.loads((live / "status.json").read_text(encoding="utf-8")))
                stop.touch()

            with mock.patch.object(hilbert.window, "find_game_window", return_value=42), \
                    mock.patch.object(hilbert.window, "is_uipi_blocked", return_value=True), \
                    mock.patch.object(hilbert.time, "sleep", side_effect=stop_on_sleep):
                self.assertEqual(run.run(), "stop-file")
            self.assertEqual(paused_status["phase"], "paused")
            self.assertEqual(paused_status["detail"], UIPI_PAUSE_REASON)
            self.assertTrue(paused_status["uipiBlocked"])

    def test_hilbert_catches_runtime_input_blocked_error(self):
        with tempfile.TemporaryDirectory() as td:
            live = Path(td)
            stop = live / "stop"
            with mock.patch.object(hilbert, "HilbertVision"), \
                    mock.patch.object(hilbert, "PromptDetector"), \
                    mock.patch.object(hilbert, "KeyEdge"), \
                    mock.patch.object(hilbert.threading, "Thread"):
                run = hilbert.HilbertRunner(live_dir=live, dry_run=False, no_game=False, stop_file=stop)
            run.keys.poll.return_value = set()
            run._win_cap = mock.Mock()
            run._win_cap.capture_roi_bgr.return_value = mock.Mock()
            paused_status = {}

            def stop_on_sleep(_sec):
                paused_status.update(json.loads((live / "status.json").read_text(encoding="utf-8")))
                stop.touch()

            with mock.patch.object(hilbert.window, "find_game_window", return_value=42), \
                    mock.patch.object(hilbert.window, "is_uipi_blocked", return_value=False), \
                    mock.patch.object(hilbert.window, "focus", return_value=False), \
                    mock.patch.object(hilbert.window, "is_minimized", return_value=False), \
                    mock.patch.object(hilbert.window, "client_rect", return_value=(0, 0, 1600, 900)), \
                    mock.patch.object(hilbert.window, "is_foreground", return_value=False), \
                    mock.patch.object(run, "_bg_tick", side_effect=InputBlockedError(5, "blocked")), \
                    mock.patch.object(hilbert.time, "sleep", side_effect=stop_on_sleep):
                self.assertEqual(run.run(), "stop-file")
            self.assertEqual(paused_status["phase"], "paused")
            self.assertEqual(paused_status["detail"], UIPI_PAUSE_REASON)
            self.assertTrue(paused_status["uipiBlocked"])

    def test_coffee_refuses_uipi_blocked_and_guards_finally_keyup(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(coffee.logging, "basicConfig"), \
                    mock.patch.object(coffee.logging, "FileHandler"), \
                    mock.patch.object(coffee.window, "find_game_window", return_value=1), \
                    mock.patch.object(coffee.window, "client_rect", return_value=(0, 0, 1920, 1080)), \
                    mock.patch.object(coffee.window, "is_uipi_blocked", return_value=True), \
                    self.assertLogs(coffee.log, "INFO") as logs:
                with self.assertRaises(SystemExit) as ctx:
                    coffee.main(["--start-enabled", "--log-dir", td])
            self.assertEqual(str(ctx.exception), UIPI_PAUSE_REASON)
            self.assertIn(UIPI_PAUSE_REASON, logs.output[-1])
            st = json.loads((Path(td) / "status.json").read_text(encoding="utf-8"))
            self.assertTrue(st["uipiBlocked"])
            self.assertEqual(st["detail"], UIPI_PAUSE_REASON)

            # Standalone restart clears stale uipiBlocked flag when window is not UIPI-blocked
            with mock.patch.multiple(coffee, load_templates=mock.DEFAULT, Bot=mock.DEFAULT, Screen=mock.DEFAULT,
                                     ocr_engine=mock.DEFAULT, input_idle_seconds=lambda: 0.0, LOG_DIR=Path(td)), \
                    mock.patch.object(coffee.logging, "basicConfig"), \
                    mock.patch.object(coffee.logging, "FileHandler"), \
                    mock.patch.object(coffee.threading, "Thread"), \
                    mock.patch.object(coffee.window, "find_game_window", return_value=1), \
                    mock.patch.object(coffee.window, "client_rect", return_value=(0, 0, 1920, 1080)), \
                    mock.patch.object(coffee.window, "is_uipi_blocked", return_value=False), \
                    mock.patch.object(coffee.window, "focus", return_value=True), \
                    mock.patch.object(coffee.runner, "run"), \
                    mock.patch.object(coffee.inputs, "key_up"):
                coffee.main(["--start-enabled", "--log-dir", td])
            st_cleared = json.loads((Path(td) / "status.json").read_text(encoding="utf-8"))
            self.assertFalse(st_cleared["uipiBlocked"])

        # Runtime InputBlockedError exits cleanly, writes uipiBlocked=True, and finally ignores OSError on key_up
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.multiple(coffee, load_templates=mock.DEFAULT, Bot=mock.DEFAULT, Screen=mock.DEFAULT,
                                     ocr_engine=mock.DEFAULT, input_idle_seconds=lambda: 0.0, LOG_DIR=Path(td)), \
                    mock.patch.object(coffee.logging, "basicConfig"), \
                    mock.patch.object(coffee.logging, "FileHandler"), \
                    mock.patch.object(coffee.threading, "Thread"), \
                    mock.patch.object(coffee.window, "find_game_window", return_value=1), \
                    mock.patch.object(coffee.window, "client_rect", return_value=(0, 0, 1920, 1080)), \
                    mock.patch.object(coffee.window, "is_uipi_blocked", return_value=False), \
                    mock.patch.object(coffee.window, "focus", return_value=True), \
                    mock.patch.object(coffee.runner, "run", side_effect=InputBlockedError(5, "blocked")), \
                    mock.patch.object(coffee.inputs, "key_up", side_effect=InputBlockedError(5, "blocked")):
                with self.assertRaises(SystemExit) as ctx:
                    coffee.main(["--start-enabled", "--log-dir", td])
            self.assertEqual(str(ctx.exception), UIPI_PAUSE_REASON)
            st = json.loads((Path(td) / "status.json").read_text(encoding="utf-8"))
            self.assertTrue(st["uipiBlocked"])
            self.assertEqual(st["detail"], UIPI_PAUSE_REASON)

    def test_gambit_writes_uipi_blocked_status(self):
        fake_mods = {}
        if "lupa" not in sys.modules:
            fake_mods["lupa"] = mock.MagicMock()
        with mock.patch.dict(sys.modules, fake_mods):
            gambit = importlib.import_module("automation.tasks.gambit")
            with tempfile.TemporaryDirectory() as td:
                with mock.patch.object(sys, "argv", ["gambit", "--live-dir", td]), \
                        mock.patch.object(gambit.logging, "basicConfig"), \
                        mock.patch.object(gambit.window, "find_game_window", return_value=55), \
                        mock.patch.object(gambit.window, "client_rect", return_value=(0, 0, 1600, 900)), \
                        mock.patch.object(gambit.window, "is_uipi_blocked", return_value=True):
                    gambit.main()
                st = json.loads((Path(td) / "status.json").read_text(encoding="utf-8"))
                self.assertEqual(st["phase"], "off")
                self.assertEqual(st["detail"], UIPI_PAUSE_REASON)
                self.assertTrue(st["uipiBlocked"])

            # Runtime InputBlockedError during bot.run() also writes uipiBlocked=True
            with tempfile.TemporaryDirectory() as td:
                fake_bot = mock.Mock(_rules=None, level=0, wins=0, losses=0)
                fake_bot.run.side_effect = InputBlockedError(5, "blocked")
                with mock.patch.object(sys, "argv", ["gambit", "--live-dir", td]), \
                        mock.patch.object(gambit.logging, "basicConfig"), \
                        mock.patch.object(gambit.window, "find_game_window", return_value=55), \
                        mock.patch.object(gambit.window, "client_rect", return_value=(0, 0, 1600, 900)), \
                        mock.patch.object(gambit.window, "is_uipi_blocked", return_value=False), \
                        mock.patch.object(gambit.window, "focus", return_value=True), \
                        mock.patch.object(gambit, "Bot", return_value=fake_bot):
                    gambit.main()
                st = json.loads((Path(td) / "status.json").read_text(encoding="utf-8"))
                self.assertEqual(st["phase"], "off")
                self.assertEqual(st["detail"], UIPI_PAUSE_REASON)
                self.assertTrue(st["uipiBlocked"])

    def test_routine_writes_uipi_blocked_status(self):
        fake_mods = {}
        if "lupa" not in sys.modules:
            fake_mods["lupa"] = mock.MagicMock()
        with mock.patch.dict(sys.modules, fake_mods):
            routine = importlib.import_module("automation.tasks.routine")
            with tempfile.TemporaryDirectory() as td:
                with mock.patch.object(sys, "argv", ["rewards", "--live-dir", td]), \
                        mock.patch.object(routine, "game_window", return_value=77), \
                        mock.patch.object(routine.window, "is_uipi_blocked", return_value=True):
                    routine.main("rewards")
                st = json.loads((Path(td) / "status.json").read_text(encoding="utf-8"))
                self.assertEqual(st["detail"], UIPI_PAUSE_REASON)
                self.assertTrue(st["uipiBlocked"])


class PackagingAndSourceGuardsTest(unittest.TestCase):
    def test_helper_manifest_is_as_invoker(self):
        manifest = REPO / "scripts/helper.manifest"
        self.assertTrue(manifest.is_file(), "scripts/helper.manifest must exist")
        text = manifest.read_text(encoding="utf-8")
        root = ET.fromstring(text)
        levels = [el.attrib for el in root.iter() if el.tag.endswith("requestedExecutionLevel")]
        self.assertEqual(levels, [{"level": "asInvoker", "uiAccess": "false"}])
        for forbidden in ("requireAdministrator", "highestAvailable", 'uiAccess="true"'):
            self.assertNotIn(forbidden, text)

    def test_release_script_uses_as_invoker_manifest_without_uac_flags(self):
        script = (REPO / "scripts/release.ps1").read_text(encoding="utf-8")
        self.assertIn("helper.manifest", script)
        self.assertIn("--manifest", script)
        self.assertNotIn("--uac-admin", script)
        self.assertNotIn("--uac-uiaccess", script)

    def test_no_admin_check_or_open_process_in_core(self):
        runner_src = (REPO / "automation/core/runner.py").read_text(encoding="utf-8")
        window_src = (REPO / "automation/core/window.py").read_text(encoding="utf-8")
        self.assertNotIn("IsUserAnAdmin", runner_src)
        self.assertNotIn("OpenProcess(", window_src)
        self.assertNotIn("OpenProcessToken", window_src)

    def test_llms_txt_copies_match(self):
        self.assertEqual(
            (REPO / "llms.txt").read_text(encoding="utf-8"),
            (REPO / "docs/llms.txt").read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
