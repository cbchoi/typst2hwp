"""typst2hwp — Convert a subset of Typst markup to Hancom HWPX (.hwpx) documents.

HWPX is the open, ZIP + XML based format of Hangul Word Processor (한글). Unlike the
legacy binary ``.hwp`` compound file (which is undocumented and impractical to write),
HWPX follows the OWPML schema and can be produced deterministically.

Public API::

    from typst2hwp import convert_file, convert_string

    convert_file("thesis.typ", "thesis.hwpx")
"""

from .model import (
    Document,
    Paragraph,
    Run,
    Style,
)
from .parser import parse
from .hwpx import write_hwpx, build_hwpx_bytes

__all__ = [
    "Document",
    "Paragraph",
    "Run",
    "Style",
    "parse",
    "write_hwpx",
    "build_hwpx_bytes",
    "convert_string",
    "convert_file",
]

__version__ = "0.1.0"


def convert_string(source: str) -> bytes:
    """Parse Typst *source* and return the bytes of an ``.hwpx`` file."""
    doc = parse(source)
    return build_hwpx_bytes(doc)


def convert_file(input_path: str, output_path: str) -> None:
    """Convert a Typst file at *input_path* into an ``.hwpx`` at *output_path*."""
    with open(input_path, "r", encoding="utf-8") as fh:
        source = fh.read()
    doc = parse(source)
    write_hwpx(doc, output_path)
