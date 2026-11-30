"""Ponto de entrada WSGI (ex.: gunicorn wsgi:app ou waitress-serve wsgi:app)."""
from rm_app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
