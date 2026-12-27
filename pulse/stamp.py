"""Stamp the built artifact, never the source template."""

import re
from pathlib import Path

from .probe import REVISION, _Markers


class _Head(_Markers):
    """Locate original source offsets, ignoring tag-like strings and comments."""

    def __init__(self, source: str) -> None:
        super().__init__()
        self.lines = [0, *(m.end() for m in re.finditer("\n", source))]
        self.start = self.end = self.marker = -1
        self.width = 0
        self.body = False
        self.feed(source)
        self.close()
        if not 0 <= self.start < self.end or len(self.values) > 1:
            raise ValueError("Use one explicit HTML head and at most one revision marker.")
        if self.values and not self.start < self.marker < self.end:
            raise ValueError("Revision marker must be in the document head.")

    def position(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        before = len(self.values)
        super().handle_starttag(tag, attrs)
        if self.skip:
            return
        if tag == "head":
            if self.start != -1 or self.body:
                raise ValueError("Unexpected HTML head.")
            self.start = self.position()
        if tag == "body":
            self.body = True
        if len(self.values) != before:
            self.marker = self.position()
            self.width = len(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "head" and not self.skip:
            if self.end != -1 or self.body:
                raise ValueError("Unexpected closing head tag.")
            self.end = self.position()
        super().handle_endtag(tag)


def stamp(path: Path, revision: str, version_file: Path | None = None) -> None:
    if not REVISION.fullmatch(revision):
        raise ValueError("Invalid public revision.")
    if version_file and version_file.resolve() == path.resolve():
        raise ValueError("Choose a separate version file.")
    source = path.read_text(encoding="utf8")
    marker = f'<meta name="pulse-revision" content="{revision}">'
    head = _Head(source)
    if head.values:
        output = source[: head.marker] + marker + source[head.marker + head.width :]
    else:
        output = source[: head.end] + marker + "\n" + source[head.end :]
    parsed = _Head(output)
    if parsed.values != [revision]:
        raise ValueError("Expected one HTML head and one unambiguous pulse-revision marker.")
    path.write_text(output, encoding="utf8")
    if version_file:
        version_file.write_text(revision + "\n", encoding="utf8")
