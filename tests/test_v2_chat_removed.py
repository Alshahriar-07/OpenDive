"""v2.0: the standalone Chat view is removed; voice transcript history remains."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "opendive" / "desktop" / "web"


def test_index_has_no_chat_view_or_nav():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'id="view-chat"' not in html
    assert 'data-view="chat"' not in html
    assert 'id="navChat"' not in html
    assert 'id="chatInput"' not in html
    assert 'id="i-chat"' not in html
    # Live view is the default and active
    assert '<section class="view active" id="view-assistant">' in html
    assert 'class="nav-item active" data-view="assistant"' in html


def test_app_js_has_no_chat_view_logic():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    for gone in ("renderChat", "chatSend", "chatInput", "chatSuggest", "#chatClearBtn", "S.chatDraft"):
        assert gone not in js, gone
    assert "view: 'assistant'" in js


def test_voice_transcript_logic_kept():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert "function appendLiveTranscript" in js
    assert "case 'transcript':" in js
    # history store used by the voice assistant stays on the server
    server = (ROOT / "src" / "opendive" / "desktop" / "server.py").read_text(encoding="utf-8")
    assert "Route(\"/api/chat\", self.api_chat" in server
    assert "api_chat_send" not in server
    assert "api_chat_clear" not in server
    assert (ROOT / "src" / "opendive" / "desktop" / "chat.py").exists()


def test_chat_css_removed_and_new_ui_styles_present():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    assert ".chat-wrap" not in css and ".chat-composer" not in css
    assert ".setup-banner" in css and ".draft-card" in css and ".legal-text" in css


def test_legal_documents_present_and_truthful():
    from opendive.desktop.legal import LEGAL

    privacy = LEGAL["privacy"].lower()
    terms = LEGAL["terms"].lower()
    # Real behavior must be described, never "never transmitted".
    assert "never transmitted" not in privacy and "never sent" not in privacy
    for word in ("gemini", "microphone", "wake word", "screen", "dpapi", "%appdata%", "uac", "approval"):
        assert word in privacy, word
    assert "gemini" in terms and "gpl-3.0" in terms
