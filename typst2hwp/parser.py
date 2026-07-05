r"""A pragmatic parser for a *subset* of Typst markup.

Full Typst is a Turing-complete language; this parser targets the document-oriented
markup that appears in reports and theses.  Supported constructs:

* Headings          ``= H1``, ``== H2`` … (up to ``==== H4``)
* Paragraphs        blank-line separated blocks of text
* Strong / emphasis ``*bold*``, ``_italic_``  (Typst boundary rules)
* Inline code        `` `code` ``
* Inline math        ``$ a^2 $``  (rendered as literal text)
* Bullet lists       ``- item``   (nesting by indentation)
* Numbered lists     ``+ item`` or ``1. item``
* Raw/code blocks    ```` ```lang … ``` ````
* Hard line break    trailing ``\``
* Comments           ``// line`` and ``/* block */``
* Metadata           ``#set document(title: "…", author: "…")``

Unrecognised ``#…`` function/directive lines are skipped rather than rendered.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .model import Document, Paragraph, Run, Style

_WS = " \t\r\n"
_PUNCT = "([{'\"" + "".join(".,;:!?)]}") + "…—-–"


# --------------------------------------------------------------------------- #
# Inline parsing.
# --------------------------------------------------------------------------- #
def _is_open_delim(text: str, i: int) -> bool:
    prev_ok = i == 0 or text[i - 1] in _WS or text[i - 1] in _PUNCT
    next_ok = i + 1 < len(text) and text[i + 1] not in _WS
    return prev_ok and next_ok


def _is_close_delim(text: str, i: int) -> bool:
    prev_ok = i > 0 and text[i - 1] not in _WS
    next_ok = i + 1 >= len(text) or text[i + 1] in _WS or text[i + 1] in _PUNCT
    return prev_ok and next_ok


def parse_inline(text: str) -> List[Run]:
    """Turn a run of inline markup into a list of styled :class:`Run` spans."""
    runs: List[Run] = []
    buf: List[str] = []
    bold = False
    italic = False

    def flush() -> None:
        if buf:
            runs.append(Run("".join(buf), bold=bold, italic=italic))
            buf.clear()

    i = 0
    n = len(text)
    while i < n:
        c = text[i]

        # Escapes: backslash makes the next char literal.
        if c == "\\" and i + 1 < n:
            buf.append(text[i + 1])
            i += 2
            continue

        # Inline code — content is literal, no nested markup.
        if c == "`":
            end = text.find("`", i + 1)
            if end != -1:
                flush()
                runs.append(Run(text[i + 1 : end], code=True))
                i = end + 1
                continue

        # Inline math — rendered as literal text (strip the $ delimiters).
        if c == "$":
            end = text.find("$", i + 1)
            if end != -1:
                flush()
                content = text[i + 1 : end].strip()
                runs.append(Run(content, italic=True))
                i = end + 1
                continue

        # Strong (*bold*).
        if c == "*":
            if not bold and _is_open_delim(text, i):
                flush()
                bold = True
                i += 1
                continue
            if bold and _is_close_delim(text, i):
                flush()
                bold = False
                i += 1
                continue

        # Emphasis (_italic_).
        if c == "_":
            if not italic and _is_open_delim(text, i):
                flush()
                italic = True
                i += 1
                continue
            if italic and _is_close_delim(text, i):
                flush()
                italic = False
                i += 1
                continue

        buf.append(c)
        i += 1

    flush()
    # Guarantee at least one run so empty inline text still yields a paragraph.
    return runs or [Run("")]


# --------------------------------------------------------------------------- #
# Preprocessing: raw blocks, comments.
# --------------------------------------------------------------------------- #
_RAW_FENCE = re.compile(r"```([^\n`]*)\n(.*?)```", re.DOTALL)
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT = re.compile(r"(?<!:)//[^\n]*")
_DOC_META = re.compile(
    r"#set\s+document\s*\((.*?)\)", re.DOTALL
)
_TITLE_ARG = re.compile(r'title\s*:\s*"([^"]*)"')
_AUTHOR_ARG = re.compile(r'author\s*:\s*"([^"]*)"')


def _extract_metadata(source: str) -> Tuple[Optional[str], Optional[str]]:
    title = author = None
    m = _DOC_META.search(source)
    if m:
        args = m.group(1)
        t = _TITLE_ARG.search(args)
        a = _AUTHOR_ARG.search(args)
        if t:
            title = t.group(1)
        if a:
            author = a.group(1)
    return title, author


# --------------------------------------------------------------------------- #
# Block parsing.
# --------------------------------------------------------------------------- #
_HEADING = re.compile(r"^(=+)\s+(.*)$")
_BULLET = re.compile(r"^(\s*)-\s+(.*)$")
_NUMBERED = re.compile(r"^(\s*)(?:\+|\d+\.)\s+(.*)$")


def parse(source: str) -> Document:
    """Parse Typst *source* into a :class:`Document`."""
    doc = Document()
    doc.title, doc.author = _extract_metadata(source)

    # 1. Pull fenced raw blocks out so their contents are never touched by the
    #    markup rules, replacing each with a placeholder line.
    raw_blocks: List[List[str]] = []

    def _stash_raw(match: re.Match) -> str:
        code = match.group(2)
        # Drop a single trailing newline that precedes the closing fence.
        if code.endswith("\n"):
            code = code[:-1]
        raw_blocks.append(code.split("\n"))
        return f"\n\x00RAW{len(raw_blocks) - 1}\x00\n"

    work = _RAW_FENCE.sub(_stash_raw, source)

    # 2. Strip comments (block first, then line).
    work = _BLOCK_COMMENT.sub("", work)
    work = _LINE_COMMENT.sub("", work)

    lines = work.split("\n")
    para_buf: List[str] = []

    def flush_para() -> None:
        if not para_buf:
            return
        # In Typst a single newline within a paragraph is a space; wrapped lines
        # are joined accordingly.  A line ending in a backslash forces a hard
        # break, which we model as a paragraph boundary.
        segments: List[str] = []
        current: List[str] = []
        for ln in para_buf:
            if ln.endswith("\\"):
                current.append(ln[:-1].rstrip())
                segments.append(" ".join(current))
                current = []
            else:
                current.append(ln)
        if current:
            segments.append(" ".join(current))
        para_buf.clear()
        for seg in segments:
            seg = seg.strip()
            if seg:
                doc.add(Paragraph(style=Style.NORMAL, runs=parse_inline(seg)))

    for line in lines:
        stripped = line.strip()

        # Raw-block placeholder.
        raw_match = re.match(r"^\x00RAW(\d+)\x00$", stripped)
        if raw_match:
            flush_para()
            for code_line in raw_blocks[int(raw_match.group(1))]:
                doc.add(Paragraph(style=Style.CODE, runs=[Run(code_line or "")]))
            continue

        # Blank line ends the current paragraph.
        if not stripped:
            flush_para()
            continue

        # Directive / function lines.
        if stripped.startswith("#"):
            flush_para()
            continue  # metadata already harvested; other directives are ignored

        # Headings.
        m = _HEADING.match(stripped)
        if m:
            flush_para()
            level = len(m.group(1))
            doc.add(Paragraph(style=Style.heading(level),
                              runs=parse_inline(m.group(2).strip())))
            continue

        # Bullet list item.
        m = _BULLET.match(line)
        if m:
            flush_para()
            indent = len(m.group(1)) // 2
            doc.add(Paragraph(style=Style.BULLET, indent_level=indent,
                              runs=parse_inline(m.group(2).strip())))
            continue

        # Numbered list item.
        m = _NUMBERED.match(line)
        if m:
            flush_para()
            indent = len(m.group(1)) // 2
            doc.add(Paragraph(style=Style.NUMBERED, indent_level=indent,
                              runs=parse_inline(m.group(2).strip())))
            continue

        # Otherwise accumulate into the current paragraph.
        para_buf.append(stripped)

    flush_para()
    _apply_list_markers(doc)
    return doc


_BULLETS = ["•", "◦", "–"]  # • ◦ –


def _apply_list_markers(doc: Document) -> None:
    """Prepend explicit bullet/number markers to list paragraphs.

    HWP can auto-number via paragraph headings, but explicit markers keep the
    output self-contained and deterministic across viewers.  Numbered counters
    reset whenever the list at a given indent level is interrupted.
    """
    counters: dict = {}
    prev_was_list = False
    for par in doc.paragraphs:
        if par.style == Style.BULLET:
            marker = _BULLETS[min(par.indent_level, len(_BULLETS) - 1)]
            par.runs.insert(0, Run(f"{marker} "))
            prev_was_list = True
        elif par.style == Style.NUMBERED:
            if not prev_was_list:
                counters.clear()
            counters[par.indent_level] = counters.get(par.indent_level, 0) + 1
            # Deeper levels restart once their parent advances.
            for lvl in list(counters):
                if lvl > par.indent_level:
                    del counters[lvl]
            par.runs.insert(0, Run(f"{counters[par.indent_level]}. "))
            prev_was_list = True
        else:
            counters.clear()
            prev_was_list = False
