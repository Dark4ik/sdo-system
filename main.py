
from backend.user_api.app import app


if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=app.config.get("DEBUG", False),
        use_reloader=False
    )
