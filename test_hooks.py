"""Run with: python -m unittest -v test_hooks"""

import base64
import contextlib
import io
import tempfile
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Flask

from hooks import hooks
from watch_photos import Watcher


def block(kind, content):
    return bytes([0xFF, kind]) + (len(content) + 2).to_bytes(2, "big") + content


def jpeg(width, height, frame=0xC0, before=b""):
    """The smallest file with a JPEG's structure: enough to read its size."""
    size = b"\x08" + height.to_bytes(2, "big") + width.to_bytes(2, "big") + b"\x01\x01\x11\x00"
    return b"\xff\xd8" + before + block(frame, size) + b"\xff\xda\x00\x02\xff\xd9"


def payload(image=None, **changes):
    image = jpeg(600, 800) if image is None else image
    return {
        "filename": "Test-1.jpg",
        "image_base64": base64.b64encode(image).decode(),
        **changes,
    }


class PhotoHook(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = Flask(__name__)
        self.app.config["HOOKS_DATABASE"] = Path(folder.name) / "test.db"
        self.app.register_blueprint(hooks)

    def send(self, **kwargs):
        return self.app.test_client().post("/hooks/photo", **kwargs)

    def refused(self, **kwargs):
        response = self.send(**kwargs)
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    def test_low_resolution(self):
        result = self.send(json=payload(name="Test", email="t@example.com"))
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            result.get_json(),
            {"width": 600, "height": 800, "dpi": 67, "low_resolution": True, "duplicate": False},
        )

    def test_good_photo_is_never_a_warning(self):
        for _ in range(2):
            result = self.send(json=payload(jpeg(4000, 3000))).get_json()
            self.assertFalse(result["low_resolution"] or result["duplicate"])

    def test_exact_limit_uses_the_shorter_side(self):
        for width, height, low in ((1241, 5000, False), (5000, 1241, False), (1240, 5000, True)):
            with self.subTest((width, height)):
                result = self.send(json=payload(jpeg(width, height))).get_json()
                self.assertEqual(result["low_resolution"], low)

    def test_progressive_photo_and_preview_inside(self):
        preview = block(0xE1, b"Exif\0\0" + jpeg(160, 120))
        result = self.send(json=payload(jpeg(3000, 2000, frame=0xC2, before=preview))).get_json()
        self.assertEqual((result["width"], result["height"]), (3000, 2000))

    def test_missing_fields(self):
        self.refused(json={"filename": "Test-1.jpg"})
        self.refused(json={"image_base64": payload()["image_base64"]})

    def test_wrong_types(self):
        for field in ("filename", "image_base64", "name", "email"):
            for value in ("", None, 42, ["a"], {}):
                with self.subTest((field, value)):
                    self.refused(json=payload(**{field: value}))

    def test_empty_body_and_broken_json(self):
        self.refused()
        self.refused(data="", content_type="application/json")
        self.refused(data="{oops", content_type="application/json")
        self.refused(json=["filename"])

    def test_bad_emails(self):
        for email in ("notanemail", "a@b", "a b@example.com", "a@@example.com"):
            with self.subTest(email):
                self.refused(json=payload(email=email))

    def test_very_long_names(self):
        self.refused(json=payload(name="x" * 10_000))
        self.refused(json=payload(filename="x" * 10_000))

    def test_bad_images(self):
        self.refused(json=payload(image_base64="not base64!"))
        self.refused(json=payload(b"\x89PNG\r\n\x1a\n" + b"0" * 50))
        self.refused(json=payload(jpeg(0, 0)))
        for cut in range(1, 11):
            with self.subTest(cut):
                self.refused(json=payload(jpeg(600, 800)[:cut]))

    def test_same_photo_twice_is_a_duplicate(self):
        self.send(json=payload())
        self.assertTrue(self.send(json=payload()).get_json()["duplicate"])
        self.assertFalse(self.send(json=payload(filename="Test-2.jpg")).get_json()["duplicate"])

    def test_many_at_once_warn_once(self):
        with ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(lambda _: self.send(json=payload()).get_json(), range(24)))
        self.assertEqual(sum(not reply["duplicate"] for reply in replies), 1)

    def test_too_large(self):
        response = self.send(data=b"x" * (30 * 1024 * 1024 + 1), content_type="application/json")
        self.assertEqual(response.status_code, 413)


class WatchFolder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.reply = 200, {"width": 1, "height": 1, "dpi": 9, "low_resolution": True, "duplicate": False}
        self.asked, self.warned = [], []
        self.watcher = Watcher(self.folder, self.ask, self.warned.append)

    def ask(self, photo):
        if isinstance(self.reply, Exception):
            raise self.reply
        self.asked.append(photo.name)
        return self.reply

    def look(self, times=1):
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(times):
                self.watcher.look()

    def test_waits_until_the_photo_has_arrived_then_warns_once(self):
        photo = self.folder / "a.jpg"
        photo.write_bytes(b"1")
        self.look()
        photo.write_bytes(b"12")
        self.look()
        self.assertEqual(self.asked, [])
        self.look(5)
        self.assertEqual(self.asked, ["a.jpg"])
        self.assertEqual(len(self.warned), 1)

    def test_several_photos_give_one_popup(self):
        for name in ("a.jpg", "b.JPEG", "notes.txt"):
            (self.folder / name).write_bytes(b"1")
        self.look(3)
        self.assertEqual([path.name for path, _ in self.warned[0]], ["a.jpg", "b.JPEG"])
        self.assertEqual(len(self.warned), 1)

    def test_no_popup_for_good_repeated_or_refused(self):
        for reply in (
            (200, {"dpi": 300, "low_resolution": False, "duplicate": False}),
            (200, {"dpi": 9, "low_resolution": True, "duplicate": True}),
            (400, {"error": "The image is not a JPEG."}),
            (404, {}),
        ):
            self.reply = reply
            (self.folder / f"{len(self.asked)}.jpg").write_bytes(b"1")
            self.look(3)
        self.assertEqual(len(self.asked), 4)
        self.assertEqual(self.warned, [])

    def test_tries_again_when_flask_was_off(self):
        (self.folder / "a.jpg").write_bytes(b"1")
        good, self.reply = self.reply, urllib.error.URLError("off")
        self.look(3)
        self.reply = good
        self.look()
        self.assertEqual(len(self.warned), 1)


if __name__ == "__main__":
    unittest.main()
