"""WSGI entry point for gunicorn/Railway: `gunicorn wsgi:app`."""

from hermes.web import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
