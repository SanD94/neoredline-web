import hashlib
import subprocess
from urllib.parse import unquote, urlsplit

import nh3
from flask import abort, url_for
from markupsafe import Markup


def chapters(project):
    folder = project / "chapters"
    if folder.is_symlink():
        return []
    return sorted(path for path in folder.glob("*.md") if not path.is_symlink() and path.is_file())


def revision(source):
    return hashlib.sha256(source.encode()).hexdigest()


def render_chapter(project, path, index):
    result = subprocess.run(
        ["pandoc", "--from=markdown-raw_html-raw_attribute", "--to=html5",
         f"--id-prefix=chapter-{index}-", "--", path.name],
        cwd=path.parent, capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        abort(422, description=f"Pandoc could not render {path.name}.")

    def image_url(tag, attribute, value):
        if tag == "img" and attribute == "src":
            url = urlsplit(value)
            if not url.scheme and not url.netloc:
                location = unquote(url.path).removeprefix("./")
                if location.startswith("media/"):
                    return url_for("manuscript_media", project=project, image=location.removeprefix("media/"))
            return None
        return value

    return Markup(nh3.clean(
        result.stdout, tags=nh3.ALLOWED_TAGS | {"section", "figure", "figcaption"},
        generic_attribute_prefixes={"aria-"},
        attributes={**nh3.ALLOWED_ATTRIBUTES, "*": {"id", "class", "title", "role"}},
        attribute_filter=image_url,
    ))
