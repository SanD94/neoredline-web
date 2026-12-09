import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4


STATE = ".neoredline-web-comments.json"


def read_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def read_state(project):
    return {"notes": [], "archive": [], **read_json(project / STATE, {})}


def write_state(project, state):
    with NamedTemporaryFile(dir=project, mode="w", encoding="utf-8", delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(state, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.close()
            temporary.replace(project / STATE)
        finally:
            temporary.unlink(missing_ok=True)


def imported_comments(project):
    sources = [project / ".neoredline-comments.json", *sorted((project / "reviews").glob("*/comments.json"))]
    for source in sources:
        if not source.resolve().is_relative_to(project.resolve()):
            continue
        label = source.parent.name if source.name == "comments.json" else "Original Word document"
        for index, comment in enumerate(read_json(source, [])):
            word_id = comment.get("id")
            key = f"{source.relative_to(project)}:{word_id if word_id is not None else index}"
            yield source, {**comment, "key": key, "source": label}


def project_comments(project):
    state = read_state(project)
    archive = state["archive"]
    archived = {note["key"] for note in archive}
    active = []
    for _, note in imported_comments(project):
        if note["key"] in archived:
            continue
        (archive if note.get("resolved") is True else active).append(note)
    return active + state["notes"], archive


def add_note(project, body, chapter, quote, before, after):
    state = read_state(project)
    state["notes"].append({
        "key": f"note:{uuid4()}", "author": "The author",
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "comment": body, "chapter": chapter, "text": quote, "before": before, "after": after,
    })
    write_state(project, state)


def resolve_comment(project, key, neoredline):
    state = read_state(project)
    if any(note["key"] == key for note in state["archive"]):
        return True
    for source, note in imported_comments(project):
        if note["key"] == key:
            if note.get("resolved") is True:
                return True
            if note.get("id") is not None:
                review = (f"--review={source.parent.name}",) if source.name == "comments.json" else ()
                neoredline("resolve", *review, "--", note["id"], cwd=project)
                return True
            break
    else:
        note = next((note for note in state["notes"] if note["key"] == key), None)
    if note is None:
        return False
    state["notes"] = [note for note in state["notes"] if note["key"] != key]
    state["archive"].insert(0, {**note, "resolved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    write_state(project, state)
    return True
