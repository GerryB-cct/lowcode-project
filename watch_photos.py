"""Watches the TO PRINT folder and warns you about photos too small to print.

    python watch_photos.py
    python watch_photos.py "C:\\another\\folder"

Each new JPEG is sent to the Flask handler, which must be running. If the handler
says the photo is low resolution, a popup appears. Press Ctrl + C to stop.
"""

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HANDLER = "http://127.0.0.1:5000/hooks/photo"
FOLDER = Path.home() / "OneDrive" / "TO PRINT"
SECONDS_BETWEEN_LOOKS = 5


def ask_handler(photo):
    """Return (status code, reply)."""
    body = {"filename": photo.name, "image_base64": base64.b64encode(photo.read_bytes()).decode()}
    request = urllib.request.Request(
        HANDLER, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    # Never use a proxy: the handler is on this PC.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as problem:
        with problem:
            try:
                return problem.code, json.load(problem)
            except ValueError:
                return problem.code, {}


def popup(small):
    """small is a list of (path, reply). Offers to open the photo, or the folder."""
    lines = [f"{path.name}\n{r['width']} x {r['height']} pixels, {r['dpi']} dpi" for path, r in small[:8]]
    if len(small) > 8:
        lines.append(f"and {len(small) - 8} more")
    one = len(small) == 1
    text = (
        ("This photo is" if one else "These photos are")
        + " too low in resolution to print well:\n\n"
        + "\n\n".join(lines)
        + "\n\nYou may need to ask the customer for a better one. Their email address is in"
        + " WordPress, under Images sent.\n\n"
        + ("Open the photo now?" if one else "Open the folder now?")
    )
    print(text)
    if sys.platform != "win32":
        return
    import ctypes

    yes_no, warning, in_front = 0x4, 0x30, 0x10000 | 0x40000
    answer = ctypes.windll.user32.MessageBoxW(
        None, text, "Low resolution photo", yes_no | warning | in_front
    )
    if answer == 6:  # Yes
        os.startfile(small[0][0] if one else small[0][0].parent)


class Watcher:
    def __init__(self, folder, ask=ask_handler, warn=popup):
        self.folder, self.ask, self.warn = folder, ask, warn
        self.last_look = {}
        self.done = {}
        self.offline = False

    def look(self):
        now = {}
        small = []
        for photo in sorted(self.folder.iterdir()):
            if photo.suffix.lower() not in (".jpg", ".jpeg"):
                continue
            try:
                details = photo.stat()
            except OSError:
                continue
            state = now[photo] = (details.st_size, details.st_mtime_ns)
            # Unchanged since the last look means it has finished arriving.
            if self.last_look.get(photo) != state or self.done.get(photo) == state:
                continue
            try:
                status, reply = self.ask(photo)
            except urllib.error.URLError:
                if not self.offline:
                    print("The Flask app is not answering. Start it, and I will try again.")
                self.offline = True
                break
            except OSError as problem:
                print(f"{photo.name}: could not be read yet ({problem}).")
                continue
            self.offline = False
            self.done[photo] = state
            if status != 200 or "low_resolution" not in reply:
                print(f"{photo.name}: not checked, {status} {reply.get('error', '')}")
            elif reply["low_resolution"]:
                if reply["duplicate"]:
                    print(f"{photo.name}: {reply['dpi']} dpi, too low (you were told before)")
                else:
                    small.append((photo, reply))
            else:
                print(f"{photo.name}: {reply['dpi']} dpi, fine")
        self.last_look = now
        self.done = {photo: state for photo, state in self.done.items() if photo in now}
        if small:
            self.warn(small)


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else FOLDER
    if not folder.is_dir():
        sys.exit(f'Folder not found: {folder}\nRun: python watch_photos.py "your folder"')
    print(f"Watching {folder}\nPress Ctrl + C to stop.")
    watcher = Watcher(folder)
    try:
        while True:
            try:
                watcher.look()
            except OSError as problem:
                print(f"Could not look in the folder: {problem}")
            time.sleep(SECONDS_BETWEEN_LOOKS)
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
