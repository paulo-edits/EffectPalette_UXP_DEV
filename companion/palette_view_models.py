"""Headless view-models for the palette.

These hold every piece of UI state and every decision the palette makes. The Qt widgets
(and later the QML views) are a projection of these objects and own nothing themselves.
Nothing here imports QtWidgets, so all of it is unit-testable without a display.
"""

from __future__ import annotations

import dataclasses
import unicodedata
from typing import Protocol

from PySide6 import QtCore

from models import MatchInfo, ResultRowModel, SearchResultSet


def _normalize_with_index_map(text: str) -> tuple[str, list[int]]:
    """Lowercase, accent-strip and collapse whitespace, mapping each kept char to its original index."""
    chars: list[str] = []
    index_map: list[int] = []
    prev_space = True
    for idx, ch in enumerate(str(text or "")):
        decomposed = unicodedata.normalize("NFKD", ch)
        base = "".join(c for c in decomposed if unicodedata.category(c) != "Mn").lower()
        for bch in base:
            if bch.isspace():
                if not prev_space and chars:
                    chars.append(" ")
                    index_map.append(idx)
                    prev_space = True
            else:
                chars.append(bch)
                index_map.append(idx)
                prev_space = False
    if chars and chars[-1] == " ":
        chars.pop()
        index_map.pop()
    return "".join(chars), index_map


def _merge_ranges(ranges: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    if not ranges:
        return ()
    ordered = sorted((s, e) for s, e in ranges if 0 <= s < e)
    if not ordered:
        return ()
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return tuple(merged)


def map_match_ranges_to_title(
    title: str,
    query: str,
    raw_ranges: tuple[tuple[int, int], ...] = (),
) -> tuple[tuple[int, int], ...]:
    """Map search match ranges onto exact slice indices of `title`."""
    if not title or not str(query or "").strip():
        return ()
    norm_title, index_map = _normalize_with_index_map(title)
    norm_query, _ = _normalize_with_index_map(query)
    if not norm_title or not norm_query:
        return ()

    tokens = [tok for tok in norm_query.split(" ") if tok]

    def _to_title_ranges(norm_spans: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
        out: list[tuple[int, int]] = []
        for s, e in norm_spans:
            if 0 <= s < e <= len(index_map):
                orig_start = index_map[s]
                orig_end = (index_map[e - 1] + 1)
                # Expand end past any trailing combining mark on the last matched character.
                while orig_end < len(title) and unicodedata.category(title[orig_end]) == "Mn":
                    orig_end += 1
                out.append((orig_start, min(len(title), orig_end)))
        return _merge_ranges(out)

    if raw_ranges and all(0 <= s < e <= len(norm_title) for s, e in raw_ranges):
        if any(norm_title[s:e] in norm_query or any(tok in norm_title[s:e] or norm_title[s:e] in tok for tok in tokens)
               for s, e in raw_ranges):
            mapped = _to_title_ranges(list(raw_ranges))
            if mapped:
                return mapped

    spans: list[tuple[int, int]] = []
    pos = norm_title.find(norm_query)
    if pos >= 0:
        spans.append((pos, pos + len(norm_query)))
    else:
        for token in tokens:
            hit = norm_title.find(token)
            if hit >= 0:
                spans.append((hit, hit + len(token)))
    return _to_title_ranges(spans)


class ResultsModel(QtCore.QAbstractListModel):
    """Exposes the current result rows to a QListWidget today and a QML ListView later."""

    TitleRole = QtCore.Qt.ItemDataRole.UserRole + 1
    SubtitleRole = QtCore.Qt.ItemDataRole.UserRole + 2
    TypeLabelRole = QtCore.Qt.ItemDataRole.UserRole + 3
    IconKindRole = QtCore.Qt.ItemDataRole.UserRole + 4
    IsFavoriteRole = QtCore.Qt.ItemDataRole.UserRole + 5
    AccentKindRole = QtCore.Qt.ItemDataRole.UserRole + 6
    AccentColorRole = QtCore.Qt.ItemDataRole.UserRole + 7
    PayloadRole = QtCore.Qt.ItemDataRole.UserRole + 8
    MatchRangesRole = QtCore.Qt.ItemDataRole.UserRole + 9
    IsPinnedRole = QtCore.Qt.ItemDataRole.UserRole + 10
    ShortcutHintRole = QtCore.Qt.ItemDataRole.UserRole + 11

    _ROLE_ATTRIBUTES = {
        TitleRole: "title",
        SubtitleRole: "subtitle",
        TypeLabelRole: "type_label",
        IconKindRole: "icon_kind",
        IsFavoriteRole: "is_favorite",
        AccentKindRole: "accent_kind",
        AccentColorRole: "accent_color",
        PayloadRole: "payload",
        MatchRangesRole: "match_ranges",
        IsPinnedRole: "is_pinned",
        ShortcutHintRole: "shortcut_hint",
    }

    _ROLE_QML_NAMES = {
        TitleRole: b"title",
        SubtitleRole: b"subtitle",
        TypeLabelRole: b"typeLabel",
        IconKindRole: b"iconKind",
        IsFavoriteRole: b"isFavorite",
        AccentKindRole: b"accentKind",
        AccentColorRole: b"accentColor",
        PayloadRole: b"payload",
        MatchRangesRole: b"matchRanges",
        IsPinnedRole: b"isPinned",
        ShortcutHintRole: b"shortcutHint",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[ResultRowModel] = []

    def rowCount(self, parent=QtCore.QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        row = self.row_at(index.row()) if index.isValid() else None
        if row is None:
            return None
        if role == self.MatchRangesRole:
            return [[start, end] for start, end in row.match_ranges]
        attribute = self._ROLE_ATTRIBUTES.get(role)
        if attribute is None:
            return None
        return getattr(row, attribute)

    def roleNames(self) -> dict:
        return dict(self._ROLE_QML_NAMES)

    def set_rows(self, rows: list[ResultRowModel]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def row_at(self, index: int) -> ResultRowModel | None:
        if 0 <= index < len(self._rows):
            return self._rows[index]
        return None

    def payload_at(self, index: int) -> dict | None:
        row = self.row_at(index)
        return row.payload if row is not None else None


class QueryServices(Protocol):
    """The pure query-interpretation helpers, injected so the view-model stays testable.

    app.py supplies the real implementation; the tests supply a fake.
    """

    def resolve_alias(self, raw_query: str) -> str: ...
    def parse_label_command(self, query: str) -> str | None: ...
    def build_label_color_items(self, label_filter: str) -> list[dict]: ...
    def parse_slash_command(self, query: str) -> tuple[str, str | None, bool]: ...
    def search(self, query: str, type_filters: set[str] | None) -> SearchResultSet: ...
    def build_row_model(self, payload: dict) -> ResultRowModel: ...
    def category_type_filters(self, category: str) -> set[str] | None: ...
    def translate(self, key: str, **kwargs) -> str: ...


def _unscored(items) -> SearchResultSet:
    """A result set for items that bypassed the search index (label colours, empty query)."""
    items = tuple(items)
    return SearchResultSet(
        items=items,
        match_infos=tuple(MatchInfo(score=0.0, ranges=()) for _ in items),
        total_count=len(items),
        visible_count=len(items),
        query="",
    )


class PaletteViewModel(QtCore.QObject):
    queryChanged = QtCore.Signal()
    activeCategoryChanged = QtCore.Signal()
    selectedIndexChanged = QtCore.Signal()
    viewStateChanged = QtCore.Signal()
    statusTextChanged = QtCore.Signal()
    connectionStateChanged = QtCore.Signal()

    def __init__(self, services: QueryServices, parent=None):
        super().__init__(parent)
        self._services = services
        self._results = ResultsModel(self)
        self._result_set = _unscored(())
        self._query = ""
        self._raw_query = ""
        self._active_category: str | None = None
        self._selected_index = -1
        self._view_state = "idle"
        self._status_text = ""
        self._status_override = ""
        self._connection_state = "offline"

    # --- properties -----------------------------------------------------------------

    @QtCore.Property(str, notify=queryChanged)
    def query(self) -> str:
        return self._query

    @QtCore.Property("QVariant", notify=activeCategoryChanged)
    def activeCategory(self):
        return self._active_category

    @QtCore.Property(int, notify=selectedIndexChanged)
    def selectedIndex(self) -> int:
        return self._selected_index

    @QtCore.Property(str, notify=viewStateChanged)
    def viewState(self) -> str:
        return self._view_state

    @QtCore.Property(QtCore.QObject, constant=True)
    def results(self) -> ResultsModel:
        return self._results

    @QtCore.Property(str, notify=statusTextChanged)
    def statusText(self) -> str:
        """The search status, unless an apply is talking over it."""
        return self._status_override or self._status_text

    @QtCore.Property(str, notify=statusTextChanged)
    def statusOverride(self) -> str:
        """Only the apply message, never the result count: what the status strip shows."""
        return self._status_override

    @QtCore.Property(str, notify=connectionStateChanged)
    def connectionState(self) -> str:
        return self._connection_state

    # --- commands -------------------------------------------------------------------

    @QtCore.Slot(str)
    def set_query(self, raw_query: str) -> None:
        self._raw_query = raw_query
        self._recompute()

    @QtCore.Slot(str)
    def select_category(self, category: str) -> None:
        self._set_active_category(None if category == "Todos" else category)
        self._recompute()

    @QtCore.Slot(int)
    def move_selection(self, direction: int) -> None:
        count = self._results.rowCount()
        if count == 0:
            self._set_selected_index(-1)
            return
        current = self._selected_index if self._selected_index >= 0 else 0
        self._set_selected_index(max(0, min(current + direction, count - 1)))

    @QtCore.Slot(int)
    def set_selected_index(self, index: int) -> None:
        self._set_selected_index(index)

    @QtCore.Slot(str)
    def set_status_override(self, text: str) -> None:
        """Apply progress and result messages temporarily replace the search status.

        Cleared by the next recompute, which is what the widget palette did implicitly
        by overwriting the label on every refresh.
        """
        if text != self._status_override:
            self._status_override = text
            self.statusTextChanged.emit()

    @QtCore.Slot(str)
    def set_connection_state(self, state: str) -> None:
        if state != self._connection_state:
            self._connection_state = state
            self.connectionStateChanged.emit()

    @QtCore.Slot(result="QVariant")
    def selected_payload(self) -> dict | None:
        return self._results.payload_at(self._selected_index)

    @QtCore.Slot()
    def refresh(self) -> None:
        self._recompute()

    @QtCore.Slot(int)
    def toggle_pin_at(self, index: int) -> None:
        payload = self._results.payload_at(index)
        if not payload:
            return
        toggler = getattr(self._services, "toggle_pin", None)
        if not callable(toggler):
            return
        toggler(payload)
        self._recompute()

    @QtCore.Slot()
    def toggle_pin_selected(self) -> None:
        if self._selected_index >= 0:
            self.toggle_pin_at(self._selected_index)

    # --- internals ------------------------------------------------------------------

    def _recompute(self) -> None:
        # Signal the clear itself: when the search status comes back unchanged,
        # _set_status_text stays silent and the strip would keep a stale message.
        if self._status_override:
            self._status_override = ""
            self.statusTextChanged.emit()
        raw = self._services.resolve_alias(self._raw_query.strip())
        label_filter = self._services.parse_label_command(raw)
        showing_idle_items = False

        if label_filter is not None:
            self._result_set = _unscored(self._services.build_label_color_items(label_filter))
            query = label_filter
        else:
            query, slash_category, matched = self._services.parse_slash_command(raw)
            if matched and slash_category != self._active_category:
                self._set_active_category(slash_category)
            slash_hints_fn = getattr(self._services, "build_slash_command_hints", None)
            if not matched and raw.startswith("/") and " " not in raw and callable(slash_hints_fn):
                hints = slash_hints_fn(raw)
                if hints:
                    self._result_set = _unscored(hints)
                    query = raw
                else:
                    self._result_set = self._services.search(
                        query, type_filters=self._resolve_type_filters()
                    )
            elif query:
                self._result_set = self._services.search(
                    query, type_filters=self._resolve_type_filters()
                )
                param_fn = getattr(self._services, "parse_parametric_command", None)
                param_item = param_fn(query) if callable(param_fn) else None
                if param_item is not None:
                    self._result_set = SearchResultSet(
                        items=(param_item,) + self._result_set.items,
                        match_infos=(MatchInfo(score=1100.0, ranges=()),) + self._result_set.match_infos,
                        total_count=self._result_set.total_count + 1,
                        visible_count=self._result_set.visible_count + 1,
                        query=self._result_set.query,
                    )
            else:
                idle_fn = getattr(self._services, "build_idle_items", None)
                idle_items = idle_fn(self._resolve_type_filters()) if callable(idle_fn) else []
                self._result_set = _unscored(idle_items)
                showing_idle_items = bool(idle_items)

        self._set_query(query)
        rows: list[ResultRowModel] = []
        match_infos = self._result_set.match_infos
        for idx, item in enumerate(self._result_set.items):
            row = self._services.build_row_model(item)
            updates: dict = {}
            if query and item.get("type") != "slash_command":
                raw_ranges = match_infos[idx].ranges if idx < len(match_infos) else ()
                mapped = map_match_ranges_to_title(row.title, query, raw_ranges)
                if mapped:
                    updates["match_ranges"] = mapped
            if showing_idle_items and idx < 6:
                updates["shortcut_hint"] = f"Alt+{idx + 1}"
            if updates:
                row = dataclasses.replace(row, **updates)
            rows.append(row)
        self._results.set_rows(rows)

        if rows:
            self._set_selected_index(0)
            self._set_status_text(self._services.translate(
                "status_results_count",
                visible=self._result_set.visible_count,
                total=self._result_set.total_count,
            ))
            self._set_view_state("results")
        else:
            self._set_selected_index(-1)
            # An empty query with nothing to show is the resting state, not a failed search.
            if not query:
                self._set_status_text("")
                self._set_view_state("idle")
            else:
                self._set_status_text(self._services.translate("status_no_results"))
                self._set_view_state("message")

    def _resolve_type_filters(self) -> set[str] | None:
        if self._active_category is None:
            return None
        return self._services.category_type_filters(self._active_category)

    def _set_query(self, value: str) -> None:
        if value != self._query:
            self._query = value
            self.queryChanged.emit()

    def _set_active_category(self, value: str | None) -> None:
        if value != self._active_category:
            self._active_category = value
            self.activeCategoryChanged.emit()

    def _set_selected_index(self, value: int) -> None:
        if value != self._selected_index:
            self._selected_index = value
            self.selectedIndexChanged.emit()

    def _set_status_text(self, value: str) -> None:
        if value != self._status_text:
            self._status_text = value
            self.statusTextChanged.emit()

    def _set_view_state(self, value: str) -> None:
        if value != self._view_state:
            self._view_state = value
            self.viewStateChanged.emit()


class ApplyController(QtCore.QObject):
    """The apply lifecycle: idle -> busy -> success | error -> idle.

    Owns no widgets and does no I/O beyond polling the adapter it is given, so the whole
    state machine is testable with a fake adapter and a fake scheduler.
    """

    stateChanged = QtCore.Signal()
    succeeded = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def __init__(self, adapter, scheduler, parent=None):
        super().__init__(parent)
        self._adapter = adapter
        self._scheduler = scheduler
        self._state = "idle"
        self._last_status = ""
        self._active_effect: dict = {}
        self._command_timestamp: float | None = None

    @QtCore.Property(str, notify=stateChanged)
    def state(self) -> str:
        return self._state

    @QtCore.Property(bool, notify=stateChanged)
    def busy(self) -> bool:
        return self._state == "busy"

    @QtCore.Property(str, notify=stateChanged)
    def lastStatus(self) -> str:
        return self._last_status

    @QtCore.Property("QVariant", notify=stateChanged)
    def activeEffect(self) -> dict:
        return self._active_effect

    def begin(self, effect: dict, command_timestamp: float | None = None) -> None:
        self._active_effect = dict(effect)
        self._command_timestamp = command_timestamp
        self._last_status = ""
        self._set_state("busy")

    def set_last_status(self, status: str) -> None:
        """Records a non-terminal status seen while polling, so the caller can tell a
        genuinely new status from a repeat of the one it already reported."""
        self._last_status = status

    def set_command_timestamp(self, command_timestamp: float | None) -> None:
        """The timestamp only exists once the command is actually sent, which happens
        after the palette has already painted itself busy."""
        self._command_timestamp = command_timestamp

    def complete(self, status: str) -> None:
        # A late status for an apply that already finished must not resurrect the machine.
        if self._state != "busy":
            return
        self._last_status = status
        if self._adapter.is_success(status):
            self._set_state("success")
            self.succeeded.emit(status)
        else:
            self._set_state("error")
            self.failed.emit(status)

    def reset(self) -> None:
        self._active_effect = {}
        self._command_timestamp = None
        self._set_state("idle")

    @property
    def command_timestamp(self) -> float | None:
        return self._command_timestamp

    def _set_state(self, value: str) -> None:
        if value != self._state:
            self._state = value
            self.stateChanged.emit()
