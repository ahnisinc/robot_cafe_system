from flask import Blueprint, jsonify, request

from backend.services.order_service import create_order
from backend.services.voice_order import STTUnavailable, match_menu, transcribe
from backend.database.db import get_order, get_process_status, get_queue_position
from backend.rosbridge.connection import get_dispatcher, get_rosbridge_client

api = Blueprint("api", __name__, url_prefix="/api")


@api.get("/health")
def health():
    return jsonify({"status": "ok"})


@api.post("/orders")
def create_new_order():
    data = request.get_json(silent=True) or {}

    recipe_id = data.get("recipe_id")

    if not recipe_id:
        return jsonify({"error": "recipe_id is required"}), 400

    try:
        order = _place_order(recipe_id)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(order), 201


@api.post("/voice-order")
def voice_order():
    audio = request.files.get("audio")

    if audio is None:
        return jsonify({"error": "음성 파일이 없습니다"}), 400

    try:
        text = transcribe(
            audio.read(), audio.filename or "voice.webm", audio.mimetype or "audio/webm"
        )

    except STTUnavailable as exc:
        return jsonify({"error": str(exc)}), 503

    recipe_id = match_menu(text)

    if recipe_id is None:
        return jsonify({"error": f"메뉴를 못 알아들었어요: '{text}'", "text": text}), 400

    order = _place_order(recipe_id)
    order["text"] = text

    return jsonify(order), 201


def _place_order(recipe_id):
    order = create_order(recipe_id)

    get_dispatcher().kick()

    order = get_order(order["order_id"])
    order["queue_position"] = get_queue_position(order["order_id"])

    return order


@api.get("/orders/<order_id>")
def order_status(order_id):
    order = get_order(order_id)

    if not order:
        return jsonify({"error": "Order not found"}), 404

    return jsonify(order)


@api.get("/coffee-progress")
def coffee_progress():
    return jsonify(get_process_status())


CONTROL_COMMANDS = ("pause", "resume", "force_stop", "start")


@api.post("/control/<command>")
def control(command):

    if command not in CONTROL_COMMANDS:
        return jsonify({"error": f"unknown command: {command}"}), 404

    try:
        result = get_rosbridge_client().call_service(
            f"/coffee_process/{command}", {}, "std_srvs/srv/Trigger"
        )
    except Exception as exc:
        return jsonify({"error": f"rosbridge unavailable: {exc}"}), 503

    return jsonify(
        {"success": bool(result.get("success")), "message": result.get("message", "")}
    )
