
from flask import Flask, jsonify
from flask_cors import CORS

from backend.common.config import config
from backend.common.database import (
    init_database,
    check_database
)


def create_app():

    app = Flask(__name__)

    app.config["SECRET_KEY"] = config.SECRET_KEY

    CORS(app)

    # =========================================================
    # ПОДКЛЮЧЕНИЕ POSTGRESQL
    # =========================================================

    try:

        init_database()
        check_database()

        app.config["DATABASE_STATUS"] = "connected"

        print("PostgreSQL: подключение успешно")

    except Exception as error:

        app.config["DATABASE_STATUS"] = "error"

        print(
            "Ошибка подключения к PostgreSQL:",
            str(error)
        )

    # =========================================================
    # HEALTH CHECK
    # =========================================================

    @app.route("/api/health", methods=["GET"])
    def health():

        return jsonify({
            "status": "ok",
            "service": "sdo_user_api",
            "database": app.config["DATABASE_STATUS"]
        }), 200

    # =========================================================
    # РЕГИСТРАЦИЯ МАРШРУТОВ
    # =========================================================

    from backend.user_api.routes import user_api

    app.register_blueprint(user_api)

    return app


app = create_app()


if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=config.DEBUG,
        use_reloader=False
    )