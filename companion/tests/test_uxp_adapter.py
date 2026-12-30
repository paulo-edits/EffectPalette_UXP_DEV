"""Off-host tests for companion/uxp_execution_adapter.py.

The server is exercised end to end against an in-process QWebSocket client standing in for the
plugin: handshake, catalog pulls, request/response correlation, per-effect deadlines and the
reconnect/supersede lifecycle. Nothing here touches Premiere.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PySide6 import QtCore
from PySide6.QtNetwork import QAbstractSocket
from PySide6.QtWebSockets import QWebSocket

import uxp_execution_adapter as ux


QAbstractSocketConnected = QAbstractSocket.SocketState.ConnectedState
QAbstractSocketUnconnected = QAbstractSocket.SocketState.UnconnectedState


def pump(ms: int) -> None:
    """Run the Qt event loop for a while (signals only fire while it runs)."""
    deadline = QtCore.QDeadlineTimer(ms)
    while not deadline.hasExpired():
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        time.sleep(0.005)


def wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = QtCore.QDeadlineTimer(timeout_ms)
    while not deadline.hasExpired():
        if predicate():
            return True
        pump(20)
    return predicate()


class FakePlugin:
    """The plugin side of the protocol, as transport.js speaks it."""

    def __init__(self, port: int, token: str = ux.TRANSPORT_TOKEN):
        self.socket = QWebSocket()
        self.received: list[dict] = []
        self.acknowledged = False
        self.connected = False
        self.disconnected = False
        self.token = token
        self.socket.connected.connect(self._on_connected)
        self.socket.disconnected.connect(self._on_disconnected)
        self.socket.textMessageReceived.connect(self._on_message)
        self.socket.open(QtCore.QUrl(f"ws://localhost:{port}"))

    def _on_connected(self):
        self.connected = True
        self.send({"type": "hello", "schemaVersion": 1, "token": self.token})

    def _on_disconnected(self):
        self.disconnected = True

    def _on_message(self, raw: str):
        message = json.loads(raw)
        if message.get("type") == "hello-ack":
            self.acknowledged = bool(message.get("ok"))
            return
        self.received.append(message)

    def send(self, payload: dict):
        self.socket.sendTextMessage(json.dumps(payload))

    def reply(self, request: dict, *, ok: bool = True, data: dict | None = None, error: dict | None = None):
        response = {"ok": ok, "schemaVersion": 1, "actionType": request["type"], "requestId": request["requestId"]}
        if ok:
            response["data"] = data or {}
        else:
            response["error"] = error or {"code": "EXECUTION_FAILED", "message": "boom"}
        self.send(response)

    def requests_of(self, action_type: str) -> list[dict]:
        return [m for m in self.received if m.get("type") == action_type]

    def close(self):
        self.socket.close()


class PureHelperTests(unittest.TestCase):
    def test_transition_entries_tag_vendor_and_keep_exact_match_name(self):
        entries = ux.build_transition_entries(["ADBE Cross Dissolve", "BCC_RADIALWIPE", "BCC Radial WipePrTr", "Zoom"])
        by_match = {e["matchName"]: e for e in entries}
        self.assertEqual(by_match["ADBE Cross Dissolve"]["name"], "(Adobe) Cross Dissolve")
        # The glued all-caps BCC entry borrows the spelled-out form, but keeps its own matchName.
        self.assertEqual(by_match["BCC_RADIALWIPE"]["name"], "(BCC) Radial Wipe [BCC_RADIALWIPE]")
        self.assertEqual(by_match["BCC Radial WipePrTr"]["name"], "(BCC) Radial Wipe [BCC Radial WipePrTr]")
        self.assertEqual(by_match["Zoom"]["name"], "Zoom")
        self.assertTrue(all(e["type"] == "transition_video" for e in entries))
        self.assertEqual(len({e["name"] for e in entries}), len(entries), "labels must stay unique")

    def test_timeouts_come_from_one_table(self):
        self.assertEqual(ux.timeout_seconds_for_effect({"type": "preset"}), ux.EFFECT_TIMEOUT_SECONDS["preset"])
        self.assertEqual(ux.timeout_seconds_for_effect({"type": "generic_item"}), ux.EFFECT_TIMEOUT_SECONDS["generic_item"])
        self.assertEqual(ux.timeout_seconds_for_effect({"type": "video"}), ux.REQUEST_TIMEOUT_SECONDS)
        self.assertEqual(ux.timeout_seconds_for_effect(None), ux.REQUEST_TIMEOUT_SECONDS)

    def test_actions_that_import_or_restructure_get_longer_deadlines(self):
        # A flat 5 s made the palette report "no response" for work the plugin was still
        # doing (media import, sequence import, an API Nest), and a retry then applied twice.
        for effect_type in ("favorite_item", "timeline_action", "project_item"):
            with self.subTest(effect_type=effect_type):
                self.assertIn(effect_type, ux.EFFECT_TIMEOUT_SECONDS)
                self.assertGreater(ux.timeout_seconds_for_effect({"type": effect_type}), ux.REQUEST_TIMEOUT_SECONDS)
        # Importing is the slowest of the three; a sequence or large media file can take seconds.
        self.assertGreaterEqual(ux.timeout_seconds_for_effect({"type": "favorite_item"}), 30.0)

    def test_quick_actions_keep_the_default_deadline(self):
        for effect_type in ("video", "audio", "transition_video"):
            with self.subTest(effect_type=effect_type):
                self.assertEqual(ux.timeout_seconds_for_effect({"type": effect_type}), ux.REQUEST_TIMEOUT_SECONDS)

    def test_error_code_to_status(self):
        self.assertEqual(ux._error_code_to_status("NO_SELECTION"), "error_no_selection")
        self.assertEqual(ux._error_code_to_status(None), "error")

    def test_find_prfpset_prefers_newest_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Documents" / "Adobe" / "Premiere Pro"
            old = root / "25.0" / "Profile-Paulo" / "Effect Presets and Custom Items.prfpset"
            new = root / "26.0" / "Profile-Paulo" / "Effect Presets and Custom Items.prfpset"
            for path in (old, new):
                path.parent.mkdir(parents=True)
                path.write_text("x")
            os.utime(old, (1, 1))
            previous = os.environ.get("USERPROFILE")
            os.environ["USERPROFILE"] = tmp
            try:
                self.assertEqual(ux.find_prfpset_file(), new)
            finally:
                if previous is None:
                    del os.environ["USERPROFILE"]
                else:
                    os.environ["USERPROFILE"] = previous

    def test_find_prfpset_prefers_connected_premiere_major_version_and_lists_all_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Documents" / "Adobe" / "Premiere Pro"
            v26 = root / "26.0" / "Profile-Paulo" / "Effect Presets and Custom Items.prfpset"
            v27 = root / "27.0" / "Profile-Paulo" / "Effect Presets and Custom Items.prfpset"
            for path in (v27, v26):
                path.parent.mkdir(parents=True)
                path.write_text("x")
            os.utime(v27, (100, 100))
            os.utime(v26, (200, 200))
            previous = os.environ.get("USERPROFILE")
            os.environ["USERPROFILE"] = tmp
            try:
                self.assertEqual(ux.find_prfpset_file(preferred_version="27.0.0"), v27)
                self.assertEqual(ux.find_all_prfpset_dirs(), [v27.parent, v26.parent])
            finally:
                if previous is None:
                    del os.environ["USERPROFILE"]
                else:
                    os.environ["USERPROFILE"] = previous

    def test_data_dir_honors_env_override_and_frozen_mode(self):
        from unittest import mock
        custom = r"C:\Temp\fx-custom-data"
        with mock.patch.dict(os.environ, {"FX_PALETTE_DATA_DIR": custom}):
            self.assertEqual(ux._data_dir(), Path(custom))
        with mock.patch.dict(os.environ, {"FX_PALETTE_DATA_DIR": ""}, clear=False), \
             mock.patch.object(sys, "frozen", True, create=True), \
             mock.patch.object(sys, "executable", r"C:\Apps\FX.palette\FX.palette.exe"):
            self.assertEqual(ux._data_dir(), Path(r"C:\Apps\FX.palette\data"))


class AdapterServerTests(unittest.TestCase):
    app = None

    @classmethod
    def setUpClass(cls):
        cls.app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        data = Path(self.tmp.name)
        self._saved = {}
        for name in ("UXP_TRANSITIONS_FILE", "UXP_FAVORITES_FILE", "UXP_EFFECTS_FILE", "UXP_PROJECT_ITEMS_FILE", "UXP_PRESETS_FILE"):
            self._saved[name] = getattr(ux, name)
            setattr(ux, name, data / self._saved[name].name)
        self.adapter = ux.PremiereUxpExecutionAdapter(port=0)  # port 0: let the OS pick a free one
        self.port = self.adapter._server.serverPort()
        self.plugins: list[FakePlugin] = []
        self._silent: list[QWebSocket] = []

    def tearDown(self):
        for plugin in self.plugins:
            plugin.close()
        for socket in self._silent:
            socket.close()
        pump(50)
        self.adapter._server.close()
        self.adapter.deleteLater()
        pump(50)
        for name, value in self._saved.items():
            setattr(ux, name, value)
        self.tmp.cleanup()

    def connect_plugin(self, **kwargs) -> FakePlugin:
        plugin = FakePlugin(self.port, **kwargs)
        self.plugins.append(plugin)
        self.assertTrue(wait_until(lambda: plugin.acknowledged or plugin.disconnected), "plugin never got an answer")
        return plugin

    def test_handshake_then_catalog_pulls(self):
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)
        self.assertTrue(wait_until(lambda: len(plugin.received) >= 5))
        types = {m["type"] for m in plugin.received}
        self.assertEqual(types, {
            "catalog.videoEffects.read", "catalog.videoTransitions.read", "catalog.favorites.read",
            "catalog.projectItems.read", "catalog.effectPresets.read", "catalog.effectPresets.readFromPath",
        } & types)
        self.assertIn("catalog.videoEffects.read", types)
        self.assertIn("catalog.videoTransitions.read", types)
        self.assertTrue(self.adapter.diagnostics()["authenticated"])

    def test_wrong_token_is_rejected(self):
        plugin = self.connect_plugin(token="not-the-token")
        self.assertFalse(plugin.acknowledged)
        self.assertTrue(wait_until(lambda: plugin.disconnected))
        self.assertFalse(self.adapter.diagnostics()["authenticated"])

    def test_catalog_files_written_once_per_change(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: plugin.requests_of("catalog.projectItems.read")))
        request = plugin.requests_of("catalog.projectItems.read")[0]
        items = [{"name": "Clip A", "treePath": "/Clip A"}]
        plugin.reply(request, data={"items": items})
        self.assertTrue(wait_until(lambda: ux.UXP_PROJECT_ITEMS_FILE.exists()))
        first_mtime = ux.UXP_PROJECT_ITEMS_FILE.stat().st_mtime_ns
        written = json.loads(ux.UXP_PROJECT_ITEMS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(written["items"], items)

        # The same catalog again (what the 5-second timer produces) must not rewrite the file.
        plugin.reply(request, data={"items": items})
        pump(150)
        self.assertEqual(ux.UXP_PROJECT_ITEMS_FILE.stat().st_mtime_ns, first_mtime)

        # A real change does.
        plugin.reply(request, data={"items": items + [{"name": "Clip B", "treePath": "/Clip B"}]})
        self.assertTrue(wait_until(lambda: ux.UXP_PROJECT_ITEMS_FILE.stat().st_mtime_ns != first_mtime))

    def test_execute_routes_result_by_request_id_and_maps_errors(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: plugin.requests_of("catalog.videoEffects.read")))
        plugin.reply(plugin.requests_of("catalog.videoEffects.read")[0], data={
            "displayNames": ["Gaussian Blur"], "matchNames": ["ADBE Gaussian Blur 2"], "audioDisplayNames": ["Reverb"],
        })
        self.assertTrue(wait_until(lambda: self.adapter._video_match_names_by_display))

        timestamp = self.adapter.execute({"type": "video", "name": "Gaussian Blur"})
        self.assertIsNone(self.adapter.poll_status(timestamp))
        self.assertTrue(wait_until(lambda: plugin.requests_of("timeline.applyVideoEffect")))
        request = plugin.requests_of("timeline.applyVideoEffect")[0]
        self.assertEqual(request["payload"], {"matchName": "ADBE Gaussian Blur 2"})

        # A plugin-side failure must surface with its own code, not as a timeout.
        plugin.reply(request, ok=False, error={"code": "NO_SELECTION", "message": "Select a clip first."})
        self.assertTrue(wait_until(lambda: self.adapter.poll_status(timestamp) == "error_no_selection"))
        self.assertTrue(self.adapter.is_terminal("error_no_selection"))
        self.assertFalse(self.adapter.is_success("error_no_selection"))
        # ... and with its message, which is the only human-readable reason the plugin gives.
        self.assertEqual(self.adapter.last_error_message(timestamp), "Select a clip first.")
        self.assertIsNone(self.adapter.last_error_message(None))

        # Identity check: the applied display name must match what was asked for.
        second = self.adapter.execute({"type": "video", "name": "Gaussian Blur"})
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("timeline.applyVideoEffect")) == 2))
        plugin.reply(plugin.requests_of("timeline.applyVideoEffect")[1], data={"verification": [{"displayName": "Something Else"}]})
        self.assertTrue(wait_until(lambda: self.adapter.poll_status(second) == "error_identity_mismatch"))

        third = self.adapter.execute({"type": "video", "name": "Gaussian Blur"})
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("timeline.applyVideoEffect")) == 3))
        plugin.reply(plugin.requests_of("timeline.applyVideoEffect")[2], data={"verification": [{"displayName": "Gaussian Blur"}]})
        self.assertTrue(wait_until(lambda: self.adapter.poll_status(third) == "done"))
        self.assertEqual(self.adapter.last_response_data(third), {"verification": [{"displayName": "Gaussian Blur"}]})

    def test_fail_closed_statuses_without_a_round_trip(self):
        self.assertEqual(self.adapter.poll_status(self.adapter.execute({"type": "video", "name": "x"})), "error_not_connected")
        self.assertEqual(self.adapter.poll_status(self.adapter.execute({"type": "transition_audio", "name": "x"})), "error_not_supported")
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)
        self.assertEqual(self.adapter.poll_status(self.adapter.execute({"type": "video", "name": "Unknown"})), "error_catalog_not_ready")
        self.assertEqual(self.adapter.poll_status(self.adapter.execute({"type": "generic_item", "genericKey": "color_matte"})), "error_not_supported")
        self.assertEqual(self.adapter.poll_status(self.adapter.execute({"type": "project_item", "name": "x"})), "error_tree_path_required")

    def test_insertions_use_overwrite_mode_to_avoid_rippling_timeline(self):
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)
        self.adapter.execute({"type": "project_item", "name": "Clip", "treePath": "\\Proj\\Clip"})
        self.adapter.execute({"type": "generic_item", "genericKey": "adjustment_layer"})
        self.adapter.execute({
            "type": "generic_item",
            "genericKey": "adjustment_layer",
            "baselineItemIds": ["1"],
            "expectedName": "Adjustment Layer_1920x1080",
        })
        self.adapter.execute({"type": "favorite_item", "name": "Fav.mov", "favoriteType": "media", "mediaPath": "D:/Fav.mov"})
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("timeline.insertProjectItem")) == 4))
        for req in plugin.requests_of("timeline.insertProjectItem"):
            self.assertEqual(req["payload"].get("editMode"), "OVERWRITE")

    def test_a_slow_import_is_not_reported_as_no_response_after_five_seconds(self):
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)
        favorite = {"type": "favorite_item", "name": "Big.mov", "favoriteType": "media", "mediaPath": "D:/Big.mov"}
        timestamp = self.adapter.execute(favorite)
        entry = self.adapter._pending[f"{timestamp:.6f}"]
        entry["sent_at"] = time.time() - (ux.REQUEST_TIMEOUT_SECONDS + 1)  # the old flat deadline
        self.assertIsNone(self.adapter.poll_status(timestamp))
        entry["sent_at"] = time.time() - (ux.EFFECT_TIMEOUT_SECONDS["favorite_item"] + 1)
        self.assertEqual(self.adapter.poll_status(timestamp), "error_timeout")

    def test_per_effect_deadline_and_pruning(self):
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)
        timestamp = self.adapter.execute({"type": "preset", "name": "Zoom In", "category": "Presets"})
        entry = self.adapter._pending[f"{timestamp:.6f}"]
        self.assertEqual(entry["timeout_seconds"], ux.EFFECT_TIMEOUT_SECONDS["preset"])
        # Not timed out at the flat 5s...
        entry["sent_at"] = time.time() - (ux.REQUEST_TIMEOUT_SECONDS + 1)
        self.assertIsNone(self.adapter.poll_status(timestamp))
        # ...but timed out past its own deadline.
        entry["sent_at"] = time.time() - (ux.EFFECT_TIMEOUT_SECONDS["preset"] + 1)
        self.assertEqual(self.adapter.poll_status(timestamp), "error_timeout")

        # A request nobody polled (still "pending") is dropped once deadline + retention has passed.
        stale = self.adapter.execute({"type": "preset", "name": "Zoom Out", "category": "Presets"})
        self.adapter._pending[f"{stale:.6f}"]["sent_at"] = time.time() - 1000
        self.adapter._prune_pending()
        self.assertNotIn(f"{stale:.6f}", self.adapter._pending)
        self.assertIn(f"{timestamp:.6f}", self.adapter._pending, "recent entries survive pruning")

    def test_reconnect_supersedes_without_wiping_the_live_client(self):
        first = self.connect_plugin()
        self.assertTrue(first.acknowledged)
        second = self.connect_plugin()
        self.assertTrue(second.acknowledged)
        # The first socket is closed by the server; its disconnect must not reset the second.
        self.assertTrue(wait_until(lambda: first.disconnected))
        pump(100)
        self.assertTrue(self.adapter.diagnostics()["authenticated"])
        self.assertTrue(self.adapter.diagnostics()["client_connected"])
        self.assertTrue(wait_until(lambda: second.requests_of("catalog.videoEffects.read")), "new client gets its own catalog pull")

        # Dropping the live client really disconnects.
        second.close()
        self.assertTrue(wait_until(lambda: not self.adapter.diagnostics()["client_connected"]))
        self.assertFalse(self.adapter.refresh_catalogs())

    # --- a connection that has not proved itself must not disturb the live plugin -----------

    def silent_connection(self) -> QWebSocket:
        """A local connection that never sends the hello: a port scanner, a web page."""
        socket = QWebSocket()
        self._silent.append(socket)
        # 127.0.0.1, not "localhost": name resolution on Windows can add seconds here.
        socket.open(QtCore.QUrl(f"ws://127.0.0.1:{self.port}"))
        return socket

    def test_a_connection_that_never_says_hello_does_not_drop_the_live_plugin(self):
        live = self.connect_plugin()
        self.assertTrue(live.acknowledged)
        intruder = self.silent_connection()
        self.assertTrue(wait_until(lambda: intruder.state() == QAbstractSocketConnected))
        pump(200)
        self.assertFalse(live.disconnected)
        self.assertTrue(self.adapter.diagnostics()["authenticated"])
        self.assertTrue(self.adapter.refresh_catalogs(), "requests still go to the live plugin")
        self.assertTrue(wait_until(lambda: len(live.requests_of("catalog.videoEffects.read")) == 2))

    def test_a_wrong_token_does_not_drop_the_live_plugin(self):
        live = self.connect_plugin()
        intruder = self.connect_plugin(token="not-the-token")
        self.assertFalse(intruder.acknowledged)
        self.assertTrue(wait_until(lambda: intruder.disconnected))
        pump(100)
        self.assertFalse(live.disconnected)
        self.assertTrue(self.adapter.diagnostics()["authenticated"])
        self.assertTrue(self.adapter.refresh_catalogs())
        self.assertTrue(wait_until(lambda: len(live.requests_of("catalog.videoEffects.read")) == 2))

    def test_a_connection_that_stays_silent_is_closed_after_the_auth_timeout(self):
        original = ux.AUTH_TIMEOUT_MS
        ux.AUTH_TIMEOUT_MS = 150
        try:
            intruder = self.silent_connection()
            self.assertTrue(wait_until(lambda: intruder.state() == QAbstractSocketConnected))
            self.assertTrue(wait_until(lambda: intruder.state() == QAbstractSocketUnconnected, 2000))
        finally:
            ux.AUTH_TIMEOUT_MS = original

    def test_unauthenticated_connections_are_capped(self):
        original = (ux.MAX_UNAUTHENTICATED, ux.AUTH_TIMEOUT_MS)
        ux.MAX_UNAUTHENTICATED, ux.AUTH_TIMEOUT_MS = 2, 60000
        try:
            sockets = [self.silent_connection() for _ in range(3)]
            # Which one the OS accepts last is not ours to say; exactly one is turned away.
            refused = lambda: [s for s in sockets if s.state() == QAbstractSocketUnconnected]
            self.assertTrue(wait_until(lambda: len(refused()) == 1, 6000))
            pump(200)
            self.assertEqual(len(refused()), 1)
            self.assertEqual(len([s for s in sockets if s.state() == QAbstractSocketConnected]), 2)
        finally:
            ux.MAX_UNAUTHENTICATED, ux.AUTH_TIMEOUT_MS = original

    def test_the_plugin_that_is_replaced_is_told_so(self):
        # So it can wait before reconnecting instead of knocking the new one off straight away.
        first = self.connect_plugin()
        second = self.connect_plugin()
        self.assertTrue(second.acknowledged)
        self.assertTrue(wait_until(lambda: first.disconnected))
        self.assertIn({"type": "superseded"}, first.received)
        self.assertNotIn({"type": "superseded"}, second.received)

    def test_a_reloaded_plugin_still_takes_over_once_it_authenticates(self):
        first = self.connect_plugin()
        second = self.connect_plugin()
        self.assertTrue(second.acknowledged)
        self.assertTrue(wait_until(lambda: first.disconnected))
        self.assertTrue(self.adapter.refresh_catalogs())
        self.assertTrue(wait_until(lambda: len(second.requests_of("catalog.videoEffects.read")) == 2))
        self.assertEqual(len(first.requests_of("catalog.videoEffects.read")), 1, "the old plugin gets nothing more")

    # --- the live catalogs (project items, favorites) are scanned inside Premiere ------------

    def test_a_project_scan_is_not_sent_while_one_is_still_running(self):
        # Each scan walks the whole project through the host; on a big project one can outlast
        # the poll interval, and overlapping scans pile up inside Premiere while the user edits.
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.projectItems.read")) == 1))
        self.adapter._request_project_item_catalog()   # a timer tick
        self.adapter.refresh_live_catalogs()           # the palette opening
        pump(150)
        self.assertEqual(len(plugin.requests_of("catalog.projectItems.read")), 1)

        original = ux.LIVE_REFRESH_MIN_GAP_MS
        ux.LIVE_REFRESH_MIN_GAP_MS = 0
        try:
            plugin.reply(plugin.requests_of("catalog.projectItems.read")[0], data={"items": []})
            pump(100)
            self.assertTrue(self.adapter.refresh_live_catalogs())
            self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.projectItems.read")) == 2))
        finally:
            ux.LIVE_REFRESH_MIN_GAP_MS = original

    def test_a_failed_scan_also_frees_the_next_one(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.projectItems.read")) == 1))
        plugin.reply(plugin.requests_of("catalog.projectItems.read")[0], ok=False)
        pump(100)
        self.adapter._request_project_item_catalog()
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.projectItems.read")) == 2))

    def test_a_scan_that_never_answers_does_not_block_scanning_forever(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.projectItems.read")) == 1))
        self.adapter._project_items_sent_at -= ux.INFLIGHT_STUCK_SECONDS + 1   # it was lost
        self.adapter._request_project_item_catalog()
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.projectItems.read")) == 2))

    def test_opening_the_palette_refreshes_but_not_more_than_once_in_a_moment(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.projectItems.read")) == 1))
        plugin.reply(plugin.requests_of("catalog.projectItems.read")[0], data={"items": []})
        pump(100)
        # Opened again right after the connection's own scan: inside the minimum gap, so no resend.
        self.adapter.refresh_live_catalogs()
        pump(150)
        self.assertEqual(len(plugin.requests_of("catalog.projectItems.read")), 1)

    def test_refresh_live_catalogs_without_a_plugin_does_nothing(self):
        self.assertFalse(self.adapter.refresh_live_catalogs())

    def test_the_background_poll_is_slow(self):
        # Opening the palette refreshes; the timer is only the safety net.
        self.assertGreaterEqual(ux.PROJECT_ITEMS_REFRESH_INTERVAL_MS, 30000)
        self.assertGreaterEqual(ux.FAVORITES_REFRESH_INTERVAL_MS, 30000)

    def test_refresh_catalogs_re_requests_everything(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: plugin.requests_of("catalog.videoEffects.read")))
        self.assertTrue(self.adapter.refresh_catalogs())
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.videoEffects.read")) == 2))
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.videoTransitions.read")) == 2))

    def test_blocking_request_returns_immediately_when_client_drops(self):
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)
        QtCore.QTimer.singleShot(50, plugin.close)
        started = time.monotonic()
        self.assertIsNone(self.adapter.next_nest_codename(timeout_ms=5000))
        self.assertLess(time.monotonic() - started, 3.0, "must not wait out the whole timeout")

    def test_native_nest_snapshot_and_organize_round_trip(self):
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)

        def answer():
            for request in plugin.received:
                if request["requestId"].startswith("adapter-sequence-snapshot"):
                    self.assertEqual(request["payload"], {"include": ["project"]})
                    plugin.reply(request, data={"project": {"sequences": [{"name": "Test", "guid": "g-1"}, {"name": "x", "guid": None}]}})
                    return True
                if request["requestId"].startswith("adapter-organize-native-nest"):
                    self.assertEqual(request["payload"], {"baselineSequenceGuids": ["g-1"], "name": "FXN-002", "binName": "Nested Clips"})
                    plugin.reply(request, data={"found": True, "sequence": {"guid": "g-2"}})
                    return True
            return False

        timer = QtCore.QTimer()
        timer.timeout.connect(answer)
        timer.start(20)
        self.assertEqual(self.adapter.snapshot_sequence_guids(timeout_ms=3000), ["g-1"])
        plugin.received.clear()
        result = self.adapter.organize_native_nest(["g-1"], "FXN-002", "Nested Clips", timeout_ms=3000)
        timer.stop()
        self.assertEqual(result, {"found": True, "sequence": {"guid": "g-2"}})

    def test_the_audio_track_check_asks_only_for_the_selection(self):
        # It used to receive the effect/transition catalogs and the whole project too, on every Nest.
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)
        seen = []

        def answer():
            for request in plugin.requests_of("diagnostics.read"):
                if request["requestId"].startswith("adapter-selection-audio-check") and request not in seen:
                    seen.append(request)
                    plugin.reply(request, data={"timelineSelection": {"items": [
                        {"isAudio": True, "trackIndex": 0}, {"isAudio": True, "trackIndex": 2}, {"isAudio": False, "trackIndex": 0}]}})
            return bool(seen)

        timer = QtCore.QTimer()
        timer.timeout.connect(lambda: answer() and timer.stop())
        timer.start(20)
        self.assertTrue(self.adapter.has_multi_track_audio_selection(timeout_ms=3000))
        self.assertEqual(seen[0]["payload"], {"include": ["selection"]})

    def test_next_nest_codename_counts_existing_sequences(self):
        plugin = self.connect_plugin()
        self.assertTrue(plugin.acknowledged)

        def answer():
            for request in plugin.requests_of("diagnostics.read"):
                if request["requestId"].startswith("adapter-nest-codename"):
                    self.assertEqual(request["payload"], {"include": ["project"]})
                    plugin.reply(request, data={"project": {"sequenceNames": ["FXN-002", "Other", "fxn-007"]}})
                    return True
            return False

        timer = QtCore.QTimer()
        timer.timeout.connect(lambda: answer() and timer.stop())
        timer.start(20)
        self.assertEqual(self.adapter.next_nest_codename(timeout_ms=3000), "FXN-008")

    def test_blocking_requests_use_unique_sequential_ids_and_track_host_version(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: plugin.requests_of("catalog.videoEffects.read")))
        plugin.reply(plugin.requests_of("catalog.videoEffects.read")[0], data={
            "hostVersion": "27.0.0", "displayNames": ["Blur"], "matchNames": ["ADBE Blur"], "audioDisplayNames": [],
        })
        self.assertTrue(wait_until(lambda: self.adapter.diagnostics().get("premiere_version") == "27.0.0"))

        seen_ids = []

        def answer():
            for request in plugin.requests_of("diagnostics.read"):
                if request["requestId"] not in seen_ids:
                    seen_ids.append(request["requestId"])
                    plugin.reply(request, data={"project": {"sequenceNames": ["FXN-001"]}})

        timer = QtCore.QTimer()
        timer.timeout.connect(answer)
        timer.start(20)
        self.assertEqual(self.adapter.next_nest_codename(timeout_ms=3000), "FXN-002")
        self.assertEqual(self.adapter.next_nest_codename(timeout_ms=3000), "FXN-002")
        timer.stop()
        self.assertEqual(len(seen_ids), 2)
        self.assertNotEqual(seen_ids[0], seen_ids[1])

    def test_transition_placement_template_path_and_prfpset_refresh(self):
        plugin = self.connect_plugin()
        self.assertTrue(wait_until(lambda: plugin.requests_of("catalog.videoTransitions.read")))
        plugin.reply(plugin.requests_of("catalog.videoTransitions.read")[0], data={
            "matchNames": ["ADBE Cross Dissolve"],
        })
        self.assertTrue(wait_until(lambda: self.adapter._transition_match_names_by_label))

        plugin.reply(plugin.requests_of("catalog.favorites.read")[0], data={
            "applicable": False,
            "items": [],
            "templatePath": r"C:\Plugin\assets\template_project\template_project.prproj",
        })
        self.assertTrue(wait_until(lambda: bool(self.adapter.diagnostics().get("template_project_path"))))

        ts_end = self.adapter.execute({"name": "(Adobe) Cross Dissolve", "type": "transition_video", "transitionPlacement": "END"})
        ts_both = self.adapter.execute({"name": "(Adobe) Cross Dissolve", "type": "transition_video", "transitionPlacement": "BOTH"})
        self.assertTrue(wait_until(lambda: len(plugin.requests_of("timeline.applyVideoTransition")) >= 2))
        reqs = plugin.requests_of("timeline.applyVideoTransition")
        self.assertEqual([r["payload"]["position"] for r in reqs[-2:]], ["END", "BOTH"])
        plugin.reply(reqs[-2], data={"verificationSucceeded": True})
        plugin.reply(reqs[-1], data={"verificationSucceeded": True})
        self.assertTrue(wait_until(lambda: self.adapter.is_success(self.adapter.poll_status(ts_end))))
        self.assertTrue(wait_until(lambda: self.adapter.is_success(self.adapter.poll_status(ts_both))))

        before_presets = len(plugin.requests_of("catalog.effectPresets.readFromPath")) + len(plugin.requests_of("catalog.effectPresets.read"))
        self.assertTrue(self.adapter.refresh_effect_presets())
        self.assertTrue(wait_until(
            lambda: (len(plugin.requests_of("catalog.effectPresets.readFromPath"))
                     + len(plugin.requests_of("catalog.effectPresets.read"))) > before_presets
        ))

    def test_refresh_live_catalogs_reloads_presets_when_prfpset_changes_on_disk(self):
        with tempfile.TemporaryDirectory() as user_tmp:
            prfpset = Path(user_tmp) / "Documents" / "Adobe" / "Premiere Pro" / "27.0" / "Profile-Paulo" / "Effect Presets and Custom Items.prfpset"
            prfpset.parent.mkdir(parents=True)
            prfpset.write_text("v1")
            previous = os.environ.get("USERPROFILE")
            os.environ["USERPROFILE"] = user_tmp
            try:
                plugin = self.connect_plugin()
                self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.effectPresets.readFromPath")) == 1))
                prfpset.write_text("v2-updated-preset-data")
                os.utime(prfpset, (time.time() + 10, time.time() + 10))
                self.adapter._last_live_refresh = 0.0
                self.assertTrue(self.adapter.refresh_live_catalogs())
                self.assertTrue(wait_until(lambda: len(plugin.requests_of("catalog.effectPresets.readFromPath")) == 2))
            finally:
                if previous is None:
                    del os.environ["USERPROFILE"]
                else:
                    os.environ["USERPROFILE"] = previous


if __name__ == "__main__":
    unittest.main()
