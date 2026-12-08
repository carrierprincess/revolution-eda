# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""AI terminal: provider replies, request guards and key storage."""

import os
import sys
import types

import orjson
import pytest
from PySide6.QtWidgets import QMainWindow

from revoedaEditor.features import ai_terminal
from revoedaEditor.fileio import schemaValidation as sv


class _FakeStream:
    def __init__(self, message):
        self._message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self._message


def _installFakeAnthropic(monkeypatch, stopReason, text="[]", raises=None):
    calls = []

    def makeStream(kind):
        def stream(**kwargs):
            calls.append((kind, kwargs))
            if raises is not None:
                raise raises
            block = types.SimpleNamespace(type="text", text=text)
            thinking = types.SimpleNamespace(type="thinking", thinking="")
            return _FakeStream(types.SimpleNamespace(
                stop_reason=stopReason, content=[thinking, block]))
        return stream

    fake = types.ModuleType("anthropic")

    class APIStatusError(Exception):
        status_code = 500
        message = "boom"

    for name in ("AuthenticationError", "PermissionDeniedError", "NotFoundError",
                 "RateLimitError"):
        setattr(fake, name, type(name, (APIStatusError,), {}))
    fake.APIStatusError = APIStatusError
    fake.APIConnectionError = type("APIConnectionError", (Exception,), {})
    fake.Anthropic = lambda api_key=None: types.SimpleNamespace(
        messages=types.SimpleNamespace(stream=makeStream("plain")),
        beta=types.SimpleNamespace(
            messages=types.SimpleNamespace(stream=makeStream("beta"))),
    )
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    return fake, calls


def test_anthropic_reply_text_and_fallback_routing(monkeypatch):
    _fake, calls = _installFakeAnthropic(monkeypatch, "end_turn", text='[{"op":"add"}]')
    reply = ai_terminal.callModelProvider(
        "anthropic", "claude-opus-5-5", "key", "sys", "user")
    assert reply == '[{"op":"add"}]'
    kind, kwargs = calls[-1]
    assert kind == "beta" and kwargs["fallbacks"] == "default"
    assert kwargs["max_tokens"] == 64000

    ai_terminal.callModelProvider("anthropic", "claude-haiku-5-5", "key", "sys", "user")
    kind, kwargs = calls[-1]
    assert kind == "plain" and "fallbacks" not in kwargs


@pytest.mark.parametrize("stopReason, expected", [
    ("max_tokens", "cut off"),
    ("refusal", "declined"),
])
def test_anthropic_cut_off_and_refusal_are_reported(monkeypatch, stopReason, expected):
    _installFakeAnthropic(monkeypatch, stopReason, text='[{"partial"')
    with pytest.raises(RuntimeError, match=expected):
        ai_terminal.callModelProvider(
            "anthropic", "claude-sonnet-5-5", "key", "sys", "user")


def test_anthropic_bad_key_gets_a_plain_message(monkeypatch):
    fake, _calls = _installFakeAnthropic(monkeypatch, "end_turn")

    def rejected(**kwargs):
        raise fake.AuthenticationError()

    fake.Anthropic = lambda api_key=None: types.SimpleNamespace(
        messages=types.SimpleNamespace(stream=rejected),
        beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=rejected)),
    )
    with pytest.raises(RuntimeError, match="rejected the API key"):
        ai_terminal.callModelProvider(
            "anthropic", "claude-opus-5-5", "key", "sys", "user")


def test_openai_sends_no_sampling_settings_and_reports_cut_off(monkeypatch):
    seen = {}

    def create(**kwargs):
        seen.update(kwargs)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(
            finish_reason="length",
            message=types.SimpleNamespace(content="[{"))])

    fake = types.ModuleType("openai")
    fake.OpenAI = lambda api_key=None: types.SimpleNamespace(
        chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    monkeypatch.setitem(sys.modules, "openai", fake)
    with pytest.raises(RuntimeError, match="cut off"):
        ai_terminal.callModelProvider("openai", "o4-mini", "key", "sys", "user")
    assert "temperature" not in seen


def test_catalog_lists_current_claude_models():
    models = {model for _label, provider, model in ai_terminal.MODEL_CATALOG
              if provider == "anthropic"}
    assert models == {"claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"}


class _FakeKeyring:
    def __init__(self):
        self.store = {}

    def set_password(self, service, name, value):
        self.store[(service, name)] = value

    def get_password(self, service, name):
        return self.store.get((service, name))


def test_keys_prefer_the_keyring_and_move_out_of_the_file(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    fileOnly = ai_terminal.EncryptedKeyStore(tmp_path)
    fileOnly.setKey("anthropic", "sk-old-file-key")
    assert fileOnly.vaultPath.is_file()
    if os.name == "posix":  # permission bits mean nothing on Windows
        assert (fileOnly.vaultPath.stat().st_mode & 0o077) == 0

    ring = _FakeKeyring()
    store = ai_terminal.EncryptedKeyStore(tmp_path, useKeyring=True)
    monkeypatch.setattr(store, "_keyring", lambda: ring)
    # a key saved before the keyring existed is moved into it on first use
    assert store.getKey("anthropic") == "sk-old-file-key"
    assert ring.store[("revoeda-ai", "anthropic")] == "sk-old-file-key"
    assert not store.vaultPath.exists()

    store.setKey("openai", "sk-new")
    assert ring.store[("revoeda-ai", "openai")] == "sk-new"
    assert not store.vaultPath.exists()
    assert "keyring" in store.storageDescription()


def _makeDock(qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    cellDir = tmp_path / "libA" / "amp"
    cellDir.mkdir(parents=True)
    schPath = cellDir / "schematic.json"
    schPath.write_bytes(orjson.dumps([
        sv.make_view_header("schematic"), {"snapGrid": [10, 10]},
        {"type": "scp", "pn": "vin", "pd": "Input", "pt": "Signal", "st": [0, 0]},
    ]))
    host = QMainWindow()
    host.viewItem = types.SimpleNamespace(viewPath=schPath, viewName="schematic")
    host.libName, host.cellName = "libA", "amp"
    host.libraryDict = {"libA": tmp_path / "libA"}
    qtbot.addWidget(host)
    dock = ai_terminal.AITerminalDock(
        host, keyStore=ai_terminal.EncryptedKeyStore(tmp_path / "vault"))
    for idx, (_label, provider, _model) in enumerate(ai_terminal.MODEL_CATALOG):
        if provider == "anthropic":
            dock.modelCombo.setCurrentIndex(idx)
            break
    started = []
    monkeypatch.setattr(ai_terminal, "startThread", lambda *a, **k: types.SimpleNamespace(
        signals=types.SimpleNamespace(
            result=types.SimpleNamespace(connect=lambda f: None),
            error=types.SimpleNamespace(connect=lambda f: None))))
    from PySide6.QtCore import QThreadPool
    monkeypatch.setattr(QThreadPool.globalInstance().__class__, "start",
                        lambda self, worker, *a: started.append(worker))
    return host, dock, started


def test_request_saves_the_canvas_first_and_refuses_to_overlap(qtbot, tmp_path, monkeypatch):
    host, dock, started = _makeDock(qtbot, tmp_path, monkeypatch)
    saves = []
    host.saveCell = lambda: saves.append(1)

    dock._dispatchAiRequest("ops", "move vin")
    assert saves == [1] and len(started) == 1

    dock._dispatchAiRequest("ops", "move vin again")
    assert len(started) == 1, "a second request must not start while one is running"
    assert "Still working" in dock.outputLog.toPlainText()


def test_request_is_not_sent_when_saving_fails_or_view_is_read_only(qtbot, tmp_path, monkeypatch):
    host, dock, started = _makeDock(qtbot, tmp_path, monkeypatch)

    def failingSave():
        raise OSError("disk full")

    host.saveCell = failingSave
    dock._dispatchAiRequest("ops", "move vin")
    assert started == []

    host.saveCell = lambda: None
    host.readOnlyCellAction = types.SimpleNamespace(isChecked=lambda: True)
    dock._dispatchAiRequest("ops", "move vin")
    assert started == []
    assert "read-only" in dock.outputLog.toPlainText()
