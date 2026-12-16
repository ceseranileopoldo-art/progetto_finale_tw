import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    debug_attivo = os.environ.get("FLASK_DEBUG", "1").lower() in {"1", "true", "yes"}
    app.run(debug=debug_attivo)
