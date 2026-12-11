import io

import pytest

import backend.database.db as db
import backend.routes.api as api_module
import backend.services.voice_order as voice_order
from backend.app import create_app
from backend.services.voice_order import STTUnavailable, match_menu


class FakeDispatcher:

    def __init__(self):
        self.kicks = 0

    def kick(self):
        self.kicks += 1


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "t.db")
    app, _ = create_app()
    return app.test_client()


@pytest.fixture
def dispatcher(monkeypatch):
    fake = FakeDispatcher()
    monkeypatch.setattr(api_module, "get_dispatcher", lambda: fake)
    return fake


def post_audio(client, data=b"fake"):
    return client.post(
        "/api/voice-order",
        data={"audio": (io.BytesIO(data), "voice.webm")},
        content_type="multipart/form-data",
    )


def test_match_menu_single():
    assert match_menu("아메리카노 한 잔 주세요") == "americano"
    assert match_menu("라테 주세요") == "latte"
    assert match_menu("Cappuccino please") == "cappuccino"
    assert match_menu("아이스 아메리카노") == "americano"


def test_match_menu_none_or_many():
    assert match_menu("안녕하세요") is None
    assert match_menu("") is None
    assert match_menu("라떼랑 아메리카노") is None


def test_voice_order_creates_order(client, dispatcher, monkeypatch):
    monkeypatch.setattr(api_module, "transcribe", lambda *a: "아메리카노 한 잔 주세요")
    response = post_audio(client)
    assert response.status_code == 201
    assert response.json["recipe_id"] == "americano"
    assert response.json["text"] == "아메리카노 한 잔 주세요"
    assert response.json["queue_position"] == 1
    assert dispatcher.kicks == 1


def test_voice_order_unknown_menu_400(client, dispatcher, monkeypatch):
    monkeypatch.setattr(api_module, "transcribe", lambda *a: "물 주세요")
    response = post_audio(client)
    assert response.status_code == 400
    assert "못 알아들었어요" in response.json["error"]
    assert db.get_next_queued_order() is None
    assert dispatcher.kicks == 0


def test_voice_order_empty_text_400(client, dispatcher, monkeypatch):
    monkeypatch.setattr(api_module, "transcribe", lambda *a: "")
    assert post_audio(client).status_code == 400


def test_voice_order_missing_audio_400(client, dispatcher):
    assert client.post("/api/voice-order").status_code == 400


def test_voice_order_stt_unavailable_503(client, dispatcher, monkeypatch):
    def fail(*a):
        raise STTUnavailable("OPENAI_API_KEY 가 없습니다")

    monkeypatch.setattr(api_module, "transcribe", fail)
    response = post_audio(client)
    assert response.status_code == 503
    assert db.get_next_queued_order() is None


def test_transcribe_without_key_raises(monkeypatch):
    monkeypatch.setattr(voice_order, "OPENAI_API_KEY", "")
    with pytest.raises(STTUnavailable, match="OPENAI_API_KEY"):
        voice_order.transcribe(b"x", "voice.webm", "audio/webm")


def test_transcribe_wraps_api_errors(monkeypatch):
    class Boom:
        def __init__(self, **kwargs):
            raise RuntimeError("connection refused")

    monkeypatch.setattr(voice_order, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(voice_order, "OpenAI", Boom)
    with pytest.raises(STTUnavailable, match="음성 인식 실패"):
        voice_order.transcribe(b"x", "voice.webm", "audio/webm")


def test_transcribe_hides_error_details_and_sets_timeout(monkeypatch):
    seen = {}

    class Unauthorized:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            raise RuntimeError("Incorrect API key provided: sk-abc***wxyz")

    monkeypatch.setattr(voice_order, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(voice_order, "OpenAI", Unauthorized)
    with pytest.raises(STTUnavailable) as info:
        voice_order.transcribe(b"x", "voice.webm", "audio/webm")
    assert "sk-" not in str(info.value)
    assert seen["timeout"] == 20 and seen["max_retries"] == 1
