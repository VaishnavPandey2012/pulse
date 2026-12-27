"""Serve only a local launch preview, including seekable video. No owner API."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

from pulse.server import video_response

ROOT = Path(__file__).resolve().parents[1]


class PreviewHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".vtt": "text/vtt",
        ".webp": "image/webp",
        ".js": "text/javascript",
    }

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)
        return None

    def send_head(self):
        expected = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get_all("Host") != [expected]:
            self.send_error(403)
            return None
        path = Path(self.translate_path(self.path))
        target = path / "index.html" if path.is_dir() else path
        if not target.resolve().is_relative_to(Path(self.directory).resolve()):
            self.send_error(404)
            return None
        if path.suffix != ".mp4" or not path.is_file():
            return super().send_head()
        value = "" if self.headers.get("If-Range") else self.headers.get("Range", "")
        status, body, byte_range = video_response(path, value)
        self.send_response(status)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        if byte_range:
            self.send_header("Content-Range", byte_range)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return BytesIO(body)


def preview_server(directory, port):
    if not (directory / "index.html").is_file():
        raise FileNotFoundError("Build the local preview first.")
    handler = partial(PreviewHandler, directory=str(directory))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portfolio", action="store_true")
    args = parser.parse_args()
    directory = ROOT / ("dist/portfolio-preview" if args.portfolio else "web/static-dist")
    with preview_server(directory, 8767 if args.portfolio else 8766) as server:
        print(f"Preview at http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
