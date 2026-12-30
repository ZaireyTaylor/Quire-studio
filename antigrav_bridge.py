import os
import shutil
import subprocess
import time
from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QTextEdit, QVBoxLayout
)
from edition import IS_PUBLIC, PROFILE, load_personal_overlay, subprocess_kwargs
from exporter import _get_ignored, _sort_by_project_order

REVIEW_PRESETS = {
    "Prose & Pacing Critique": (
        "Act as a developmental line editor. Critique this draft for prose rhythm, pacing, "
        "showing vs. telling, dialogue naturalness, and filter/crutch word habits. "
        "Preserve the author's voice. Quote exact lines and give concise, actionable suggestions."
    ),
    "Tense & POV Deep Audit": (
        "Audit this draft strictly for tense consistency (past vs. present narrative slips outside dialogue) "
        "and POV consistency (head-hopping, psychic distance slips). "
        "Quote each offending line with its issue and a brief fix."
    ),
    "Continuity vs. Project Notes": (
        "Cross-check this draft carefully against the attached project notes (Characters, Timeline, Locations & Lore, Chapter Notes). "
        "List any contradictions, timeline mismatches, name/trait slips, or continuity gaps with exact quotes."
    ),
    "Full Book / Arc Continuity & Pacing Audit": (
        "Perform a multi-chapter developmental and continuity audit across the entire provided arc or manuscript. "
        "Track plot threads, character arcs, pacing highs and lows, timeline/continuity contradictions, repeated beats, "
        "and unresolved setups. Reference specific chapter names and give a prioritized revision roadmap."
    ),
    PROFILE["review_academic_preset"]: PROFILE["review_academic_prompt"],
    "Arc / Developmental Feedback": (
        "Provide developmental feedback on narrative stakes, scene transitions, character motivation, "
        "tension arc, and emotional resonance. Highlight what works best and the top 3 revisions to prioritize."
    ),
    "Custom Prompt": "",
}

if not IS_PUBLIC:
    _extra_presets = load_personal_overlay().get("review_presets") or {}
    if isinstance(_extra_presets, dict):
        for _pk, _pv in _extra_presets.items():
            if isinstance(_pk, str) and isinstance(_pv, str):
                REVIEW_PRESETS[_pk] = _pv

AI_CLIENTS = [
    {
        "id": "agy",
        "name": "Antigravity",
        "binary": "agy",
        "transport": "agy",
        "models": [
            ("Default (CLI Setting)", "default"),
            ("Gemini Helium (Low) — Fast / Lightest", "Gemini Helium (Low)"),
            ("Gemini Helium (Medium) — Balanced", "Gemini Helium (Medium)"),
            ("Gemini Helium (High)", "Gemini Helium (High)"),
            ("Gemini Carbon (Medium)", "Gemini Carbon (Medium)"),
            ("Gemini Carbon (High)", "Gemini Carbon (High)"),
            ("Gemini Neon (Medium)", "Gemini Neon (Medium)"),
            ("Gemini Neon (High) — Deepest", "Gemini Neon (High)"),
            ("Claude Sonnet 5.5 (Medium)", "Claude Sonnet 5.5 (Medium)"),
            ("Claude Opus 5.5 (Medium)", "Claude Opus 5.5 (Medium)"),
        ],
    },
    {
        "id": "claude",
        "name": "Claude Code",
        "binary": "claude",
        "transport": "stdin",
        "models": [
            ("Default (CLI Setting)", "default"),
            ("sonnet", "sonnet"),
            ("opus", "opus"),
            ("haiku", "haiku"),
        ],
    },
    {
        "id": "gemini",
        "name": "Gemini CLI",
        "binary": "gemini",
        "transport": "stdin",
        "models": [
            ("Default (CLI Setting)", "default"),
            ("gemini-2.5-pro", "gemini-2.5-pro"),
            ("gemini-2.5-flash", "gemini-2.5-flash"),
        ],
    },
    {
        "id": "codex",
        "name": "OpenAI Codex",
        "binary": "codex",
        "transport": "stdin",
        "models": [
            ("Default (CLI Setting)", "default"),
            ("gpt-5", "gpt-5"),
            ("o3", "o3"),
            ("o4-mini", "o4-mini"),
        ],
    },
    {
        "id": "ollama",
        "name": "Ollama (Local)",
        "binary": "ollama",
        "transport": "stdin",
        "models": [
            ("llama3.2", "llama3.2"),
            ("qwen2.5:14b", "qwen2.5:14b"),
            ("mistral", "mistral"),
        ],
    },
    {
        "id": "llm",
        "name": "llm CLI",
        "binary": "llm",
        "transport": "stdin",
        "models": [
            ("Default (CLI Setting)", "default"),
        ],
    },
]

_AI_CLIENT_MAP = {c["id"]: c for c in AI_CLIENTS}


def _list_ollama_models(bin_path):
    try:
        res = subprocess.run(
            [bin_path, "list"],
            capture_output=True,
            text=True,
            timeout=2,
            **subprocess_kwargs(),
        )
        if res.returncode == 0 and res.stdout:
            models = []
            for line in res.stdout.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                name = stripped.split()[0]
                if name.upper() == "NAME":
                    continue
                models.append((name, name))
            if models:
                return models
    except Exception:
        pass
    return list(_AI_CLIENT_MAP["ollama"]["models"])


def detect_installed_ai_clients():
    detected = []
    for spec in AI_CLIENTS:
        bin_path = shutil.which(spec["binary"])
        if bin_path:
            entry = dict(spec)
            entry["path"] = bin_path
            if spec["id"] == "ollama":
                entry["models"] = _list_ollama_models(bin_path)
            else:
                entry["models"] = list(spec["models"])
            detected.append(entry)
    return detected


def _build_stdin_command(client_id, bin_path, model_tier):
    model = (model_tier or "").strip()
    has_model = bool(model and model != "default")
    if client_id == "claude":
        cmd = [bin_path, "-p", "--output-format", "text"]
        if has_model:
            cmd.extend(["--model", model])
        return cmd
    if client_id == "gemini":
        cmd = [bin_path, "-p", ""]
        if has_model:
            cmd.extend(["-m", model])
        return cmd
    if client_id == "codex":
        cmd = [bin_path, "exec"]
        if has_model:
            cmd.extend(["-m", model])
        cmd.append("-")
        return cmd
    if client_id == "ollama":
        chosen = model if has_model else "llama3.2"
        return [bin_path, "run", chosen]
    if client_id == "llm":
        cmd = [bin_path]
        if has_model:
            cmd.extend(["-m", model])
        return cmd
    return [bin_path]

def estimate_tokens(text):
    return max(1, len(text) // 4)

def estimate_review_seconds(tokens, model_tier="default"):
    m = (model_tier or "default").lower()
    if "low" in m or ("helium" in m and "high" not in m):
        base, rate = 12, 1200.0
    elif any(k in m for k in ("high", "xhigh", "neon", "opus")):
        base, rate = 25, 500.0
    else:
        base, rate = 18, 800.0
    return max(15, min(480, int(round(base + (tokens / rate)))))

def _fmt_eta(seconds):
    s = max(0, int(seconds))
    mm, ss = divmod(s, 60)
    return f"{mm}:{ss:02d}"

def collect_scope_documents(
    project_root,
    scope="chapter",
    arc_name="",
    chapter_rel="",
    chapter_text="",
    include_ignored=False,
):
    if scope == "chapter" or not project_root or not os.path.isdir(project_root):
        rel = chapter_rel or "Untitled"
        return rel, [(rel, chapter_text or "")]

    ignored = set() if include_ignored else _get_ignored(project_root)
    base_dir = os.path.join(project_root, arc_name) if (scope == "arc" and arc_name) else project_root
    if not os.path.isdir(base_dir):
        return (f"Arc: {arc_name}" if scope == "arc" else "Full Project"), []

    docs = []
    for dirpath, dirnames, filenames in os.walk(base_dir):
        dirnames[:] = sorted([d for d in dirnames if not d.startswith(".")])
        dir_files = _sort_by_project_order(
            project_root,
            [os.path.join(dirpath, fn) for fn in filenames if os.path.isfile(os.path.join(dirpath, fn))],
        )
        for full_p in dir_files:
            fn = os.path.basename(full_p)
            if not (fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md"):
                continue
            rel_p = os.path.relpath(full_p, project_root)
            if rel_p in ignored:
                continue
            if chapter_rel and rel_p == chapter_rel and chapter_text:
                txt = chapter_text
            else:
                try:
                    with open(full_p, "r", encoding="utf-8", errors="replace") as f:
                        txt = f.read()
                except Exception:
                    continue
            if txt.strip():
                docs.append((rel_p, txt))

    title = f"Arc: {arc_name}" if scope == "arc" else f"Full Project: {os.path.basename(project_root) or 'Project'}"
    return title, docs

def build_review_prompt(
    preset_name,
    chapter_rel,
    chapter_text,
    notes_dict=None,
    chapter_note="",
    custom_instruction="",
    include_world_notes=False,
    include_chapter_note=False,
    scope="chapter",
    documents=None,
    scope_title="",
):
    parts = []
    base_inst = REVIEW_PRESETS.get(preset_name, "").strip()
    if base_inst:
        parts.append(base_inst)
    if custom_instruction.strip():
        parts.append(f"Additional instructions:\n{custom_instruction.strip()}")

    if scope in ("arc", "book") and documents is not None:
        header = f"## Scope: {scope_title or scope.title()} ({len(documents)} document(s))"
        doc_blocks = [f"### Document: {rel}\n\n{txt.strip()}" for rel, txt in documents if txt.strip()]
        parts.append(header + "\n\n" + ("\n\n---\n\n".join(doc_blocks) if doc_blocks else "(No documents found in scope.)"))
    else:
        parts.append(f"## Active Document: {chapter_rel or 'Untitled'}\n\n{chapter_text.strip()}")
        if include_chapter_note and chapter_note and chapter_note.strip():
            parts.append(f"## Active Chapter / Assignment Notes\n\n{chapter_note.strip()}")

    if include_world_notes and isinstance(notes_dict, dict):
        non_empty = [(k, v.strip()) for k, v in notes_dict.items() if isinstance(v, str) and v.strip()]
        if non_empty:
            blocks = [f"### {k}\n{v}" for k, v in non_empty]
            parts.append("## Project Reference Notes\n\n" + "\n\n".join(blocks))
    return "\n\n---\n\n".join(parts)

class AntigravityWorker(QThread):
    status_changed = Signal(str)
    prompt_received = Signal()
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, prompt, project_root, model_tier="default", client_id="agy"):
        super().__init__()
        self.prompt = prompt
        self.project_root = project_root
        self.model_tier = model_tier
        self.client_id = client_id or "agy"
        self._proc = None
        self._cancelled = False

    def cancel(self):
        self._cancelled = True
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except OSError:
                pass

    def run(self):
        spec = _AI_CLIENT_MAP.get(self.client_id, _AI_CLIENT_MAP["agy"])
        client_name = spec["name"]
        binary_name = spec["binary"]
        cli_bin = shutil.which(binary_name)
        if not cli_bin:
            self.failed.emit(
                f"{client_name} CLI ('{binary_name}') was not found on PATH.\n\n"
                "You can click 'Copy Prompt' to paste this packaged review into any AI assistant."
            )
            return

        tmp_prompt_path = None
        is_large = len(self.prompt.encode("utf-8")) > 90000
        total_timeout = 600 if is_large else 240
        use_stdin = spec["transport"] != "agy"
        try:
            if not use_stdin:
                cmd = [cli_bin, "--output-format", "text", "--disable-slash-commands"]
                if self.model_tier and self.model_tier != "default":
                    cmd.extend(["--model", self.model_tier])
                if is_large and self.project_root and os.path.isdir(self.project_root):
                    self.status_changed.emit(f"Staging manuscript for {client_name}...")
                    notes_dir = os.path.join(self.project_root, ".notes")
                    os.makedirs(notes_dir, exist_ok=True)
                    tmp_prompt_path = os.path.join(notes_dir, ".antigrav_review_input.md")
                    with open(tmp_prompt_path, "w", encoding="utf-8") as f:
                        f.write(self.prompt)
                    short_prompt = (
                        "Read the file '.notes/.antigrav_review_input.md' in full and follow the review instructions inside it. "
                        "Output only your complete review in Markdown without modifying any files."
                    )
                    cmd.append(f"--print={short_prompt}")
                else:
                    cmd.append(f"--print={self.prompt}")
                self.status_changed.emit(f"Launching {client_name}...")
                self._proc = subprocess.Popen(
                    cmd,
                    cwd=self.project_root or None,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    **subprocess_kwargs(),
                )
            else:
                cmd = _build_stdin_command(spec["id"], cli_bin, self.model_tier)
                self.status_changed.emit(f"Launching {client_name}...")
                self._proc = subprocess.Popen(
                    cmd,
                    cwd=self.project_root or None,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    **subprocess_kwargs(),
                )
                if self._proc.stdin is not None:
                    try:
                        self._proc.stdin.write(self.prompt)
                    except BrokenPipeError:
                        pass
                    finally:
                        try:
                            self._proc.stdin.close()
                        except OSError:
                            pass

            try:
                stdout, stderr = self._proc.communicate(timeout=1.5)
            except subprocess.TimeoutExpired:
                if self._cancelled:
                    self.failed.emit("Review cancelled.")
                    return
                self.prompt_received.emit()
                self.status_changed.emit(f"{client_name} received the prompt — processing...")
                stdout, stderr = self._proc.communicate(timeout=total_timeout)

            if self._cancelled:
                self.failed.emit("Review cancelled.")
                return
            if self._proc.returncode == 0:
                out = (stdout or "").strip()
                self.finished_ok.emit(out or f"({client_name} returned an empty response.)")
            else:
                err = (stderr or stdout or f"{client_name} CLI returned an error.").strip()
                self.failed.emit(err)
        except subprocess.TimeoutExpired:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.kill()
                except OSError:
                    pass
            mins = 10 if is_large else 4
            self.failed.emit(f"{client_name} request timed out after {mins} minutes.")
        except Exception as e:
            self.failed.emit(str(e))
        finally:
            self._proc = None
            if tmp_prompt_path and os.path.exists(tmp_prompt_path):
                try:
                    os.remove(tmp_prompt_path)
                except OSError:
                    pass


AIReviewWorker = AntigravityWorker


class AntigravityReviewDialog(QDialog):
    def __init__(
        self,
        parent,
        project_root,
        chapter_rel,
        chapter_text,
        notes_dict=None,
        chapter_note="",
        is_uni=False,
        on_save_note_callback=None,
        arcs=None,
        default_scope="chapter",
        default_arc="",
        detected_clients=None,
    ):
        super().__init__(parent)
        self.project_root = project_root
        self.chapter_rel = chapter_rel or ""
        self.chapter_text = chapter_text or ""
        self.notes_dict = notes_dict or {}
        self.chapter_note = chapter_note or ""
        self.on_save_note_callback = on_save_note_callback
        self.arcs = list(arcs) if arcs else []
        self._detected_clients = (
            detect_installed_ai_clients()
            if detected_clients is None
            else list(detected_clients)
        )
        self._has_ai_client = bool(self._detected_clients)
        self._active_client_label = self._detected_clients[0]["name"] if self._has_ai_client else "AI"
        self.worker = None
        self._last_response = ""
        self._run_started_at = 0.0
        self._est_seconds = 20
        self._prompt_confirmed = False
        self._run_doc_count = 0
        self._run_tokens = 0
        self._eta_timer = QTimer(self)
        self._eta_timer.setInterval(1000)
        self._eta_timer.timeout.connect(self._tick_eta)

        if self._has_ai_client:
            self.setWindowTitle(f"AI Deep Review — {self.chapter_rel or 'Project'}")
            self.resize(840, 650)
        else:
            self.setWindowTitle(f"AI Prompt Builder (Copy & Paste) — {self.chapter_rel or 'Project'}")
            self.resize(780, 560)

        lay = QVBoxLayout(self)
        self.form = QFormLayout()

        scope_row = QHBoxLayout()
        self.scope_cb = QComboBox()
        if self.chapter_rel and self.chapter_text.strip():
            self.scope_cb.addItem(f"Current Document ({os.path.basename(self.chapter_rel)})", "chapter")
        if self.arcs:
            self.scope_cb.addItem("Single Arc / Folder", "arc")
        if self.project_root and os.path.isdir(self.project_root):
            self.scope_cb.addItem("Full Book / Project", "book")
        if self.scope_cb.count() == 0:
            self.scope_cb.addItem("Current Document", "chapter")
        s_idx = self.scope_cb.findData(default_scope)
        if s_idx != -1:
            self.scope_cb.setCurrentIndex(s_idx)

        self.arc_cb = QComboBox()
        self.arc_cb.addItems(self.arcs)
        if default_arc and default_arc in self.arcs:
            self.arc_cb.setCurrentText(default_arc)
        scope_row.addWidget(self.scope_cb, 1)
        scope_row.addWidget(self.arc_cb, 1)
        self.form.addRow("Review Scope:", scope_row)

        self.preset_cb = QComboBox()
        self.preset_cb.addItems(list(REVIEW_PRESETS.keys()))
        if is_uni:
            self.preset_cb.setCurrentText(PROFILE["review_academic_preset"])
        elif self.scope_cb.currentData() in ("arc", "book"):
            self.preset_cb.setCurrentText("Full Book / Arc Continuity & Pacing Audit")
        self.form.addRow("Review Preset:", self.preset_cb)

        self.client_cb = QComboBox()
        for c in self._detected_clients:
            self.client_cb.addItem(c["name"], c["id"])
        self.form.addRow("AI Client:", self.client_cb)

        self.model_cb = QComboBox()
        self.model_cb.setEditable(True)
        self.form.addRow("Model:", self.model_cb)

        chk_row = QHBoxLayout()
        self.chk_world = QCheckBox("Include Worldbuilding / Rubric Notes")
        self.chk_world.setChecked(False)
        self.chk_ch_note = QCheckBox("Include Chapter / Assignment Notes")
        self.chk_ch_note.setChecked(False)
        chk_row.addWidget(self.chk_world)
        chk_row.addWidget(self.chk_ch_note)
        chk_row.addStretch(1)
        self.form.addRow("Context:", chk_row)

        self.extra_edit = QLineEdit()
        self.extra_edit.setPlaceholderText("Optional extra focus (e.g. 'Check Aria's dialogue voice' or custom prompt)...")
        self.form.addRow("Extra Instructions:", self.extra_edit)
        lay.addLayout(self.form)

        self.token_lbl = QLabel("")
        lay.addWidget(self.token_lbl)

        self.status_lbl = QLabel("")
        self.status_lbl.setVisible(False)
        lay.addWidget(self.status_lbl)

        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumHeight(16)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setVisible(False)
        lay.addWidget(self.progress_bar)

        self.output_view = QTextEdit()
        self.output_view.setReadOnly(True)
        self.output_view.setFont(QFont("Sans", 10))
        lay.addWidget(self.output_view, 1)

        btn_row = QHBoxLayout()
        self.send_btn = QPushButton("Send to AI")
        self.send_btn.clicked.connect(self.run_review)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel_review)
        self.copy_prompt_btn = QPushButton("Copy Prompt")
        self.copy_prompt_btn.clicked.connect(self.copy_prompt)
        self.copy_resp_btn = QPushButton("Copy Response")
        self.copy_resp_btn.clicked.connect(self.copy_response)
        self.save_note_btn = QPushButton("Save to Notes")
        self.save_note_btn.setEnabled(False)
        self.save_note_btn.clicked.connect(self.save_to_notes)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.send_btn)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.copy_prompt_btn)
        btn_row.addWidget(self.copy_resp_btn)
        btn_row.addWidget(self.save_note_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)

        if self._has_ai_client:
            self.form.setRowVisible(self.client_cb, True)
            self.form.setRowVisible(self.model_cb, True)
            self.client_cb.setVisible(True)
            self.model_cb.setVisible(True)
            self.send_btn.setVisible(True)
            self.copy_resp_btn.setVisible(True)
            self.save_note_btn.setVisible(True)
            self.copy_prompt_btn.setText("Copy Prompt")
            self._on_client_changed()
        else:
            self.form.setRowVisible(self.client_cb, False)
            self.form.setRowVisible(self.model_cb, False)
            self.client_cb.setVisible(False)
            self.model_cb.setVisible(False)
            self.send_btn.setVisible(False)
            self.cancel_btn.setVisible(False)
            self.copy_resp_btn.setVisible(False)
            self.save_note_btn.setVisible(False)
            self.status_lbl.setVisible(False)
            self.progress_bar.setVisible(False)
            self.copy_prompt_btn.setText("Copy Prompt to Clipboard")
            self.copy_prompt_btn.setDefault(True)

        self.client_cb.currentIndexChanged.connect(self._on_client_changed)
        self.scope_cb.currentIndexChanged.connect(self._on_scope_changed)
        self.arc_cb.currentIndexChanged.connect(self._update_token_estimate)
        self.preset_cb.currentTextChanged.connect(self._on_preset_changed)
        self.chk_world.toggled.connect(self._update_token_estimate)
        self.chk_ch_note.toggled.connect(self._update_token_estimate)
        self.extra_edit.textChanged.connect(self._update_token_estimate)
        self._on_scope_changed()

    def _current_client_spec(self):
        if not self._has_ai_client:
            return None
        cid = self.client_cb.currentData()
        for c in self._detected_clients:
            if c["id"] == cid:
                return c
        return self._detected_clients[0]

    def _on_client_changed(self):
        spec = self._current_client_spec()
        if not spec:
            return
        self._active_client_label = spec["name"]
        self.model_cb.clear()
        for label, val in spec.get("models", [("Default (CLI Setting)", "default")]):
            self.model_cb.addItem(label, val)
        if not (self.worker and self.worker.isRunning()):
            self.send_btn.setText(f"Send to {spec['name']}")
        self.output_view.setPlaceholderText(
            f"Click 'Send to {spec['name']}' to run a deep review, or 'Copy Prompt' to paste it manually."
        )
        if self.token_lbl.text():
            self._update_token_estimate()

    def _on_scope_changed(self):
        sc = self.scope_cb.currentData()
        self.arc_cb.setVisible(sc == "arc")
        self.arc_cb.setEnabled(sc == "arc")
        self.chk_ch_note.setEnabled(sc == "chapter")
        if sc != "chapter":
            self.chk_ch_note.setChecked(False)
            self.save_note_btn.setText("Save to Project Notes")
            if self.preset_cb.currentText() == "Prose & Pacing Critique":
                self.preset_cb.setCurrentText("Full Book / Arc Continuity & Pacing Audit")
        else:
            self.save_note_btn.setText("Save to Chapter Notes")
        self._update_token_estimate()

    def _on_preset_changed(self, name):
        if name in ("Continuity vs. Project Notes", "Full Book / Arc Continuity & Pacing Audit"):
            self.chk_world.setChecked(True)
            if self.scope_cb.currentData() == "chapter":
                self.chk_ch_note.setChecked(True)
        self._update_token_estimate()

    def _collect_current_scope(self):
        sc = self.scope_cb.currentData() or "chapter"
        arc = self.arc_cb.currentText() if sc == "arc" else ""
        return sc, collect_scope_documents(
            self.project_root,
            scope=sc,
            arc_name=arc,
            chapter_rel=self.chapter_rel,
            chapter_text=self.chapter_text,
        )

    def _current_prompt(self):
        sc, (scope_title, docs) = self._collect_current_scope()
        return build_review_prompt(
            self.preset_cb.currentText(),
            self.chapter_rel,
            self.chapter_text,
            notes_dict=self.notes_dict,
            chapter_note=self.chapter_note,
            custom_instruction=self.extra_edit.text(),
            include_world_notes=self.chk_world.isChecked(),
            include_chapter_note=self.chk_ch_note.isChecked(),
            scope=sc,
            documents=docs if sc in ("arc", "book") else None,
            scope_title=scope_title,
        )

    def _update_token_estimate(self):
        sc, (scope_title, docs) = self._collect_current_scope()
        p = build_review_prompt(
            self.preset_cb.currentText(),
            self.chapter_rel,
            self.chapter_text,
            notes_dict=self.notes_dict,
            chapter_note=self.chapter_note,
            custom_instruction=self.extra_edit.text(),
            include_world_notes=self.chk_world.isChecked(),
            include_chapter_note=self.chk_ch_note.isChecked(),
            scope=sc,
            documents=docs if sc in ("arc", "book") else None,
            scope_title=scope_title,
        )
        toks = estimate_tokens(p)
        words = sum(len(t.split()) for _, t in docs)
        if self._has_ai_client:
            spec = self._current_client_spec()
            status = f"{spec['name']} detected" if spec else "AI CLI detected"
            warn = "   •   Large review (may take 1–3 min)" if toks > 80000 else ""
            self.token_lbl.setText(f"{len(docs)} doc(s), ~{words:,} words   •   Est. ~{toks:,} tokens   •   {status}{warn}")
        else:
            self.token_lbl.setText(
                f"{len(docs)} doc(s), ~{words:,} words   •   Est. ~{toks:,} tokens   •   "
                "No local AI CLI detected — Copy & Paste into any AI chat"
            )
            self.output_view.setPlainText(p)

    def copy_prompt(self):
        QApplication.clipboard().setText(self._current_prompt())
        self.token_lbl.setText("Prompt copied to clipboard!")

    def copy_response(self):
        if self._last_response:
            QApplication.clipboard().setText(self._last_response)

    def save_to_notes(self):
        if self._last_response and self.on_save_note_callback:
            sc = self.scope_cb.currentData() or "chapter"
            scope_lbl = f" — {self.arc_cb.currentText()}" if sc == "arc" else (" — Full Book" if sc == "book" else "")
            header = f"\n\n### {self._active_client_label} Review ({self.preset_cb.currentText()}{scope_lbl})\n"
            self.on_save_note_callback(header + self._last_response, sc)
            dest = "Chapter / Assignment Notes" if sc == "chapter" else "Project Notes (General tab)"
            QMessageBox.information(self, "Saved", f"Review appended to {dest}.")

    def run_review(self):
        spec = self._current_client_spec()
        if not spec:
            self.copy_prompt()
            return
        sc, (_title, docs) = self._collect_current_scope()
        if not docs or not any(t.strip() for _, t in docs):
            QMessageBox.information(self, "Nothing to Review", "No non-empty documents were found in the selected scope.")
            return
        prompt = self._current_prompt()
        if self.preset_cb.currentText() == "Custom Prompt" and not self.extra_edit.text().strip():
            QMessageBox.information(self, "Custom Prompt", "Enter your instructions in 'Extra Instructions' first.")
            return
        client_name = spec["name"]
        self._active_client_label = client_name
        self.send_btn.setEnabled(False)
        self.send_btn.setText("Processing...")
        self.cancel_btn.setVisible(True)
        idx = self.model_cb.findText(self.model_cb.currentText())
        chosen_model = self.model_cb.itemData(idx) if idx != -1 else self.model_cb.currentText().strip()
        model_arg = chosen_model or "default"
        self._run_started_at = time.monotonic()
        self._run_doc_count = len(docs)
        self._run_tokens = estimate_tokens(prompt)
        self._est_seconds = estimate_review_seconds(self._run_tokens, model_arg)
        self._prompt_confirmed = False
        self.status_lbl.setText(f"Sending {len(docs)} document(s) (~{self._run_tokens:,} tokens) to {client_name}...")
        self.status_lbl.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat(f"Connecting...  •  Est. total: ~{_fmt_eta(self._est_seconds)}")
        self.progress_bar.setVisible(True)
        self.output_view.setPlainText(
            f"Sending {len(docs)} document(s) (~{self._run_tokens:,} tokens) to {client_name}...\n"
            f"Estimated turnaround: ~{_fmt_eta(self._est_seconds)}."
        )
        self._eta_timer.start()
        self.worker = AntigravityWorker(prompt, self.project_root, model_arg, client_id=spec["id"])
        self.worker.status_changed.connect(self._on_status_changed)
        self.worker.prompt_received.connect(self._on_prompt_received)
        self.worker.finished_ok.connect(self._on_ok)
        self.worker.failed.connect(self._on_fail)
        self.worker.start()

    def cancel_review(self):
        if self.worker and self.worker.isRunning():
            self.status_lbl.setText("Cancelling review...")
            self.worker.cancel()

    def _on_status_changed(self, msg):
        if not self._prompt_confirmed:
            self.status_lbl.setText(msg)

    def _on_prompt_received(self):
        self._prompt_confirmed = True
        self.output_view.setPlainText(
            f"✓ {self._active_client_label} received your prompt ({self._run_doc_count} doc(s), ~{self._run_tokens:,} tokens) "
            f"and is actively processing your review...\n"
            f"Estimated time remaining: ~{_fmt_eta(max(1, self._est_seconds - int(time.monotonic() - self._run_started_at)))}"
        )
        self._tick_eta()

    def _tick_eta(self):
        elapsed = int(time.monotonic() - self._run_started_at)
        rem = max(0, self._est_seconds - elapsed)
        if self._prompt_confirmed:
            if rem > 0:
                pct = min(95, int((elapsed * 95) / max(1, self._est_seconds)))
                self.progress_bar.setRange(0, 100)
                self.progress_bar.setValue(pct)
                self.progress_bar.setFormat(f"Elapsed: {_fmt_eta(elapsed)}   •   Est. remaining: ~{_fmt_eta(rem)}")
                self.status_lbl.setText(
                    f"✓ {self._active_client_label} received the prompt — processing ({self._run_doc_count} doc(s), ~{self._run_tokens:,} tokens)"
                )
            else:
                self.progress_bar.setRange(0, 0)
                self.status_lbl.setText(
                    f"✓ {self._active_client_label} is still processing (deep analysis)...   •   Elapsed: {_fmt_eta(elapsed)}"
                )
        else:
            self.progress_bar.setFormat(f"Connecting... ({_fmt_eta(elapsed)})   •   Est. total: ~{_fmt_eta(self._est_seconds)}")

    def _on_ok(self, text):
        self._eta_timer.stop()
        elapsed = int(time.monotonic() - self._run_started_at)
        self._last_response = text
        self.send_btn.setEnabled(True)
        self.send_btn.setText(f"Send to {self._active_client_label}")
        self.cancel_btn.setVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.progress_bar.setFormat(f"Done in {_fmt_eta(elapsed)}")
        self.status_lbl.setText(f"✓ Review complete in {_fmt_eta(elapsed)}")
        self.save_note_btn.setEnabled(bool(self.on_save_note_callback))
        self.output_view.setMarkdown(text)

    def _on_fail(self, err):
        self._eta_timer.stop()
        self.send_btn.setEnabled(True)
        self.send_btn.setText(f"Send to {self._active_client_label}")
        self.cancel_btn.setVisible(False)
        self.progress_bar.setVisible(False)
        self.status_lbl.setText("Review stopped." if "cancelled" in err.lower() else "Review failed.")
        self.output_view.setPlainText(err)
        if "cancelled" not in err.lower():
            QMessageBox.warning(self, f"{self._active_client_label} Review", err)

    def closeEvent(self, event):
        self._eta_timer.stop()
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(1500)
        super().closeEvent(event)


AIReviewDialog = AntigravityReviewDialog
