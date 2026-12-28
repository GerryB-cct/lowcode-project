"""Webhook handler: checks a customer's photo is sharp enough to print.

POST /hooks/photo with JSON: filename, image_base64, and optionally name, email
  200  {"width", "height", "dpi", "low_resolution", "duplicate"}
  400  bad input
  413  photo too large

A dpi figure stored inside a photo means nothing, so it is ignored. What counts
is how many pixels are spread over the printed size:

    dpi = shorter side in pixels / printed size in inches

The shorter side is used because the photo is cropped square.

"duplicate" is true when this low resolution photo was reported before, so the
same warning is not shown twice. "The same" means the same filename and exactly
the same image. The website puts its own submission number in the filename.
"""

import base64
import binascii
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request

hooks = Blueprint("hooks", __name__)

PRINT_SIZE_MM = 225
MINIMUM_DPI = 140

MAX_REQUEST_BYTES = 30 * 1024 * 1024
MAX_LENGTH = {"filename": 200, "name": 100, "email": 254}
REQUIRED = {"filename"}
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


class BadInput(Exception):
    """The message is safe to show to whoever sent the request."""


def check_fields(data):
    """Return (filename, image) or raise BadInput."""
    if not isinstance(data, dict):
        raise BadInput("Send a JSON object with filename and image_base64.")
    for field, limit in MAX_LENGTH.items():
        if field not in data and field not in REQUIRED:
            continue
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            raise BadInput(f"{field} is required." if field in REQUIRED else f"{field} is empty.")
        if len(value) > limit:
            raise BadInput(f"{field} is too long (the limit is {limit} characters).")
    if "email" in data and not EMAIL.fullmatch(data["email"].strip()):
        raise BadInput("email is not a valid email address.")

    encoded = data.get("image_base64")
    if not isinstance(encoded, str) or not encoded:
        raise BadInput("image_base64 is required.")
    try:
        return data["filename"].strip(), base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise BadInput("image_base64 is not valid base64.") from None


def jpeg_size(image):
    """Read (width, height) from the JPEG itself, using only the standard library.

    A JPEG is a list of blocks: FF, a type byte, then a two-byte length. The size
    is in the "start of frame" block. Skipping by length means a small preview
    picture stored inside another block is never mistaken for the photo.
    """
    if image[:2] != b"\xff\xd8":
        raise BadInput("The image is not a JPEG.")
    at = 2
    while at + 4 <= len(image) and image[at] == 0xFF:
        kind = image[at + 1]
        if kind == 0xFF:  # padding
            at += 1
            continue
        if kind == 0x01 or 0xD0 <= kind <= 0xD7:  # blocks with no length
            at += 2
            continue
        if kind in (0xD9, 0xDA):  # end of file, or picture data before any size
            break
        length = int.from_bytes(image[at + 2 : at + 4], "big")
        if length < 2:
            break
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            if length < 7 or at + 9 > len(image):
                break
            height = int.from_bytes(image[at + 5 : at + 7], "big")
            width = int.from_bytes(image[at + 7 : at + 9], "big")
            if width and height:
                return width, height
            break
        at += 2 + length
    raise BadInput("The JPEG is damaged: its size could not be read.")


def print_dpi(width, height):
    return min(width, height) / (PRINT_SIZE_MM / 25.4)


def reported_before(filename, image):
    """Record this photo as reported. True if it already was."""
    fingerprint = hashlib.sha256(filename.encode("utf-8", "replace") + b"\0" + image).hexdigest()
    path = current_app.config.get("HOOKS_DATABASE", Path(current_app.root_path) / "hooks.db")
    with closing(sqlite3.connect(path, timeout=30, isolation_level=None)) as db:
        # Only a fingerprint is stored: no name, email address or photo.
        db.execute("CREATE TABLE IF NOT EXISTS warned (fingerprint TEXT PRIMARY KEY)")
        added = db.execute("INSERT OR IGNORE INTO warned VALUES (?)", (fingerprint,)).rowcount
        return added == 0


@hooks.post("/hooks/photo")
def photo_hook():
    request.max_content_length = MAX_REQUEST_BYTES
    if (request.content_length or 0) > MAX_REQUEST_BYTES:
        return jsonify(error="The photo is too large."), 413
    try:
        filename, image = check_fields(request.get_json(silent=True))
        width, height = jpeg_size(image)
    except BadInput as problem:
        return jsonify(error=str(problem)), 400

    dpi = print_dpi(width, height)
    low = dpi < MINIMUM_DPI
    return jsonify(
        width=width,
        height=height,
        dpi=int(dpi),
        low_resolution=low,
        duplicate=low and reported_before(filename, image),
    )
