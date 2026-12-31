import json
import os
import shutil
import subprocess

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSlider

try:
    from PySide6.QtDBus import QDBus, QDBusArgument, QDBusConnection, QDBusMessage, QDBusVariant
    _HAS_QTDBUS = True
except Exception:
    _HAS_QTDBUS = False


MPRIS_PATH = "/org/mpris/MediaPlayer2"
MPRIS_PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
DBUS_PROPS_IFACE = "org.freedesktop.DBus.Properties"
SPOTIFY_SERVICES = (
    "org.mpris.MediaPlayer2.spotify",
    "org.mpris.MediaPlayer2.spotifyd",
    "org.mpris.MediaPlayer2.ncspot",
)


def _unwrap_dbus(val):
    """Best-effort conversion of QtDBus values / QDBusArgument into plain Python types."""
    if _HAS_QTDBUS and isinstance(val, QDBusVariant):
        return _unwrap_dbus(val.variant())
    if _HAS_QTDBUS and isinstance(val, QDBusArgument):
        try:
            cur_type = val.currentType()
            if cur_type == QDBusArgument.MapType:
                out = {}
                val.beginMap()
                while not val.atEnd():
                    val.beginMapEntry()
                    k = _unwrap_dbus(val.asVariant())
                    v = _unwrap_dbus(val.asVariant())
                    val.endMapEntry()
                    out[k] = v
                val.endMap()
                return out
            if cur_type == QDBusArgument.ArrayType:
                out = []
                val.beginArray()
                while not val.atEnd():
                    out.append(_unwrap_dbus(val.asVariant()))
                val.endArray()
                return out
            return _unwrap_dbus(val.asVariant())
        except Exception:
            return None
    if isinstance(val, dict):
        return {k: _unwrap_dbus(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_unwrap_dbus(v) for v in val]
    return val


class SpotifyMprisBackend:
    """Lightweight MPRIS2 D-Bus client for Spotify on Linux (zero subprocesses)."""

    def __init__(self, timeout_ms=250):
        self.timeout_ms = timeout_ms
        self._active_service = None

    def _bus(self):
        if not _HAS_QTDBUS:
            return None
        bus = QDBusConnection.sessionBus()
        return bus if bus.isConnected() else None

    def find_service(self):
        bus = self._bus()
        if bus is None:
            self._active_service = None
            return None
        iface = bus.interface()
        if iface is None:
            self._active_service = None
            return None
        if self._active_service:
            rep = iface.isServiceRegistered(self._active_service)
            if rep.isValid() and rep.value():
                return self._active_service
        for svc in SPOTIFY_SERVICES:
            rep = iface.isServiceRegistered(svc)
            if rep.isValid() and rep.value():
                self._active_service = svc
                return svc
        names_rep = iface.registeredServiceNames()
        if names_rep.isValid():
            for name in names_rep.value():
                low = str(name).lower()
                if low.startswith("org.mpris.mediaplayer2.spotify"):
                    self._active_service = str(name)
                    return self._active_service
        self._active_service = None
        return None

    def _get_prop(self, bus, svc, prop_name):
        msg = QDBusMessage.createMethodCall(svc, MPRIS_PATH, DBUS_PROPS_IFACE, "Get")
        msg.setArguments([MPRIS_PLAYER_IFACE, prop_name])
        reply = bus.call(msg, QDBus.CallMode.Block, self.timeout_ms)
        if reply.type() != QDBusMessage.MessageType.ReplyMessage:
            return None
        args = reply.arguments()
        if not args:
            return None
        val = args[0]
        if _HAS_QTDBUS and isinstance(val, QDBusVariant):
            return val.variant()
        return val

    def _get_metadata(self, svc):
        busctl = shutil.which("busctl")
        if not busctl:
            return {}
        try:
            proc = subprocess.run(
                [busctl, "--user", "--json=short", "get-property", svc, MPRIS_PATH, MPRIS_PLAYER_IFACE, "Metadata"],
                capture_output=True, text=True, timeout=0.4, check=False,
            )
            if proc.returncode != 0 or not proc.stdout:
                return {}
            parsed = json.loads(proc.stdout)
            raw_map = parsed.get("data") if isinstance(parsed, dict) else None
            if not isinstance(raw_map, dict):
                return {}
            out = {}
            for k, entry in raw_map.items():
                if isinstance(entry, dict) and "data" in entry:
                    out[k] = entry["data"]
                else:
                    out[k] = entry
            return out
        except Exception:
            return {}

    def get_state(self):
        svc = self.find_service()
        if not svc:
            return None
        bus = self._bus()
        if bus is None:
            return None
        raw_status = self._get_prop(bus, svc, "PlaybackStatus")
        if raw_status is None:
            return None
        status = str(raw_status or "Stopped")
        raw_vol = self._get_prop(bus, svc, "Volume")
        volume = None
        if isinstance(raw_vol, (int, float)):
            volume = max(0.0, min(1.0, float(raw_vol)))
        meta = self._get_metadata(svc)
        title = str(meta.get("xesam:title") or "").strip()
        raw_artist = meta.get("xesam:artist")
        if isinstance(raw_artist, list):
            artist = ", ".join(str(a).strip() for a in raw_artist if str(a).strip())
        elif raw_artist:
            artist = str(raw_artist).strip()
        else:
            artist = ""
        album = str(meta.get("xesam:album") or "").strip()
        return {
            "service": svc,
            "status": status,
            "title": title,
            "artist": artist,
            "album": album,
            "volume": volume,
        }

    def _call_player(self, method):
        svc = self.find_service()
        bus = self._bus()
        if not svc or bus is None:
            return False
        msg = QDBusMessage.createMethodCall(svc, MPRIS_PATH, MPRIS_PLAYER_IFACE, method)
        bus.call(msg, QDBus.CallMode.NoBlock)
        return True

    def play_pause(self):
        return self._call_player("PlayPause")

    def next_track(self):
        return self._call_player("Next")

    def previous_track(self):
        return self._call_player("Previous")

    def set_volume(self, value):
        svc = self.find_service()
        bus = self._bus()
        if not svc or bus is None:
            return False
        clamped = max(0.0, min(1.0, round(float(value), 3)))
        msg = QDBusMessage.createMethodCall(svc, MPRIS_PATH, DBUS_PROPS_IFACE, "Set")
        msg.setArguments([MPRIS_PLAYER_IFACE, "Volume", QDBusVariant(clamped)])
        bus.call(msg, QDBus.CallMode.NoBlock)
        return True


def _make_media_icon(kind, color_hex):
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    col = QColor(color_hex)
    p.setPen(Qt.NoPen)
    p.setBrush(col)

    if kind == "play":
        path = QPainterPath()
        path.moveTo(4.0, 2.5)
        path.lineTo(11.5, 7.0)
        path.lineTo(4.0, 11.5)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "pause":
        p.drawRoundedRect(QRectF(3.2, 2.8, 2.6, 8.4), 0.7, 0.7)
        p.drawRoundedRect(QRectF(8.2, 2.8, 2.6, 8.4), 0.7, 0.7)
    elif kind == "prev":
        p.drawRoundedRect(QRectF(2.5, 3.0, 1.8, 8.0), 0.5, 0.5)
        path = QPainterPath()
        path.moveTo(11.5, 3.0)
        path.lineTo(4.8, 7.0)
        path.lineTo(11.5, 11.0)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "next":
        path = QPainterPath()
        path.moveTo(2.5, 3.0)
        path.lineTo(9.2, 7.0)
        path.lineTo(2.5, 11.0)
        path.closeSubpath()
        p.drawPath(path)
        p.drawRoundedRect(QRectF(9.7, 3.0, 1.8, 8.0), 0.5, 0.5)
    elif kind in ("vol", "mute"):
        path = QPainterPath()
        path.moveTo(2.0, 5.2)
        path.lineTo(4.6, 5.2)
        path.lineTo(7.6, 2.8)
        path.lineTo(7.6, 11.2)
        path.lineTo(4.6, 8.8)
        path.lineTo(2.0, 8.8)
        path.closeSubpath()
        p.drawPath(path)
        pen = QPen(col, 1.35, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if kind == "vol":
            p.drawArc(QRectF(7.2, 4.6, 3.4, 4.8), -50 * 16, 100 * 16)
            p.drawArc(QRectF(8.2, 3.1, 4.6, 7.8), -50 * 16, 100 * 16)
        else:
            p.drawLine(QPointF(9.2, 5.0), QPointF(12.4, 9.0))
            p.drawLine(QPointF(12.4, 5.0), QPointF(9.2, 9.0))
    p.end()
    return QIcon(pm)


class _TrackLabel(QLabel):
    """Clickable elided track label that toggles Play/Pause on left-click."""

    def __init__(self, on_click, parent=None):
        super().__init__(parent)
        self._on_click = on_click
        self._full_text = ""
        self.setCursor(Qt.PointingHandCursor)

    def set_track_text(self, text):
        self._full_text = text or ""
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, Qt.ElideRight, max(60, self.maximumWidth() - 4))
        self.setText(elided)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_click:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)


class SpotifyMiniBar(QFrame):
    """Unobtrusive inline Spotify controls for the Quire Personal bottom bar."""

    def __init__(self, backend=None, enabled=True, parent=None):
        super().__init__(parent)
        self.backend = backend if backend is not None else SpotifyMprisBackend()
        self._user_enabled = bool(enabled)
        self._is_playing = False
        self._is_muted = False
        self._pre_mute_vol = 60
        self._pending_vol = None
        self._icon_color = "#cdd6f4"
        self._accent_color = "#89b4fa"
        self._last_state = None
        self._compact_mode = False

        self.setObjectName("SpotifyMiniBar")
        self.setFixedHeight(24)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setSpacing(3)

        self.prev_btn = QPushButton()
        self.prev_btn.setFixedSize(20, 20)
        self.prev_btn.setToolTip("Spotify: Previous Track")
        self.prev_btn.clicked.connect(self._on_prev)

        self.play_btn = QPushButton()
        self.play_btn.setFixedSize(20, 20)
        self.play_btn.setToolTip("Spotify: Play / Pause")
        self.play_btn.clicked.connect(self._on_play_pause)

        self.next_btn = QPushButton()
        self.next_btn.setFixedSize(20, 20)
        self.next_btn.setToolTip("Spotify: Next Track")
        self.next_btn.clicked.connect(self._on_next)

        self.track_lbl = _TrackLabel(self._on_play_pause, self)
        self.track_lbl.setMaximumWidth(185)
        self.track_lbl.setMinimumWidth(50)

        self.mute_btn = QPushButton()
        self.mute_btn.setFixedSize(20, 20)
        self.mute_btn.setToolTip("Spotify: Mute / Unmute (scroll wheel adjusts volume)")
        self.mute_btn.clicked.connect(self._on_toggle_mute)

        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(60)
        self.vol_slider.setFixedWidth(54)
        self.vol_slider.setFixedHeight(16)
        self.vol_slider.setToolTip("Spotify Volume: 60%")
        self.vol_slider.valueChanged.connect(self._on_slider_changed)

        lay.addWidget(self.prev_btn)
        lay.addWidget(self.play_btn)
        lay.addWidget(self.next_btn)
        lay.addWidget(self.track_lbl)
        lay.addWidget(self.mute_btn)
        lay.addWidget(self.vol_slider)

        self._vol_timer = QTimer(self)
        self._vol_timer.setSingleShot(True)
        self._vol_timer.setInterval(60)
        self._vol_timer.timeout.connect(self._flush_volume)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(2000)
        self._poll_timer.timeout.connect(self.poll_now)

        self.setVisible(False)
        self._refresh_icons()

        if self._user_enabled and not (backend is None and os.environ.get("QT_QPA_PLATFORM") == "offscreen"):
            self._poll_timer.start()
            QTimer.singleShot(300, self.poll_now)

    def apply_theme(self, t):
        self._icon_color = t["text"]
        self._accent_color = t["accent"]
        self.setStyleSheet(
            f"QFrame#SpotifyMiniBar {{ background-color: {t['bg_panel']}; "
            f"border: 1px solid {t['border']}; border-radius: 5px; }}"
            f"QFrame#SpotifyMiniBar QPushButton {{ background: transparent; border: none; "
            f"border-radius: 3px; padding: 0px; }}"
            f"QFrame#SpotifyMiniBar QPushButton:hover {{ background-color: {t['btn_hover']}; }}"
            f"QFrame#SpotifyMiniBar QLabel {{ color: {t['muted']}; font-size: 11px; "
            f"padding: 0px 3px; background: transparent; }}"
            f"QFrame#SpotifyMiniBar QSlider::groove:horizontal {{ height: 4px; "
            f"background: {t['border']}; border-radius: 2px; }}"
            f"QFrame#SpotifyMiniBar QSlider::sub-page:horizontal {{ height: 4px; "
            f"background: {t['accent']}; border-radius: 2px; }}"
            f"QFrame#SpotifyMiniBar QSlider::handle:horizontal {{ width: 9px; height: 9px; "
            f"margin: -3px 0px; background: {t['text']}; border-radius: 4px; }}"
        )
        self._refresh_icons()

    def _refresh_icons(self):
        self.prev_btn.setIcon(_make_media_icon("prev", self._icon_color))
        self.play_btn.setIcon(_make_media_icon("pause" if self._is_playing else "play", self._accent_color if self._is_playing else self._icon_color))
        self.next_btn.setIcon(_make_media_icon("next", self._icon_color))
        self.mute_btn.setIcon(_make_media_icon("mute" if self._is_muted else "vol", self._icon_color))

    def set_user_enabled(self, enabled):
        self._user_enabled = bool(enabled)
        if not self._user_enabled:
            self._poll_timer.stop()
            self.setVisible(False)
        else:
            if not (isinstance(self.backend, SpotifyMprisBackend) and os.environ.get("QT_QPA_PLATFORM") == "offscreen"):
                self._poll_timer.start()
            self.poll_now()

    def set_compact_mode(self, compact):
        self._compact_mode = bool(compact)
        self.track_lbl.setVisible(not self._compact_mode)
        if self._compact_mode:
            self.vol_slider.setVisible(False)
            self.mute_btn.setVisible(False)
        elif self._last_state and self._last_state.get("volume") is not None:
            self.vol_slider.setVisible(True)
            self.mute_btn.setVisible(True)

    def shutdown(self):
        self._poll_timer.stop()
        self._vol_timer.stop()

    def poll_now(self):
        if not self._user_enabled:
            self.setVisible(False)
            return None
        try:
            state = self.backend.get_state()
        except Exception:
            state = None
        self._last_state = state
        if not state:
            self.setVisible(False)
            return None

        status = state.get("status", "Stopped")
        title = state.get("title", "")
        artist = state.get("artist", "")
        album = state.get("album", "")
        vol = state.get("volume")

        if status == "Stopped" and not title:
            self.setVisible(False)
            return state

        self._is_playing = (status == "Playing")
        if title and artist:
            display = f"{title} — {artist}"
        elif title:
            display = title
        else:
            display = "Spotify"
        self.track_lbl.set_track_text(display)
        tip_lines = [f"{title}" if title else "Spotify"]
        if artist:
            tip_lines.append(f"Artist: {artist}")
        if album:
            tip_lines.append(f"Album: {album}")
        tip_lines.append(f"Status: {status} (click to Play/Pause)")
        self.track_lbl.setToolTip("\n".join(tip_lines))

        if vol is not None and not getattr(self, "_compact_mode", False):
            pct = int(round(max(0.0, min(1.0, float(vol))) * 100))
            self._is_muted = (pct == 0)
            if pct > 0:
                self._pre_mute_vol = pct
            if not self.vol_slider.isSliderDown() and not self._vol_timer.isActive():
                self.vol_slider.blockSignals(True)
                self.vol_slider.setValue(pct)
                self.vol_slider.blockSignals(False)
                self.vol_slider.setToolTip(f"Spotify Volume: {pct}%")
            self.vol_slider.setVisible(True)
            self.mute_btn.setVisible(True)
        else:
            self.vol_slider.setVisible(False)
            self.mute_btn.setVisible(False)

        self._refresh_icons()
        top_win = self.window()
        parent_w = top_win.width() if (top_win is not None and top_win is not self) else 1200
        self.setVisible(parent_w >= 960)
        return state

    def _on_play_pause(self):
        self.backend.play_pause()
        self._is_playing = not self._is_playing
        self._refresh_icons()
        QTimer.singleShot(150, self.poll_now)

    def _on_prev(self):
        self.backend.previous_track()
        QTimer.singleShot(180, self.poll_now)

    def _on_next(self):
        self.backend.next_track()
        QTimer.singleShot(180, self.poll_now)

    def _on_slider_changed(self, pct):
        self.vol_slider.setToolTip(f"Spotify Volume: {pct}%")
        self._is_muted = (pct == 0)
        if pct > 0:
            self._pre_mute_vol = pct
        self._refresh_icons()
        self._pending_vol = pct / 100.0
        self._vol_timer.start()

    def _flush_volume(self):
        if self._pending_vol is not None:
            self.backend.set_volume(self._pending_vol)
            self._pending_vol = None

    def _on_toggle_mute(self):
        if self.vol_slider.value() > 0:
            self._pre_mute_vol = self.vol_slider.value()
            self.vol_slider.setValue(0)
        else:
            self.vol_slider.setValue(max(10, self._pre_mute_vol))

    def wheelEvent(self, event):
        if not self.vol_slider.isVisible():
            super().wheelEvent(event)
            return
        delta = 5 if event.angleDelta().y() > 0 else -5
        new_val = max(0, min(100, self.vol_slider.value() + delta))
        self.vol_slider.setValue(new_val)
        event.accept()
