import argparse
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import Flask, abort, flash, redirect, render_template, request, send_file, url_for
from waitress import serve

from .comments import add_note, project_comments, resolve_comment
from .manuscript import chapters, render_chapter, revision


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


def selected_project(registered):
    selected = request.args.get("project")
    if selected is None:
        return None
    return next((path for path in registered if str(path) == selected), None) or abort(404)


def word_export(project):
    return project / "build" / f"{project.name}.docx"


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

    def editor(registered, project, chapter, source, version, conflict=False):
        return render_template("library.html", projects=registered, project=project,
                               edit=chapter, source=source, version=version, conflict=conflict)

    @app.get("/")
    def library():
        registered = projects()
        project = selected_project(registered)
        paths = chapters(project) if project else []
        if (name := request.args.get("edit")) is not None:
            chapter = next((path for path in paths if path.name == name), None) or abort(404)
            source = chapter.read_text(encoding="utf-8")
            return editor(registered, project, chapter, source, revision(source))
        rendered = [render_chapter(project, path, i) for i, path in enumerate(paths, 1)]
        comments, archive = project_comments(project) if project else ([], [])
        resolved_key = request.args.get("resolved")
        resolved = next((note for note in archive if note["key"] == resolved_key), None)
        if resolved:
            archive.remove(resolved)
            archive.insert(0, resolved)
        return render_template("library.html", projects=registered, project=project, projects_dir=projects_dir,
                               chapters=zip(paths, rendered),
                               comments=comments, archive=archive, resolved=resolved,
                               show_archive=resolved is not None or request.args.get("archive") == "1",
                               has_export=project is not None and word_export(project).is_file())

    @app.post("/projects/comments")
    def create_comment():
        project = selected_project(projects()) or abort(404)
        body = request.form.get("comment", "").strip()
        quote = request.form.get("quote", "").strip()
        chapter = request.form.get("chapter", "") if quote else ""
        if not body or (quote and not any(path.name == chapter for path in chapters(project))):
            abort(400, description="Enter a comment and select text from a current chapter, or leave the quote blank.")
        add_note(project, body, chapter, quote, request.form.get("before", "")[-40:], request.form.get("after", "")[:40])
        flash("Comment added.")
        return redirect(url_for("library", project=project, _anchor="comments"), 303)

    @app.post("/projects/comments/resolve")
    def archive_comment():
        project = selected_project(projects()) or abort(404)
        key = request.form["comment_key"]
        if not resolve_comment(project, key, neoredline):
            abort(404)
        return redirect(url_for("library", project=project, resolved=key, _anchor="comments"), 303)

    @app.post("/projects/chapters/<name>")
    def save_chapter(name):
        registered = projects()
        project = selected_project(registered) or abort(404)
        paths = chapters(project)
        chapter = next((path for path in paths if path.name == name), None) or abort(404)
        source = request.form["source"].replace("\r\n", "\n").replace("\r", "\n")
        version = request.form["version"]
        if version != revision(chapter.read_text(encoding="utf-8")):
            return editor(registered, project, chapter, source, version, conflict=True), 409
        chapter.write_text(source, encoding="utf-8")
        flash("Chapter saved.")
        return redirect(url_for("library", project=project, _anchor=f"chapter-{paths.index(chapter) + 1}"), 303)

    @app.get("/projects/media/<path:image>")
    def manuscript_media(image):
        project = selected_project(projects()) or abort(404)
        media = project / "media"
        path = (media / image).resolve()
        if (not path.is_relative_to(project.resolve() / "media") or not path.is_file()
                or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".tiff", ".avif"}):
            abort(404)
        response = send_file(path)
        response.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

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

    @app.post("/projects/<any(update,review,submit):action>")
    def project_action(action):
        project = selected_project(projects()) or abort(404)
        try:
            if action == "update":
                neoredline("update", cwd=project)
                message = "The Word export is ready to download."
            elif action == "review":
                collaborator = request.form.get("collaborator", "").strip()
                with TemporaryDirectory() as directory:
                    returned = upload("document", Path(directory) / "returned.docx")
                    base = upload("base", Path(directory) / "sent.docx", optional=True)
                    options = ("--base", base) if base else ()
                    output = neoredline("review", *options, "--", collaborator, returned, cwd=project)
                path, _, summary = output.partition("\n")
                message = f"Review saved in {Path(path).relative_to(project)}.\n{summary}"
            else:
                message = neoredline("submit", "--", request.form.get("journal", ""), cwd=project)
        except (CommandError, OSError) as error:
            flash(str(error)[:500], "error")
        else:
            flash(message[:500])
        return redirect(url_for("library", project=project), 303)

    @app.get("/projects/export")
    def download_export():
        project = selected_project(projects()) or abort(404)
        path = word_export(project)
        if not path.is_file():
            abort(404)
        return send_file(path, as_attachment=True)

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
