"""Document model shared between the Typst parser and the HWPX writer.

The model is intentionally small and format-neutral: the parser fills it in and the
writer renders it to OWPML.  ``Style`` values name logical paragraph roles that the
writer maps to concrete HWPX ``paraPr``/``charPr``/``style`` ids.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class Style(str, Enum):
    """Logical paragraph roles."""

    TITLE = "title"
    HEADING1 = "heading1"
    HEADING2 = "heading2"
    HEADING3 = "heading3"
    HEADING4 = "heading4"
    NORMAL = "normal"
    BULLET = "bullet"      # unordered list item
    NUMBERED = "numbered"  # ordered list item
    CODE = "code"          # monospace / raw block line
    QUOTE = "quote"

    @classmethod
    def heading(cls, level: int) -> "Style":
        return {
            1: cls.HEADING1,
            2: cls.HEADING2,
            3: cls.HEADING3,
        }.get(level, cls.HEADING4)


@dataclass
class Run:
    """A styled inline text span within a paragraph."""

    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    superscript: bool = False
    subscript: bool = False

    def key(self) -> tuple:
        """Formatting identity used to pick a shared charPr in the writer."""
        return (self.bold, self.italic, self.code, self.superscript, self.subscript)


@dataclass
class Paragraph:
    style: Style = Style.NORMAL
    runs: List[Run] = field(default_factory=list)
    # Nesting depth for list items (0-based). Only meaningful for list styles.
    indent_level: int = 0

    @property
    def plain_text(self) -> str:
        return "".join(r.text for r in self.runs)


@dataclass
class Document:
    paragraphs: List[Paragraph] = field(default_factory=list)
    title: Optional[str] = None
    author: Optional[str] = None

    def add(self, paragraph: Paragraph) -> None:
        self.paragraphs.append(paragraph)

    @property
    def plain_text(self) -> str:
        return "\n".join(p.plain_text for p in self.paragraphs)
