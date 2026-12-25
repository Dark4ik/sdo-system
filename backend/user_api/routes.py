
from flask import Blueprint, jsonify, request


user_api = Blueprint(
    "user_api",
    __name__
)


@user_api.route("/api/chat", methods=["POST"])
def chat():

    data = request.get_json(silent=True) or {}

    question = data.get("question", "").strip()

    if not question:

        return jsonify({
            "error": "Необходимо передать вопрос"
        }), 400

    return jsonify({
        "status": "received",
        "message": "API получило вопрос",
        "question": question
    }), 200


@user_api.route("/api/feedback", methods=["POST"])
def feedback():

    data = request.get_json(silent=True) or {}

    message_id = data.get("message_id")
    rating = data.get("rating")

    allowed_ratings = [
        "yes",
        "partial",
        "no"
    ]

    if not message_id or rating not in allowed_ratings:

        return jsonify({
            "error": "Некорректные данные оценки"
        }), 400

    return jsonify({
        "status": "received",
        "message": "Оценка получена"
    }), 200
