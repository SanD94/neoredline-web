import argparse
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import Flask, abort, flash, redirect, render_template, request, url_for
from waitress import serve


class CommandError(Exception):
    pass


def neoredline(*args, cwd=None):
    try:
        result = subprocess.run(
            ["neoredline", *args], cwd=cwd, capture_output=True, text=True, errors="replace",
        )
    except OSError as error:
        raise CommandError(f"Could not run neoredline: {error}") from error
    if result.returncode:
        raise CommandError(result.stderr.strip() or f"neoredline exited with status {result.returncode}.")
    return result.stdout.strip("\n")


def projects():
    return [Path(line) for line in neoredline("list").split("\n") if line]


def upload(field, destination, *, optional=False):
    document = request.files.get(field)
    if not document or not document.filename:
        if optional:
            return None
        raise CommandError("Choose a Word document (.docx).")
    if Path(document.filename).suffix.lower() != ".docx":
        raise CommandError("Choose a Word document (.docx).")
    document.save(destination)
    return destination


def create_app(projects_dir):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secrets.token_hex(32),
        TRUSTED_HOSTS=["localhost", "127.0.0.1"],
        MAX_CONTENT_LENGTH=128 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Strict",
    )
    token = secrets.token_hex(32)
    app.jinja_env.globals["token"] = token

    @app.before_request
    def verify_form():
        if request.method == "POST" and not secrets.compare_digest(
            request.form.get("token", "").encode(), token.encode(),
        ):
            abort(403)

    @app.errorhandler(CommandError)
    def command_failed(error):
        return render_template("error.html", message=str(error)), 502

    @app.errorhandler(413)
    def upload_too_large(_error):
        return render_template("error.html", message="Uploads are limited to 128 MiB per request."), 413

    @app.get("/")
    def library():
        registered = projects()
        selected = request.args.get("project")
        project = next((path for path in registered if str(path) == selected), None)
        if selected is not None and project is None:
            abort(404)
        return render_template("library.html", projects=registered, project=project, projects_dir=projects_dir)

    @app.post("/projects")
    def import_project():
        name = request.form.get("name", "").strip()
        try:
            with TemporaryDirectory() as directory:
                document = upload("document", Path(directory) / "manuscript.docx")
                projects_dir.mkdir(parents=True, exist_ok=True)
                project = neoredline("new", "--", name, document, cwd=projects_dir)
        except (CommandError, OSError) as error:
            flash(str(error)[:500], "error")
            return redirect(url_for("library"), 303)
        flash(f"Imported {name}.")
        return redirect(url_for("library", project=project), 303)

    return app


def main():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    parser = argparse.ArgumentParser(description="Run the local web interface for neoredline.")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port (default: 8765)")
    parser.add_argument("--projects-dir", type=Path, default=data / "neoredline/projects",
                        help="where to create new projects")
    args = parser.parse_args()
    app = create_app(args.projects_dir.expanduser().resolve())
    serve(app, host="127.0.0.1", port=args.port, threads=1,
          max_request_body_size=app.config["MAX_CONTENT_LENGTH"])
