# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Clean-room native Docked AI Design Assistant for RevoEDA.

Provides a docked ``AITerminalDock`` inside ``schematicEditor``, ``symbolEditor``,
``layoutEditor``, and ``SimMainWindow`` (``Ctrl+T``) supporting:
- Multi-provider LLM backends (OpenAI, Anthropic Claude, Google Gemini) with
  API keys kept in the system keyring when one is available, otherwise in a
  Fernet-encrypted local file under ``~/.revoeda/ai_keys.enc``.
- Strictly schema-validated design edits (``ai:``, ``ops:``, ``plan:``,
  ``layplan:``, ``tb:``, ``tbnew:``, ``symnew:``, ``tbschematic:``) backed by
  ``revoedaEditor.fileio.schemaValidation`` and multi-step snapshot ``undo``.
- Read-only schematic context (``context:``) and cross-view reference (``ref:``)
  injection plus local ``symbol.json`` pin/parameter resolution.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import platform
import re
from pathlib import Path
from typing import Any

import orjson
from cryptography.fernet import Fernet
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from revoedaEditor.backend.startThread import startThread
from revoedaEditor.features import sim as revsim
from revoedaEditor.fileio import schemaValidation as sv
from revoedaEditor.netlisting import recordsNetlist

FEATURE_NAME = "ai_terminal"
FEATURE_CONFIG: dict = {
    "plugin_name": "NativeAITerminal",
    "plugin_version": "2.0.0",
    "plugin_api": 2,
    "min_app_version": "2.0.0",
    "license": "MPL-2.0",
    "license_required": False,
    "provides": ["aiTerminal"],
    "menu_items": [
        {
            "location": "menuBar",
            "menu": "Utilities",
            "action": "AITerminal",
            "text": "AI Terminal",
            "callback": "toggleAITerminal",
            "shortcut": "Ctrl+T",
            "read_only_safe": True,
            "apply": ["schematicEditor", "symbolEditor", "layoutEditor"],
        },
        {
            "location": "menuBar",
            "menu": "Tools",
            "action": "AITerminal",
            "text": "AI Terminal",
            "callback": "toggleAITerminal",
            "shortcut": "Ctrl+T",
            "read_only_safe": True,
            "apply": ["SimMainWindow"],
        },
    ],
}

MODEL_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("OpenAI — gpt-4.1", "openai", "gpt-4.1"),
    ("OpenAI — o4-mini", "openai", "o4-mini"),
    ("Anthropic — Claude Opus 5.5", "anthropic", "claude-opus-5-5"),
    ("Anthropic — Claude Sonnet 5.5", "anthropic", "claude-sonnet-5-5"),
    ("Anthropic — Claude Haiku 5.5", "anthropic", "claude-haiku-5-5"),
    ("Google Gemini — gemini-2.5-pro", "gemini", "gemini-2.5-pro"),
    ("Google Gemini — gemini-2.5-flash", "gemini", "gemini-2.5-flash"),
)


# ---------------------------------------------------------------------------
# API Key Store (system keyring, or ~/.revoeda/ai_keys.enc as the fallback)
# ---------------------------------------------------------------------------


class EncryptedKeyStore:
    """API key store.

    Keys go to the system keyring when the ``keyring`` package and a working
    backend are present. Otherwise they are kept in a Fernet-encrypted file
    in ``~/.revoeda/``; that file is tied to this machine and user, which
    keeps keys out of plain sight but does not protect them from someone who
    can already read this user's files.
    """

    KEYRING_SERVICE = "revoeda-ai"

    def __init__(self, vaultDir: Path | None = None, useKeyring: bool | None = None):
        self.vaultDir = vaultDir or (Path.home() / ".revoeda")
        self.saltPath = self.vaultDir / "ai_vault.salt"
        self.vaultPath = self.vaultDir / "ai_keys.enc"
        # an explicit vault directory means "use exactly this file"
        self.useKeyring = (vaultDir is None) if useKeyring is None else useKeyring

    def _keyring(self):
        """The keyring module when a usable backend exists, else None."""
        if not self.useKeyring:
            return None
        try:
            import keyring
            from keyring.backends import fail
            if isinstance(keyring.get_keyring(), fail.Keyring):
                return None
            return keyring
        except Exception:
            return None

    def storageDescription(self) -> str:
        if self._keyring() is not None:
            return "the system keyring"
        return f"an encrypted file, {self.vaultPath}"

    @staticmethod
    def _writePrivate(path: Path, data: bytes) -> None:
        """Write a file that is never readable by other users."""
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        if platform.system() != "Windows":
            path.chmod(0o600)

    def _cipher(self) -> Fernet:
        self.vaultDir.mkdir(parents=True, exist_ok=True)
        if not self.saltPath.is_file():
            self._writePrivate(self.saltPath, os.urandom(16))
        salt = self.saltPath.read_bytes()
        rawSecret = f"revoeda-ce:{platform.node()}:{Path.home()}".encode("utf-8")
        dk = hashlib.pbkdf2_hmac("sha256", rawSecret, salt, 200_000, dklen=32)
        return Fernet(base64.urlsafe_b64encode(dk))

    def loadKeys(self) -> dict[str, str]:
        """Keys held in the encrypted file (not the keyring)."""
        if not self.vaultPath.is_file():
            return {}
        try:
            decrypted = self._cipher().decrypt(self.vaultPath.read_bytes())
            data = json.loads(decrypted.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _writeFileKeys(self, keys: dict[str, str]) -> None:
        if not keys:
            self.vaultPath.unlink(missing_ok=True)
            return
        token = self._cipher().encrypt(json.dumps(keys).encode("utf-8"))
        self._writePrivate(self.vaultPath, token)

    def setKey(self, provider: str, apiKey: str) -> None:
        apiKey = apiKey.strip()
        keyring = self._keyring()
        if keyring is not None:
            try:
                keyring.set_password(self.KEYRING_SERVICE, provider, apiKey)
                fileKeys = self.loadKeys()
                if fileKeys.pop(provider, None) is not None:
                    self._writeFileKeys(fileKeys)
                return
            except Exception:
                pass  # keyring refused; fall back to the file
        keys = self.loadKeys()
        keys[provider] = apiKey
        self._writeFileKeys(keys)

    def getKey(self, provider: str) -> str:
        envMap = {
            "openai": "OPENAI_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "gemini": "GEMINI_API_KEY",
        }
        envVal = os.environ.get(envMap.get(provider, ""), "").strip()
        if envVal:
            return envVal
        keyring = self._keyring()
        if keyring is not None:
            try:
                stored = keyring.get_password(self.KEYRING_SERVICE, provider)
            except Exception:
                stored = None
            if stored:
                return stored
        fileKey = self.loadKeys().get(provider, "")
        if fileKey and keyring is not None:
            # move a key saved before the keyring was available
            self.setKey(provider, fileKey)
        return fileKey


# ---------------------------------------------------------------------------
# Targeted JSON Record Operations Engine (ops:)
# ---------------------------------------------------------------------------


def applyTargetedOps(designData: list[dict], ops: list[dict]) -> list[dict]:
    """Apply deterministic ``add``/``set``/``replace``/``move``/``delete`` ops."""
    if not isinstance(designData, list) or len(designData) < 2:
        raise ValueError("Design array must contain at least header and grid config")

    updated = copy.deepcopy(designData)
    header = updated[:2]
    records = updated[2:]

    def _findIdx(matchSpec: dict) -> int:
        for idx, rec in enumerate(records):
            if not isinstance(rec, dict):
                continue
            if all(rec.get(k) == v for k, v in matchSpec.items()):
                return idx
        raise KeyError(f"No record matched selector {matchSpec}")

    for op in ops:
        action = str(op.get("op", "")).lower()
        if action == "add":
            rec = op.get("record")
            if not isinstance(rec, dict):
                raise ValueError("'add' op requires a dict 'record'")
            records.append(copy.deepcopy(rec))
        elif action == "delete":
            idx = op.get("index") if "index" in op else _findIdx(op.get("match", {}))
            records.pop(int(idx))
        elif action == "replace":
            idx = op.get("index") if "index" in op else _findIdx(op.get("match", {}))
            records[int(idx)] = copy.deepcopy(op["record"])
        elif action == "set":
            idx = op.get("index") if "index" in op else _findIdx(op.get("match", {}))
            fields = op.get("fields", {})
            if isinstance(fields, dict):
                records[int(idx)].update(copy.deepcopy(fields))
        elif action == "move":
            idx = op.get("index") if "index" in op else _findIdx(op.get("match", {}))
            dx = float(op.get("dx", 0))
            dy = float(op.get("dy", 0))
            rec = records[int(idx)]
            for key in ("loc", "st", "end", "p1", "p2", "tl", "br"):
                if key in rec and isinstance(rec[key], list) and len(rec[key]) == 2:
                    nx = rec[key][0] + dx
                    ny = rec[key][1] + dy
                    rec[key] = [
                        int(nx) if float(nx).is_integer() else nx,
                        int(ny) if float(ny).is_integer() else ny,
                    ]
        else:
            raise ValueError(f"Unsupported operation kind: {action!r}")

    return header + records


def generateSymbolRecordsFromSchematic(schData: list[dict]) -> list[dict]:
    """Deterministically build a valid ``symbol`` JSON array from schematic pins."""
    pins: list[tuple[str, str]] = []
    for rec in schData[2:] if len(schData) > 2 else []:
        if isinstance(rec, dict) and rec.get("type") == "scp":
            pname = str(rec.get("pn") or rec.get("nam") or "").strip()
            pdir = str(rec.get("pd", "Inout"))
            if pname and all(p[0] != pname for p in pins):
                pins.append((pname, pdir))

    leftPins = [p for p in pins if p[1].lower() == "input"]
    rightPins = [p for p in pins if p[1].lower() != "input"]
    rows = max(len(leftPins), len(rightPins), 1)
    halfH = max(30, rows * 15)
    halfW = 40

    symRecords: list[dict] = [
        sv.make_view_header("symbol"),
        {"snapGrid": [5, 5]},
        {"type": "rect", "rect": [-halfW, -halfH, 2 * halfW, 2 * halfH], "loc": [0, 0]},
    ]
    for i, (pname, pdir) in enumerate(leftPins):
        y = -halfH + 15 + i * 20
        symRecords.append({
            "type": "pin",
            "nam": pname,
            "pd": pdir,
            "pt": "Signal",
            "loc": [-halfW - 20, y],
            "st": [20, 0],
            "ang": 0,
        })
    for i, (pname, pdir) in enumerate(rightPins):
        y = -halfH + 15 + i * 20
        symRecords.append({
            "type": "pin",
            "nam": pname,
            "pd": pdir,
            "pt": "Signal",
            "loc": [halfW + 20, y],
            "st": [-20, 0],
            "ang": 0,
        })
    return symRecords


# ---------------------------------------------------------------------------
# LLM Client Adapter (OpenAI, Anthropic, Google Gemini)
# ---------------------------------------------------------------------------


# Claude models that take the server-side refusal fallback.
_ANTHROPIC_FALLBACK_MODELS = frozenset({"claude-opus-5-5", "claude-sonnet-5-5"})
_ANTHROPIC_MAX_TOKENS = 64000
_CUT_OFF_HINT = (
    "The reply was cut off before it finished, so nothing was applied. "
    "Ask for a smaller change, or use 'ops:' so only the edits are returned."
)


def _callAnthropic(model: str, apiKey: str, systemPrompt: str, userPrompt: str) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=apiKey)
    request = {
        "model": model,
        "max_tokens": _ANTHROPIC_MAX_TOKENS,
        "system": systemPrompt,
        "messages": [{"role": "user", "content": userPrompt}],
    }
    try:
        # streamed so a long reply does not hit the HTTP timeout
        if model in _ANTHROPIC_FALLBACK_MODELS:
            with client.beta.messages.stream(
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                **request,
            ) as stream:
                msg = stream.get_final_message()
        else:
            with client.messages.stream(**request) as stream:
                msg = stream.get_final_message()
    except anthropic.AuthenticationError as exc:
        raise RuntimeError(
            "Anthropic rejected the API key. Run 'setkey' to replace it."
        ) from exc
    except anthropic.PermissionDeniedError as exc:
        raise RuntimeError(
            f"This API key is not allowed to use '{model}'."
        ) from exc
    except anthropic.NotFoundError as exc:
        raise RuntimeError(f"Anthropic does not know the model '{model}'.") from exc
    except anthropic.RateLimitError as exc:
        raise RuntimeError(
            "Anthropic rate limit reached. Wait a moment and try again."
        ) from exc
    except anthropic.APIStatusError as exc:
        raise RuntimeError(
            f"Anthropic returned an error ({exc.status_code}): {exc.message}"
        ) from exc
    except anthropic.APIConnectionError as exc:
        raise RuntimeError(
            "Could not reach Anthropic. Check the network connection."
        ) from exc

    if msg.stop_reason == "refusal":
        raise RuntimeError("The model declined this request. Nothing was applied.")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError(_CUT_OFF_HINT)
    return "\n".join(blk.text for blk in msg.content if blk.type == "text")


def callModelProvider(provider: str, model: str, apiKey: str,
                      systemPrompt: str, userPrompt: str) -> str:
    """Invoke the selected LLM SDK synchronously on a background worker thread."""
    if not apiKey:
        raise RuntimeError(
            f"No API key configured for '{provider}'. Run 'setkey' in the AI Terminal first."
        )

    if provider == "openai":
        import openai
        client = openai.OpenAI(api_key=apiKey)
        # no sampling settings: reasoning models reject them
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": systemPrompt},
                {"role": "user", "content": userPrompt},
            ],
        )
        choice = resp.choices[0]
        if getattr(choice, "finish_reason", None) == "length":
            raise RuntimeError(_CUT_OFF_HINT)
        return choice.message.content or ""

    if provider == "anthropic":
        return _callAnthropic(model, apiKey, systemPrompt, userPrompt)

    if provider == "gemini":
        from google import genai
        client = genai.Client(api_key=apiKey)
        resp = client.models.generate_content(
            model=model,
            contents=f"{systemPrompt}\n\n{userPrompt}",
        )
        return resp.text or ""

    raise ValueError(f"Unknown AI provider: {provider!r}")


def _extractJsonFromReply(rawText: str) -> Any:
    """Extract a JSON array or object from plain JSON or fenced markdown."""
    text = rawText.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if m:
        text = m.group(1).strip()
    return json.loads(text)


# ---------------------------------------------------------------------------
# History-Aware Input Line & Docked Terminal Widget
# ---------------------------------------------------------------------------


class _HistoryLineEdit(QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.history: list[str] = []
        self.histIdx: int = 0

    def recordCommand(self, cmd: str) -> None:
        if cmd and (not self.history or self.history[-1] != cmd):
            self.history.append(cmd)
        self.histIdx = len(self.history)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Up and self.history:
            self.histIdx = max(0, self.histIdx - 1)
            self.setText(self.history[self.histIdx])
            return
        if event.key() == Qt.Key.Key_Down and self.history:
            self.histIdx = min(len(self.history), self.histIdx + 1)
            self.setText(
                self.history[self.histIdx] if self.histIdx < len(self.history) else ""
            )
            return
        super().keyPressEvent(event)


class AITerminalDock(QDockWidget):
    """Docked AI command terminal for schematic, symbol, layout, and revbench views."""

    HELP_TEXT = (
        "Commands:\n"
        "  help                    Show this command summary\n"
        "  read                    Display current cellview / revbench JSON\n"
        "  undo                    Revert the most recent AI edit\n"
        "  new                     Reset session conversation memory\n"
        "  setkey                  Save encrypted API key for selected provider\n"
        "  context:<lib/cell,...>  Attach read-only example schematics (or context:show / clear)\n"
        "  ref:<lib/cell/view>     Attach one cross-view reference (or ref:show / clear)\n"
        "  ai:<request>            Modify active design with schema validation\n"
        "  ops:<request>           Apply targeted add/set/replace/move/delete edits\n"
        "  plan:<request>          Guided schematic generation with local symbol pin lookup\n"
        "  layplan:<request>       Guided layout generation\n"
        "  symnew[:<note>]         Generate a symbol view from current schematic pins\n"
        "  tbnew[:<note>]          Create & open a revbench testbench for this schematic\n"
        "  tb:<request>            Update revbench simulation analyses/variables/outputs"
    )

    def __init__(self, hostWindow, keyStore: EncryptedKeyStore | None = None):
        super().__init__("AI Terminal — RevoEDA", hostWindow)
        self.hostWindow = hostWindow
        self.keyStore = keyStore or EncryptedKeyStore()
        self.undoSnapshots: list[list[dict]] = []
        self.sessionHistory: list[tuple[str, str]] = []
        self.contextSpecs: list[str] = []
        self.refSpec: str = ""
        self._activeWorker = None

        self.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea
            | Qt.DockWidgetArea.RightDockWidgetArea
        )

        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(6, 6, 6, 6)

        topBar = QHBoxLayout()
        topBar.addWidget(QLabel("Model:"))
        self.modelCombo = QComboBox()
        for label, _prov, _mod in MODEL_CATALOG:
            self.modelCombo.addItem(label)
        topBar.addWidget(self.modelCombo, 1)

        keyBtn = QPushButton("Set API Key")
        undoBtn = QPushButton("Undo AI Edit")
        helpBtn = QPushButton("Help")
        topBar.addWidget(keyBtn)
        topBar.addWidget(undoBtn)
        topBar.addWidget(helpBtn)
        lay.addLayout(topBar)

        self.outputLog = QPlainTextEdit()
        self.outputLog.setReadOnly(True)
        self.outputLog.setStyleSheet("font-family: monospace;")
        lay.addWidget(self.outputLog, 1)

        cmdRow = QHBoxLayout()
        cmdRow.addWidget(QLabel("ai>"))
        self.cmdEdit = _HistoryLineEdit()
        self.cmdEdit.setPlaceholderText(
            "Type 'help', 'read', 'symnew', 'tbnew', or 'ai:<instruction>'..."
        )
        runBtn = QPushButton("Send")
        cmdRow.addWidget(self.cmdEdit, 1)
        cmdRow.addWidget(runBtn)
        lay.addLayout(cmdRow)

        self.setWidget(body)
        self.resize(520, 260)

        keyBtn.clicked.connect(self.promptSetKey)
        undoBtn.clicked.connect(self.undoLastAiChange)
        helpBtn.clicked.connect(lambda: self.writeLine(self.HELP_TEXT))
        runBtn.clicked.connect(self._onSubmit)
        self.cmdEdit.returnPressed.connect(self._onSubmit)

        self.writeLine(
            "RevoEDA AI Terminal ready. Type 'help' for commands or 'setkey' to configure an API key."
        )

    def writeLine(self, text: str) -> None:
        self.outputLog.appendPlainText(text)

    def selectedProviderAndModel(self) -> tuple[str, str]:
        idx = max(0, self.modelCombo.currentIndex())
        _lbl, prov, mod = MODEL_CATALOG[idx]
        return prov, mod

    def _hostViewType(self) -> str:
        clsName = self.hostWindow.__class__.__name__
        if clsName == "SimMainWindow":
            return "revbench"
        if "symbol" in clsName.lower():
            return "symbol"
        if "layout" in clsName.lower():
            return "layout"
        return "schematic"

    def _hostFilePath(self) -> Path | None:
        if hasattr(self.hostWindow, "benchPath") and self.hostWindow.benchPath:
            return Path(self.hostWindow.benchPath)
        vi = getattr(self.hostWindow, "viewItem", None)
        if vi is not None and hasattr(vi, "viewPath"):
            return Path(vi.viewPath)
        return None

    def readCurrentDesignJson(self) -> list[dict]:
        if self._hostViewType() == "revbench" and hasattr(self.hostWindow, "toRevbenchJson"):
            return self.hostWindow.toRevbenchJson()
        fp = self._hostFilePath()
        if fp and fp.is_file():
            return orjson.loads(fp.read_bytes())
        vtype = self._hostViewType()
        return [sv.make_view_header(vtype), {"snapGrid": [10, 10]}]

    def applyValidatedDesign(self, candidate: list[dict]) -> tuple[bool, str]:
        vtype = self._hostViewType()
        if vtype == "revbench":
            if (
                not isinstance(candidate, list)
                or len(candidate) < 2
                or not isinstance(candidate[1], dict)
            ):
                return False, "Invalid revbench JSON array"
            self.undoSnapshots.append(self.readCurrentDesignJson())
            self.hostWindow.applyRevbenchJson(candidate)
            if self.hostWindow.benchPath:
                self.hostWindow.saveBench()
            return True, "Applied revbench testbench update."

        ok, errors = sv.validate_design_file(candidate, vtype, strict=True)
        if not ok:
            return False, "Schema validation failed:\n  " + "\n  ".join(errors)

        fp = self._hostFilePath()
        if fp is None:
            return False, "Active editor has no backing cellview file path."

        self.undoSnapshots.append(self.readCurrentDesignJson())
        fp.write_bytes(orjson.dumps(candidate))
        self._reloadHostEditor()
        return True, f"Validated & applied {vtype} update ({len(candidate) - 2} records)."

    def _hostIsReadOnly(self) -> bool:
        action = getattr(self.hostWindow, "readOnlyCellAction", None)
        return bool(action is not None and action.isChecked())

    def _flushHostEdits(self) -> bool:
        """Save what is on the canvas, so the request sees the current design
        and applying the reply cannot discard unsaved edits."""
        if self._hostViewType() == "revbench":
            return True  # read from the window itself, not from disk
        save = getattr(self.hostWindow, "saveCell", None)
        if save is None:
            return True
        try:
            save()
            return True
        except Exception as exc:
            self.writeLine(f"Save failed: {exc}")
            return False

    def _reloadHostEditor(self) -> None:
        scene = getattr(getattr(self.hostWindow, "centralW", None), "scene", None)
        if scene is not None:
            scene.clear()
            if hasattr(scene, "itemsRefSet"):
                scene.itemsRefSet.clear()
        if hasattr(self.hostWindow, "loadSchematic"):
            self.hostWindow.loadSchematic(register=False)
        elif hasattr(self.hostWindow, "loadSymbol"):
            self.hostWindow.loadSymbol()
        elif hasattr(self.hostWindow, "loadLayout"):
            self.hostWindow.loadLayout()

    def undoLastAiChange(self) -> bool:
        if not self.undoSnapshots:
            self.writeLine("Nothing to undo in AI Terminal history.")
            return False
        prev = self.undoSnapshots.pop()
        vtype = self._hostViewType()
        if vtype == "revbench":
            self.hostWindow.applyRevbenchJson(prev)
            if self.hostWindow.benchPath:
                self.hostWindow.saveBench()
        else:
            fp = self._hostFilePath()
            if fp is not None:
                fp.write_bytes(orjson.dumps(prev))
                self._reloadHostEditor()
        self.writeLine("Reverted to previous pre-AI design snapshot.")
        return True

    def promptSetKey(self) -> None:
        prov, _mod = self.selectedProviderAndModel()
        key, ok = QInputDialog.getText(
            self,
            f"Configure {prov.upper()} API Key",
            f"Enter API key for {prov} (stored in {self.keyStore.storageDescription()}):",
            QLineEdit.EchoMode.Password,
        )
        if ok and key.strip():
            self.keyStore.setKey(prov, key.strip())
            self.writeLine(
                f"Stored the API key for '{prov}' in {self.keyStore.storageDescription()}.")

    def _onSubmit(self) -> None:
        raw = self.cmdEdit.text().strip()
        if not raw:
            return
        self.cmdEdit.recordCommand(raw)
        self.cmdEdit.clear()
        self.executeCommand(raw)

    def executeCommand(self, raw: str) -> None:
        self.writeLine(f"> {raw}")
        low = raw.lower().strip()

        if low in ("help", "docs", "?"):
            self.writeLine(self.HELP_TEXT)
            return
        if low == "read":
            self.writeLine(json.dumps(self.readCurrentDesignJson(), indent=2))
            return
        if low == "undo":
            self.undoLastAiChange()
            return
        if low == "new":
            self.sessionHistory.clear()
            self.writeLine("Cleared conversation memory.")
            return
        if low == "setkey":
            self.promptSetKey()
            return
        if low == "license":
            self.writeLine("RevoEDA Native AI Terminal — MPL-2.0 (no license key required).")
            return

        if low.startswith("context:"):
            arg = raw.split(":", 1)[1].strip()
            if arg.lower() == "clear":
                self.contextSpecs.clear()
                self.writeLine("Cleared schematic context list.")
            elif arg.lower() == "show":
                self.writeLine(f"Context cells: {self.contextSpecs or '(none)'}")
            else:
                self.contextSpecs = [s.strip() for s in arg.split(",") if s.strip()]
                self.writeLine(f"Set schematic context: {self.contextSpecs}")
            return

        if low.startswith("ref:"):
            arg = raw.split(":", 1)[1].strip()
            if arg.lower() == "clear":
                self.refSpec = ""
                self.writeLine("Cleared cross-view reference.")
            elif arg.lower() == "show":
                self.writeLine(f"Reference view: {self.refSpec or '(none)'}")
            else:
                self.refSpec = arg
                self.writeLine(f"Set cross-view reference: {self.refSpec}")
            return

        if low == "symnew" or low.startswith("symnew:"):
            self._handleSymNew()
            return

        if low == "tbnew" or low.startswith("tbnew:"):
            self._handleTbNew()
            return

        for prefix in ("ai:", "ops:", "plan:", "layplan:", "tb:", "tbschematic:"):
            if low.startswith(prefix):
                mode = prefix[:-1]
                instruction = raw.split(":", 1)[1].strip()
                self._dispatchAiRequest(mode, instruction)
                return

        # Bare text defaults to ai:<request> (or tb:<request> inside SimMainWindow)
        defaultMode = "tb" if self._hostViewType() == "revbench" else "ai"
        self._dispatchAiRequest(defaultMode, raw)

    def _handleSymNew(self) -> None:
        if self._hostViewType() != "schematic":
            self.writeLine("'symnew' requires an open schematicEditor.")
            return
        fp = self._hostFilePath()
        if fp is None:
            return
        symRecords = generateSymbolRecordsFromSchematic(self.readCurrentDesignJson())
        ok, errs = sv.validate_design_file(symRecords, "symbol", strict=True)
        if not ok:
            self.writeLine("Symbol validation failed: " + "; ".join(errs))
            return
        symPath = fp.parent / "symbol.json"
        symPath.write_bytes(orjson.dumps(symRecords))
        self.writeLine(f"Generated symbol view -> {symPath}")

    def _handleTbNew(self) -> None:
        if self._hostViewType() != "schematic":
            self.writeLine("'tbnew' requires an open schematicEditor.")
            return
        simWin = revsim.startRevoedasim(self.hostWindow)
        self.writeLine(f"Opened revbench testbench -> {simWin.benchPath}")

    def _resolveReferencedSymbolsEvidence(self, prompt: str) -> str:
        libDict = getattr(self.hostWindow, "libraryDict", {}) or {}
        if not libDict:
            return ""
        foundEvidence: list[str] = []
        for m in re.finditer(r"\b([A-Za-z0-9_]+)/([A-Za-z0-9_]+)\b", prompt):
            libName, cellName = m.group(1), m.group(2)
            libDir = libDict.get(libName)
            if libDir is None:
                continue
            symPath = libDir / cellName / "symbol.json"
            manifest = recordsNetlist.load_symbol_manifest(symPath)
            if manifest is not None:
                foundEvidence.append(
                    f"- {libName}/{cellName}/symbol: pins={manifest.pins}, "
                    f"labels={list(manifest.labelDefs.keys())}"
                )
        return "\n".join(foundEvidence)

    def _loadCrossRefJson(self) -> str:
        if not self.refSpec:
            return ""
        parts = [p.strip() for p in self.refSpec.split("/") if p.strip()]
        libDict = getattr(self.hostWindow, "libraryDict", {}) or {}
        if len(parts) >= 3 and parts[0] in libDict:
            refPath = libDict[parts[0]] / parts[1] / f"{parts[2]}.json"
            if refPath.is_file():
                return refPath.read_text(encoding="utf-8", errors="replace")[:8000]
        return ""

    def _dispatchAiRequest(self, mode: str, instruction: str) -> None:
        if self._activeWorker is not None:
            self.writeLine(
                "Still working on the previous request. Wait for it to finish."
            )
            return
        prov, mod = self.selectedProviderAndModel()
        apiKey = self.keyStore.getKey(prov)
        if not apiKey:
            self.writeLine(
                f"Missing API key for '{prov}'. Click 'Set API Key' or type 'setkey'."
            )
            return
        if self._hostIsReadOnly():
            self.writeLine("This view is read-only. Make it editable to use AI edits.")
            return
        if not self._flushHostEdits():
            self.writeLine(
                "Could not save the current edits, so the request was not sent."
            )
            return

        currentDesign = self.readCurrentDesignJson()
        vtype = self._hostViewType()
        symEvidence = self._resolveReferencedSymbolsEvidence(instruction)
        refJson = self._loadCrossRefJson()

        if mode == "ops":
            sysPrompt = (
                "You are an IC CAD design assistant for RevoEDA. "
                "Return ONLY a valid JSON array of targeted operation dicts, each having "
                "'op' in ['add','set','replace','move','delete'] (e.g. "
                "[{\"op\":\"set\",\"match\":{\"nam\":\"R1\"},\"fields\":{\"ld\":{\"@R\":[\"2k\",1]}}}]). "
                "Do not wrap with commentary."
            )
        else:
            sysPrompt = (
                f"You are an IC CAD design assistant for RevoEDA editing a '{vtype}' JSON array. "
                "Preserve element [0] (viewType header) and element [1] (grid/settings) structure, "
                "and return ONLY the complete valid JSON array with no prose outside JSON."
            )

        recentTurns = "\n".join(
            f"User: {u}\nAssistant summary: {a}" for u, a in self.sessionHistory[-4:]
        )
        userPromptParts = [
            f"Mode: {mode}",
            f"Current {vtype} JSON:\n{json.dumps(currentDesign)}",
        ]
        if symEvidence:
            userPromptParts.append(f"Resolved library symbols:\n{symEvidence}")
        if refJson:
            userPromptParts.append(f"Reference view ({self.refSpec}):\n{refJson}")
        if recentTurns:
            userPromptParts.append(f"Recent session context:\n{recentTurns}")
        userPromptParts.append(f"Instruction: {instruction}")
        userPrompt = "\n\n".join(userPromptParts)

        self.writeLine(f"[{prov}:{mod}] Processing '{mode}' request...")
        worker = startThread(callModelProvider, prov, mod, apiKey, sysPrompt, userPrompt)

        def _onResult(replyText: str) -> None:
            self._activeWorker = None
            try:
                parsed = _extractJsonFromReply(replyText)
                if mode == "ops" or (
                    isinstance(parsed, list)
                    and parsed
                    and isinstance(parsed[0], dict)
                    and "op" in parsed[0]
                ):
                    candidate = applyTargetedOps(currentDesign, parsed)
                else:
                    candidate = parsed
                ok, msg = self.applyValidatedDesign(candidate)
                self.writeLine(msg)
                if ok:
                    self.sessionHistory.append((instruction, msg))
            except Exception as exc:
                self.writeLine(f"AI response rejected: {exc}")

        def _onError(errTuple) -> None:
            self._activeWorker = None
            self.writeLine(f"AI provider error: {errTuple[1]}")

        worker.signals.result.connect(_onResult)
        worker.signals.error.connect(_onError)
        self._activeWorker = worker
        from PySide6.QtCore import QThreadPool
        QThreadPool.globalInstance().start(worker)


# ---------------------------------------------------------------------------
# Menu Callback
# ---------------------------------------------------------------------------


def toggleAITerminal(editorWindow) -> AITerminalDock:
    """Show or hide the docked ``AITerminalDock`` inside ``editorWindow``."""
    dock = getattr(editorWindow, "_aiTerminalDock", None)
    if dock is None:
        dock = AITerminalDock(editorWindow)
        editorWindow.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        editorWindow._aiTerminalDock = dock
        dock.show()
        return dock

    dock.setVisible(not dock.isVisible())
    if dock.isVisible():
        dock.cmdEdit.setFocus()
    return dock
