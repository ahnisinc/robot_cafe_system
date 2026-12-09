"""음성 주문: Whisper 로 텍스트 변환, 텍스트에서 메뉴 하나 찾기."""

import io

from openai import OpenAI

from backend.config import OPENAI_API_KEY

MENU_WORDS = {
    "americano": ("아메리카노", "americano"),
    "latte": ("라떼", "라테", "latte"),
    "cappuccino": ("카푸치노", "카프치노", "cappuccino"),
}


class STTUnavailable(Exception):
    pass


def match_menu(text):
    """메뉴 단어가 정확히 한 메뉴만 나오면 그 ID, 아니면 None."""

    normalized = text.lower().replace(" ", "")
    found = [menu for menu, words in MENU_WORDS.items() if any(w in normalized for w in words)]

    return found[0] if len(found) == 1 else None


def transcribe(audio, filename, content_type):

    if not OPENAI_API_KEY:
        raise STTUnavailable("OPENAI_API_KEY 가 없습니다 (.env 확인)")

    try:
        client = OpenAI(api_key=OPENAI_API_KEY)
        result = client.audio.transcriptions.create(
            model="whisper-1",
            file=(filename, io.BytesIO(audio), content_type),
            language="ko",
        )
    except Exception as exc:
        raise STTUnavailable(f"음성 인식 실패: {exc}") from exc

    return result.text.strip()
