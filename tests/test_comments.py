import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from neoredline_web import create_app


class CommentsTest(unittest.TestCase):
    def test_cli_resolved_review_is_archived_without_hiding_same_id_original(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            review = project / "reviews" / "Alex Reed"
            review.mkdir(parents=True)
            (project / ".neoredline-comments.json").write_text(json.dumps([
                {"id": "3", "comment": "Pending original feedback"},
            ]), encoding="utf-8")
            (review / "comments.json").write_text(json.dumps([
                {"id": "3", "comment": "Resolved reviewer feedback", "resolved": True},
            ]), encoding="utf-8")

            with patch("neoredline_web.projects", return_value=[project]):
                response = create_app(project).test_client().get("/", query_string={"project": project})

            self.assertEqual(response.status_code, 200)
            active, archive = response.get_data(as_text=True).split('id="archive"', 1)
            self.assertIn("Pending original feedback", active)
            self.assertNotIn("Resolved reviewer feedback", active)
            self.assertIn("Resolved reviewer feedback", archive)
            self.assertNotIn("Pending original feedback", archive)

    def test_resolve_returns_to_active_comments_with_the_archive_open(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project / ".neoredline-web-comments.json").write_text(json.dumps({
                "notes": [{"key": "note:fresh", "comment": "Newly resolved reminder"}],
                "archive": [{"key": "note:old", "comment": "Previously resolved reminder"}],
            }), encoding="utf-8")

            with patch("neoredline_web.projects", return_value=[project]):
                client = create_app(project).test_client()
                query = {"project": project}
                page = client.get("/", query_string=query).get_data(as_text=True)
                token = re.search(r'name="token" value="([^"]+)"', page).group(1)
                response = client.post("/projects/comments/resolve", query_string=query,
                                       data={"token": token, "comment_key": "note:fresh"}, follow_redirects=True)

            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.history[0].location.endswith("#comments"))
            active, archive = response.get_data(as_text=True).split('id="archive" open', 1)
            self.assertNotIn("Newly resolved reminder", active)
            self.assertIn('href="#resolved-comment"', active)
            self.assertLess(archive.index('id="resolved-comment"'), archive.index("Newly resolved reminder"))
            self.assertLess(archive.index("Newly resolved reminder"), archive.index("Previously resolved reminder"))
