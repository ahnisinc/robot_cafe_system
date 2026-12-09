# 음성 주문 (STT) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 키오스크의 `🎤 음성 주문` 버튼으로 5초 녹음 → Whisper 로 텍스트 → 메뉴 하나를 찾아 기존 주문 큐에 넣는다.

**Architecture:** 브라우저 MediaRecorder 로 녹음해 `POST /api/voice-order` 로 보낸다. 백엔드는 `backend/services/voice_order.py` 에서 Whisper 호출과 메뉴 매칭을 하고, 주문 생성은 `/api/orders` 와 같은 함수를 쓴다.

**Tech Stack:** Flask, OpenAI Python SDK 2.x (`client.audio.transcriptions.create`), python-dotenv, 브라우저 MediaRecorder, pytest

**Spec:** `docs/superpowers/specs/2026-12-09-voice-order-design.md`

## Global Constraints

- Whisper: `model="whisper-1"`, `language="ko"`, 파일은 `(filename, bytes, content_type)` 튜플로 넘긴다.
- 녹음 길이 5초.
- `OPENAI_API_KEY` 는 저장소 루트 `.env` (이미 gitignore) 또는 환경변수. 키를 코드·로그·응답에 넣지 않는다.
- 메뉴 ID 는 `backend/services/order_service.py` 의 `RECIPE_NAMES` 키(`americano`, `latte`, `cappuccino`)만.
- 키오스크는 로봇 옆 PC 에서 `http://localhost:5000` 으로 연다 (브라우저 마이크는 localhost/https 에서만 허용). 외부 공개·인증 추가 없음.
- 새 의존성: `openai`, `python-dotenv` (둘 다 이 PC 에 설치돼 있음, requirements 파일에만 추가).

## Review Focus

- 마이크 권한 거부나 IP 로 접속해 마이크가 막힌 경우 → 화면에 "마이크를 쓸 수 없습니다" 를 보이고 버튼이 다시 눌린다. (Task 2 수동 확인)
- 녹음 중 버튼을 다시 누름 → 녹음이 겹치지 않는다 (녹음·인식 중 버튼 비활성). (Task 2 수동 확인)
- 조용해서 Whisper 가 빈 문장을 돌려줌 → 주문 없이 400 "메뉴를 못 알아들었어요". (Task 1 `test_voice_order_empty_text_400`)
- 인터넷·API 오류 → 500 이 아니라 503 과 안내 문구, 주문 없음. (Task 1 `test_transcribe_wraps_api_errors`)
- 한 문장에 메뉴 둘 ("라떼랑 아메리카노") → 주문하지 않음. (Task 1 `test_match_menu_none_or_many`)

---

### Task 1: 백엔드 음성 주문 경로

**Files:**
- Create: `backend/services/voice_order.py`
- Modify: `backend/routes/api.py` (`create_new_order` 의 주문 생성·응답 부분을 함수로 빼고 새 경로 추가)
- Modify: `backend/config.py` (`.env` 로드, `OPENAI_API_KEY`)
- Modify: `backend/requirements.txt`, `requirements.txt` (`openai`, `python-dotenv` 추가)
- Test: `tests/test_voice_order.py`

**Interfaces:**
- Produces:
  - `backend.config.OPENAI_API_KEY: str` (없으면 `""`). `load_dotenv(BASE_DIR / ".env")` 를 모듈 맨 위에서 호출.
  - `voice_order.MENU_WORDS = {"americano": ("아메리카노", "americano"), "latte": ("라떼", "라테", "latte"), "cappuccino": ("카푸치노", "카프치노", "cappuccino")}`
  - `voice_order.match_menu(text: str) -> str | None` — 소문자·공백 제거 후 단어가 들어 있는 메뉴가 **정확히 하나**면 그 ID, 아니면 None.
  - `class voice_order.STTUnavailable(Exception)`
  - `voice_order.transcribe(audio: bytes, filename: str, content_type: str) -> str` — 키가 없으면 `STTUnavailable("OPENAI_API_KEY 가 없습니다 (.env 확인)")`. OpenAI 호출에서 나는 모든 예외는 `STTUnavailable(f"음성 인식 실패: {exc}")` 로 감싼다. 결과 `.text.strip()`.
  - `POST /api/voice-order` (multipart 필드 `audio`):
    - 파일 없음 → 400 `{"error": "음성 파일이 없습니다"}`
    - `STTUnavailable` → 503 `{"error": str(exc)}`
    - 메뉴 없음/여럿 → 400 `{"error": f"메뉴를 못 알아들었어요: '{text}'", "text": text}`
    - 성공 → 201, `/api/orders` 와 같은 주문 dict + `queue_position` + `"text": text`
  - `api.py` 안 `_place_order(recipe_id) -> dict` — `create_order` → `get_dispatcher().kick()` → `get_order` + `queue_position` 을 붙여 돌려줌. `create_new_order` 와 `voice_order` 경로가 같이 쓴다. 경로에서는 `transcribe` 를 모듈 이름으로 import 해 테스트가 `api_module.transcribe` 를 바꿀 수 있게 한다.

- [ ] **Step 1: Write the failing tests** — `tests/test_voice_order.py`. 이 파일에 픽스처 둘을 둔다: `client` (`tests/test_api.py` 와 같음: 임시 DB 로 `create_app()` 의 test client), `dispatcher` (`kicks` 를 세는 `FakeDispatcher` 를 만들어 `api_module.get_dispatcher` 를 그것을 돌려주게 바꾸고 반환).

```python
import io
import pytest

import backend.database.db as db
import backend.routes.api as api_module
import backend.services.voice_order as voice_order
from backend.services.voice_order import STTUnavailable, match_menu


def test_match_menu_single():
    assert match_menu("아메리카노 한 잔 주세요") == "americano"
    assert match_menu("라테 주세요") == "latte"
    assert match_menu("Cappuccino please") == "cappuccino"
    assert match_menu("아이스 아메리카노") == "americano"


def test_match_menu_none_or_many():
    assert match_menu("안녕하세요") is None
    assert match_menu("") is None
    assert match_menu("라떼랑 아메리카노") is None


def post_audio(client, data=b"fake"):
    return client.post("/api/voice-order", data={"audio": (io.BytesIO(data), "voice.webm")},
                       content_type="multipart/form-data")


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
```

`voice_order.py` 는 `from openai import OpenAI` 와 `from backend.config import OPENAI_API_KEY` 를 모듈 이름으로 둬서 위 테스트가 바꿀 수 있게 한다. 클라이언트 생성(`OpenAI(api_key=...)`)도 `try` 안에 넣는다.

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_voice_order.py -q`
Expected: FAIL (`ModuleNotFoundError: backend.services.voice_order`)

- [ ] **Step 3: Implement** `config.py` 변경, `voice_order.py` (위 Interfaces), `api.py` 의 `_place_order` 와 `@api.post("/voice-order")`. 업로드 파일은 `request.files.get("audio")`, 내용 `file.read()`, 이름 `file.filename or "voice.webm"`, 형식 `file.mimetype or "audio/webm"`. requirements 두 파일에 `openai`, `python-dotenv` 추가.

- [ ] **Step 4: Run all tests**

Run: `python3 -m pytest tests -q`
Expected: 전부 PASS (기존 `test_order_returns_queue_position_and_kicks` 포함)

- [ ] **Step 5: Commit**

```bash
git add backend tests/test_voice_order.py requirements.txt
git commit -m "feat(backend): POST /api/voice-order transcribes with Whisper and queues the matched menu"
```

---

### Task 2: 키오스크 음성 주문 버튼

**Files:**
- Modify: `frontend/index.html` (메뉴 `<section class="menu">` 끝에 버튼과 결과 줄)
- Modify: `frontend/js/kiosk.js` (주문 표시를 함수로 빼고 `voiceOrder` 추가)
- Modify: `frontend/css/kiosk.css` (버튼·결과 줄 스타일, 기존 `.menu-item` 과 어울리게)
- Modify: `README.md` (Simulation 절에 음성 주문 한 단락: `.env` 에 `OPENAI_API_KEY`, localhost 에서 열기)

**Interfaces:**
- Consumes: Task 1 의 `POST /api/voice-order` 응답 형식.
- Produces (같은 파일 안에서만 씀):
  - `index.html`: `<button id="btn-voice" class="menu-item voice">🎤 음성 주문</button>`, `<div id="voice-text"></div>`
  - `kiosk.js`: `showOrder(data)` — 지금 `orderCoffee` 안에 있는 `myOrderId`, `#order-id`, `#order-name`, `#order-status` 갱신을 옮긴 것. `orderCoffee` 와 `voiceOrder` 가 같이 쓴다.
  - `kiosk.js`: `async function voiceOrder()` — `#btn-voice` 클릭에 연결.

- [ ] **Step 1: Implement `voiceOrder()`**

동작 순서와 화면 문구(`#voice-text` 에 표시. `#process-message` 는 소켓이 1초마다 덮어쓰므로 쓰지 않는다):
1. 버튼 비활성 → `navigator.mediaDevices.getUserMedia({audio: true})`. 실패하면 "마이크를 쓸 수 없습니다 (http://localhost:5000 에서 열었는지 확인)" 후 버튼 활성, 끝.
2. "듣는 중… (5초)" — `MediaRecorder` 로 5000 ms 녹음 후 `stop()`, 스트림 트랙 모두 `stop()`.
3. "인식 중…" — `FormData` 에 `audio` 필드로 `Blob` 을 `voice.webm` 이름으로 담아 `POST /api/voice-order`.
4. 응답이 ok 면 "인식: {text}" + `showOrder(data)`. 아니면 `data.error` (없으면 "음성 주문 실패"). 네트워크 오류는 "서버 연결 오류".
5. 어떤 경우든 마지막에 버튼 활성.

- [ ] **Step 2: Verify the endpoint wiring without a microphone**

Run (백엔드만 띄움, ROS 없어도 됨): `./scripts/start_backend.sh` 를 백그라운드로 띄운 뒤
`curl -s -F "audio=@/dev/null;filename=voice.webm" localhost:5000/api/voice-order`
Expected: `.env` 에 키가 없으면 503 과 `OPENAI_API_KEY` 안내, 있으면 400 (빈 오디오) — 둘 다 500 이 아니어야 함.

- [ ] **Step 3: Manual check in the browser (사람)**

로봇 옆 PC 의 Chrome 에서 `http://localhost:5000` → `🎤 음성 주문` → "아메리카노 주세요".
Expected: "듣는 중…" → "인식 중…" → "인식: 아메리카노 주세요" 와 주문 번호. 녹음 중 버튼이 눌리지 않음. 마이크 권한을 거부하면 안내 문구가 뜨고 버튼이 다시 눌림.

- [ ] **Step 4: Run tests and commit**

Run: `python3 -m pytest tests -q` → 전부 PASS

```bash
git add frontend README.md
git commit -m "feat(kiosk): voice order button records 5 s and shows the recognized text"
```
