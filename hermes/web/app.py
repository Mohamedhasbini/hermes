"""Password-gated web dashboard for Hermes: chat, skills browser, memory
search, and session history, all backed by the same AgentLoop as the CLI.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import asdict

from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for

from hermes.config import load_config
from hermes.providers.registry import get_provider

from .state import AppState

LOGIN_ATTEMPT_LIMIT = 5
LOGIN_ATTEMPT_WINDOW_SECONDS = 300

# IP -> (fail_count, window_started_at). In-memory, single-process only --
# good enough to slow down casual brute-forcing of a personal instance, not
# a substitute for real rate limiting infrastructure.
_login_attempts: dict[str, tuple[int, float]] = {}


def _client_ip() -> str:
    return request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()


def _is_locked_out(ip: str) -> bool:
    count, started = _login_attempts.get(ip, (0, 0.0))
    if time.time() - started > LOGIN_ATTEMPT_WINDOW_SECONDS:
        return False
    return count >= LOGIN_ATTEMPT_LIMIT


def _record_failed_login(ip: str) -> None:
    count, started = _login_attempts.get(ip, (0, time.time()))
    if time.time() - started > LOGIN_ATTEMPT_WINDOW_SECONDS:
        count, started = 0, time.time()
    _login_attempts[ip] = (count + 1, started)


def _clear_failed_login(ip: str) -> None:
    _login_attempts.pop(ip, None)


def create_app() -> Flask:
    app = Flask(__name__)

    secret_key = os.environ.get("FLASK_SECRET_KEY")
    if not secret_key:
        raise RuntimeError(
            "FLASK_SECRET_KEY is not set. Generate one (e.g. `python -c "
            "\"import secrets; print(secrets.token_hex(32))\"`) and set it "
            "in the environment before starting the web app."
        )
    app.secret_key = secret_key
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("FLASK_ENV") != "development"

    password = os.environ.get("HERMES_WEB_PASSWORD")
    allow_no_auth = os.environ.get("HERMES_WEB_ALLOW_NO_AUTH", "").lower() == "true"
    if not password and not allow_no_auth:
        raise RuntimeError(
            "HERMES_WEB_PASSWORD is not set. This app calls a paid LLM API on "
            "every message, so it must be password-gated before it's exposed "
            "publicly. Set HERMES_WEB_PASSWORD, or set "
            "HERMES_WEB_ALLOW_NO_AUTH=true to run without a gate (local/trusted "
            "networks only)."
        )

    config = load_config()
    provider = get_provider(config)
    from hermes.memory.store import MemoryStore
    from hermes.skills.manager import SkillManager

    state = AppState(
        config=config,
        provider=provider,
        memory=MemoryStore(config.memory_db_path),
        skills=SkillManager(config.skills_dir),
        enable_shell=os.environ.get("HERMES_WEB_ENABLE_SHELL", "false").lower() == "true",
        enable_write=os.environ.get("HERMES_WEB_ENABLE_WRITE", "false").lower() == "true",
    )
    app.hermes_state = state  # type: ignore[attr-defined]

    def require_auth():
        if allow_no_auth or session.get("authed"):
            return None
        if request.path.startswith("/api/"):
            return jsonify({"error": "not authenticated"}), 401
        return redirect(url_for("login"))

    @app.before_request
    def _auth_gate():
        if request.endpoint in ("login", "static", "health"):
            return None
        return require_auth()

    @app.get("/health")
    def health():
        return "ok"

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            return render_template("login.html", error=None)

        ip = _client_ip()
        if _is_locked_out(ip):
            return render_template(
                "login.html",
                error="Too many attempts. Try again in a few minutes.",
            ), 429

        submitted = request.form.get("password", "")
        if password and secrets.compare_digest(submitted, password):
            _clear_failed_login(ip)
            session["authed"] = True
            return redirect(url_for("index"))

        _record_failed_login(ip)
        return render_template("login.html", error="Wrong password."), 401

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            provider=state.config.provider,
            model=state.config.model,
        )

    @app.get("/api/state")
    def api_state():
        loop_id, loop = state.get_loop(session.get("loop_id"))
        session["loop_id"] = loop_id
        return jsonify(
            {
                "provider": state.config.provider,
                "model": state.config.model,
                "session_id": loop.session_id,
                "shell_enabled": state.enable_shell,
                "write_enabled": state.enable_write,
            }
        )

    @app.post("/api/chat")
    def api_chat():
        data = request.get_json(silent=True) or {}
        message = (data.get("message") or "").strip()
        if not message:
            return jsonify({"error": "empty message"}), 400

        loop_id, loop = state.get_loop(session.get("loop_id"))
        session["loop_id"] = loop_id
        lock = state.lock_for(loop_id)

        def generate():
            if not lock.acquire(blocking=False):
                yield json.dumps({"kind": "error", "text": "a turn is already running"}) + "\n"
                return
            try:
                for event in loop.run_turn(message):
                    payload = {
                        "kind": event.kind,
                        "text": event.text,
                        "tool_name": event.tool_name,
                        "tool_args": event.tool_args,
                    }
                    yield json.dumps(payload) + "\n"
            finally:
                lock.release()

        return Response(generate(), mimetype="application/x-ndjson")

    @app.post("/api/sessions/new")
    def api_new_session():
        old_loop_id = session.get("loop_id")
        if old_loop_id and old_loop_id in state.loops:
            state.loops[old_loop_id].close_session()
            state.discard_loop(old_loop_id)
        loop_id, loop = state.new_loop()
        session["loop_id"] = loop_id
        return jsonify({"session_id": loop.session_id})

    @app.get("/api/sessions")
    def api_sessions():
        sessions = state.memory.list_sessions(limit=50)
        return jsonify([asdict(s) for s in sessions])

    @app.get("/api/sessions/<int:session_db_id>/messages")
    def api_session_messages(session_db_id: int):
        messages = state.memory.get_messages(session_db_id)
        return jsonify([asdict(m) for m in messages])

    @app.get("/api/skills")
    def api_skills():
        skills = state.skills.list_skills()
        return jsonify(
            [
                {
                    "name": s.name,
                    "description": s.description,
                    "triggers": s.triggers,
                    "version": s.version,
                    "use_count": s.use_count,
                    "last_used_at": s.last_used_at,
                }
                for s in skills
            ]
        )

    @app.get("/api/skills/<name>")
    def api_skill_detail(name: str):
        skill = state.skills.get_skill(name)
        if skill is None:
            return jsonify({"error": "not found"}), 404
        return jsonify(
            {
                "name": skill.name,
                "description": skill.description,
                "triggers": skill.triggers,
                "version": skill.version,
                "use_count": skill.use_count,
                "body": skill.body,
            }
        )

    @app.get("/api/memory/search")
    def api_memory_search():
        query = request.args.get("q", "")
        if not query:
            return jsonify([])
        hits = state.memory.search(query, limit=20)
        return jsonify([asdict(h) for h in hits])

    return app
