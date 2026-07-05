"""Render a :class:`~typst2hwp.model.Document` into a HWPX (``.hwpx``) package.

A HWPX file is an OCF ZIP container (same family as EPUB/ODF) holding OWPML XML:

    mimetype                     "application/hwp+zip"  (first, stored uncompressed)
    version.xml
    Contents/content.hpf         package manifest + metadata
    Contents/header.xml          fonts, char/para properties, styles
    Contents/section0.xml        the body (page setup + paragraphs)
    settings.xml
    META-INF/container.xml       OCF entry point
    META-INF/container.rdf
    META-INF/manifest.xml
    Preview/PrvText.txt          plain-text preview

The style/property ids emitted here are fixed and kept in sync with
:data:`STYLE_MAP` and :data:`INLINE_CHARPR`.
"""

from __future__ import annotations

import io
import zipfile
from typing import List

from .model import Document, Paragraph, Run, Style

# --------------------------------------------------------------------------- #
# Units.  HWPUNIT = 1/7200 inch for lengths; char height is in 1/100 pt.
# --------------------------------------------------------------------------- #
HWPUNIT_PER_MM = 7200.0 / 25.4


def mm(value: float) -> int:
    return round(value * HWPUNIT_PER_MM)


# A4 page geometry (210 x 297 mm) with typical academic margins.
PAGE_WIDTH = mm(210)
PAGE_HEIGHT = mm(297)
MARGIN_LEFT = mm(30)
MARGIN_RIGHT = mm(30)
MARGIN_TOP = mm(25)
MARGIN_BOTTOM = mm(20)
MARGIN_HEADER = mm(15)
MARGIN_FOOTER = mm(15)

# --------------------------------------------------------------------------- #
# XML namespace preamble shared by header.xml / section0.xml roots.
# --------------------------------------------------------------------------- #
_NS = (
    'xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" '
    'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
    'xmlns:hp10="http://www.hancom.co.kr/hwpml/2016/paragraph" '
    'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
    'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" '
    'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
    'xmlns:hhs="http://www.hancom.co.kr/hwpml/2011/history" '
    'xmlns:hm="http://www.hancom.co.kr/hwpml/2011/master-page" '
    'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:opf="http://www.idpf.org/2007/opf/" '
    'xmlns:ooxmlchart="http://www.hancom.co.kr/hwpml/2016/ooxmlchart" '
    'xmlns:hwpunitchar="http://www.hancom.co.kr/hwpml/2016/HwpUnitChar" '
    'xmlns:epub="http://www.idpf.org/2007/ops" '
    'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0"'
)

_XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>'


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _esc_attr(text: str) -> str:
    return _esc(text).replace('"', "&quot;")


# --------------------------------------------------------------------------- #
# Fixed id scheme.
# --------------------------------------------------------------------------- #
# Inline character properties keyed by Run.key() -> charPr id.
INLINE_CHARPR = {
    #  (bold, italic, code, sup, sub) : id
    (False, False, False, False, False): 0,   # normal
    (True, False, False, False, False): 1,    # bold
    (False, True, False, False, False): 2,    # italic
    (True, True, False, False, False): 3,     # bold + italic
    (False, False, True, False, False): 4,    # inline code
    (False, False, False, True, False): 5,    # superscript
    (False, False, False, False, True): 6,    # subscript
}

# Paragraph style -> (styleIDRef, paraPrIDRef, base charPrIDRef or None to use inline)
STYLE_MAP = {
    Style.NORMAL: (0, 0, None),
    Style.TITLE: (1, 1, 7),
    Style.HEADING1: (2, 2, 8),
    Style.HEADING2: (3, 3, 9),
    Style.HEADING3: (4, 4, 10),
    Style.HEADING4: (5, 5, 11),
    Style.BULLET: (6, 6, None),
    Style.NUMBERED: (7, 7, None),
    Style.CODE: (8, 8, 12),
    Style.QUOTE: (9, 9, None),
}


def _charpr_for_run(run: Run) -> int:
    key = run.key()
    if key in INLINE_CHARPR:
        return INLINE_CHARPR[key]
    # Fall back by priority: code > bold+italic > bold > italic > normal.
    if run.code:
        return 4
    if run.bold and run.italic:
        return 3
    if run.bold:
        return 1
    if run.italic:
        return 2
    return 0


# --------------------------------------------------------------------------- #
# header.xml construction.
# --------------------------------------------------------------------------- #
def _font_list(faces: List[str]) -> str:
    out = []
    for i, face in enumerate(faces):
        out.append(
            f'<hh:font id="{i}" face="{_esc_attr(face)}" type="TTF" isEmbedded="0">'
            f'<hh:typeInfo familyType="FCAT_UNKNOWN" weight="0" proportion="0" '
            f'contrast="0" strokeVariation="0" armStyle="0" letterform="0" '
            f'midline="0" xHeight="0"/></hh:font>'
        )
    return "".join(out)


def _fontfaces() -> str:
    # Per-language font tables.  Index 0 = serif, 1 = sans, 2 = monospace.
    hangul = ["함초롬바탕", "함초롬돋움", "함초롬돋움"]
    latin = ["Times New Roman", "Arial", "Consolas"]
    langs = [
        ("HANGUL", hangul),
        ("LATIN", latin),
        ("HANJA", hangul),
        ("JAPANESE", hangul),
        ("OTHER", latin),
        ("SYMBOL", latin),
        ("USER", latin),
    ]
    faces = []
    for lang, table in langs:
        faces.append(
            f'<hh:fontface lang="{lang}" fontCnt="{len(table)}">'
            f'{_font_list(table)}</hh:fontface>'
        )
    return f'<hh:fontfaces itemCnt="{len(langs)}">{"".join(faces)}</hh:fontfaces>'


def _borderfills() -> str:
    def bf(idx: int) -> str:
        return (
            f'<hh:borderFill id="{idx}" threeD="0" shadow="0" centerLine="NONE" '
            f'breakCellSeparateLine="0">'
            f'<hh:slash type="NONE" Crooked="0" isCounter="0"/>'
            f'<hh:backSlash type="NONE" Crooked="0" isCounter="0"/>'
            f'<hh:leftBorder type="NONE" width="0.1 mm" color="#000000"/>'
            f'<hh:rightBorder type="NONE" width="0.1 mm" color="#000000"/>'
            f'<hh:topBorder type="NONE" width="0.1 mm" color="#000000"/>'
            f'<hh:bottomBorder type="NONE" width="0.1 mm" color="#000000"/>'
            f'<hh:diagonal type="SOLID" width="0.1 mm" color="#000000"/>'
            f'</hh:borderFill>'
        )
    return f'<hh:borderFills itemCnt="2">{bf(1)}{bf(2)}</hh:borderFills>'


def _charpr(
    idx: int,
    height: int,
    hangul_font: int,
    latin_font: int,
    *,
    bold: bool = False,
    italic: bool = False,
    textcolor: str = "#000000",
    sup: bool = False,
    sub: bool = False,
) -> str:
    # OWPML CharShape child order: fontRef, ratio, spacing, relSz, offset,
    # italic?, bold?, underline, strikeout, outline, shadow, supscript?, subscript?
    emph = ""
    if italic:
        emph += "<hh:italic/>"
    if bold:
        emph += "<hh:bold/>"
    scripts = ""
    if sup:
        scripts += "<hh:supscript/>"
    if sub:
        scripts += "<hh:subscript/>"
    return (
        f'<hh:charPr id="{idx}" height="{height}" textColor="{textcolor}" '
        f'shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" '
        f'borderFillIDRef="2">'
        f'<hh:fontRef hangul="{hangul_font}" latin="{latin_font}" hanja="{hangul_font}" '
        f'japanese="{hangul_font}" other="{latin_font}" symbol="{latin_font}" user="{latin_font}"/>'
        f'<hh:ratio hangul="100" latin="100" hanja="100" japanese="100" other="100" symbol="100" user="100"/>'
        f'<hh:spacing hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/>'
        f'<hh:relSz hangul="100" latin="100" hanja="100" japanese="100" other="100" symbol="100" user="100"/>'
        f'<hh:offset hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/>'
        f'{emph}'
        f'<hh:underline type="NONE" shape="SOLID" color="#000000"/>'
        f'<hh:strikeout shape="NONE" color="#000000"/>'
        f'<hh:outline type="NONE"/>'
        f'<hh:shadow type="NONE" color="#C0C0C0" offsetX="10" offsetY="10"/>'
        f'{scripts}'
        f'</hh:charPr>'
    )


# Point size (pt) -> HWPUNIT height (1/100 pt).
def _pt(v: float) -> int:
    return round(v * 100)


def _char_properties() -> str:
    serif, sans, mono = 0, 1, 2
    items = [
        _charpr(0, _pt(10.5), serif, 0),                       # normal
        _charpr(1, _pt(10.5), serif, 0, bold=True),            # bold
        _charpr(2, _pt(10.5), serif, 0, italic=True),          # italic
        _charpr(3, _pt(10.5), serif, 0, bold=True, italic=True),
        _charpr(4, _pt(10.0), sans, mono),                     # inline code
        _charpr(5, _pt(10.5), serif, 0, sup=True),             # superscript
        _charpr(6, _pt(10.5), serif, 0, sub=True),             # subscript
        _charpr(7, _pt(22.0), sans, 1, bold=True),             # title
        _charpr(8, _pt(16.0), sans, 1, bold=True),             # heading1
        _charpr(9, _pt(14.0), sans, 1, bold=True),             # heading2
        _charpr(10, _pt(12.0), sans, 1, bold=True),            # heading3
        _charpr(11, _pt(11.0), sans, 1, bold=True),            # heading4
        _charpr(12, _pt(9.5), sans, mono),                     # code block
    ]
    return f'<hh:charProperties itemCnt="{len(items)}">{"".join(items)}</hh:charProperties>'


def _tab_properties() -> str:
    return (
        '<hh:tabProperties itemCnt="1">'
        '<hh:tabPr id="0" autoTabLeft="0" autoTabRight="0"/>'
        '</hh:tabProperties>'
    )


def _numberings() -> str:
    heads = "".join(
        f'<hh:paraHead start="1" level="{lvl}" align="LEFT" useInstWidth="1" '
        f'autoIndent="1" widthAdjust="0" textOffsetType="PERCENT" textOffset="50" '
        f'numFormat="DIGIT" charPrIDRef="4294967295" checkable="0">^{lvl}.</hh:paraHead>'
        for lvl in range(1, 8)
    )
    return (
        '<hh:numberings itemCnt="1">'
        f'<hh:numbering id="1" start="0">{heads}</hh:numbering>'
        '</hh:numberings>'
    )


def _parapr(
    idx: int,
    align: str,
    *,
    line_spacing: int = 160,
    margin_left: int = 0,
    indent: int = 0,
    space_prev: int = 0,
    space_next: int = 0,
    keep_with_next: int = 0,
) -> str:
    margin_block = (
        '<hh:margin>'
        f'<hc:intent value="{indent}" unit="HWPUNIT"/>'
        f'<hc:left value="{margin_left}" unit="HWPUNIT"/>'
        '<hc:right value="0" unit="HWPUNIT"/>'
        f'<hc:prev value="{space_prev}" unit="HWPUNIT"/>'
        f'<hc:next value="{space_next}" unit="HWPUNIT"/>'
        '</hh:margin>'
        f'<hh:lineSpacing type="PERCENT" value="{line_spacing}" unit="HWPUNIT"/>'
    )
    # Wrap in the HwpUnitChar compatibility switch, matching native Hangul output.
    margin = (
        '<hp:switch>'
        '<hp:case hp:required-namespace='
        '"http://www.hancom.co.kr/hwpml/2016/HwpUnitChar">'
        f'{margin_block}'
        '</hp:case>'
        f'<hp:default>{margin_block}</hp:default>'
        '</hp:switch>'
    )
    return (
        f'<hh:paraPr id="{idx}" tabPrIDRef="0" condense="0" fontLineHeight="0" '
        f'snapToGrid="1" suppressLineNumbers="0" checked="0" textDir="LTR">'
        f'<hh:align horizontal="{align}" vertical="BASELINE"/>'
        f'<hh:heading type="NONE" idRef="0" level="0"/>'
        f'<hh:breakSetting breakLatinWord="KEEP_WORD" breakNonLatinWord="BREAK_WORD" '
        f'widowOrphan="0" keepWithNext="{keep_with_next}" keepLines="0" '
        f'pageBreakBefore="0" lineWrap="BREAK"/>'
        f'<hh:autoSpacing eAsianEng="0" eAsianNum="0"/>'
        f'{margin}'
        f'<hh:border borderFillIDRef="2" offsetLeft="0" offsetRight="0" offsetTop="0" '
        f'offsetBottom="0" connect="0" ignoreMargin="0"/>'
        f'</hh:paraPr>'
    )


def _para_properties() -> str:
    items = [
        _parapr(0, "JUSTIFY", space_next=mm(1)),                       # normal
        _parapr(1, "CENTER", line_spacing=150, space_next=mm(6),
                keep_with_next=1),                                     # title
        _parapr(2, "LEFT", space_prev=mm(6), space_next=mm(2),
                keep_with_next=1),                                     # heading1
        _parapr(3, "LEFT", space_prev=mm(4), space_next=mm(2),
                keep_with_next=1),                                     # heading2
        _parapr(4, "LEFT", space_prev=mm(3), space_next=mm(1),
                keep_with_next=1),                                     # heading3
        _parapr(5, "LEFT", space_prev=mm(2), space_next=mm(1),
                keep_with_next=1),                                     # heading4
        _parapr(6, "LEFT", margin_left=mm(8), indent=-mm(4)),         # bullet
        _parapr(7, "LEFT", margin_left=mm(8), indent=-mm(4)),         # numbered
        _parapr(8, "LEFT", line_spacing=130),                         # code
        _parapr(9, "JUSTIFY", margin_left=mm(10)),                    # quote
    ]
    return f'<hh:paraProperties itemCnt="{len(items)}">{"".join(items)}</hh:paraProperties>'


def _styles() -> str:
    # (id, name, engName, paraPrIDRef, charPrIDRef)
    defs = [
        (0, "바탕글", "Normal", 0, 0),
        (1, "제목", "Title", 1, 7),
        (2, "개요 1", "Heading 1", 2, 8),
        (3, "개요 2", "Heading 2", 3, 9),
        (4, "개요 3", "Heading 3", 4, 10),
        (5, "개요 4", "Heading 4", 5, 11),
        (6, "글머리표", "Bullet", 6, 0),
        (7, "번호목록", "Numbered", 7, 0),
        (8, "코드", "Code", 8, 12),
        (9, "인용", "Quote", 9, 0),
    ]
    items = "".join(
        f'<hh:style id="{i}" type="PARA" name="{_esc_attr(name)}" '
        f'engName="{_esc_attr(eng)}" paraPrIDRef="{pp}" charPrIDRef="{cp}" '
        f'nextStyleIDRef="{0 if i in (1, 2, 3, 4, 5) else i}" langID="1042" lockForm="0"/>'
        for i, name, eng, pp, cp in defs
    )
    return f'<hh:styles itemCnt="{len(defs)}">{items}</hh:styles>'


def build_header_xml() -> str:
    ref_list = (
        "<hh:refList>"
        f"{_fontfaces()}"
        f"{_borderfills()}"
        f"{_char_properties()}"
        f"{_tab_properties()}"
        f"{_numberings()}"
        f"{_para_properties()}"
        f"{_styles()}"
        "</hh:refList>"
    )
    return (
        f'{_XML_DECL}<hh:head {_NS} version="1.5" secCnt="1">'
        '<hh:beginNum page="1" footnote="1" endnote="1" pic="1" tbl="1" equation="1"/>'
        f'{ref_list}'
        '<hh:compatibleDocument targetProgram="HWP201X">'
        '<hh:layoutCompatibility/></hh:compatibleDocument>'
        '</hh:head>'
    )


# --------------------------------------------------------------------------- #
# section0.xml construction.
# --------------------------------------------------------------------------- #
def _sec_pr() -> str:
    return (
        '<hp:secPr id="" textDirection="HORIZONTAL" spaceColumns="1134" '
        'tabStop="8000" tabStopVal="4000" tabStopUnit="HWPUNIT" outlineShapeIDRef="1" '
        'memoShapeIDRef="0" textVerticalWidthHead="0" masterPageCnt="0">'
        '<hp:grid lineGrid="0" charGrid="0" wonggojiFormat="0" strtnum="0"/>'
        '<hp:startNum pageStartsOn="BOTH" page="0" pic="0" tbl="0" equation="0"/>'
        '<hp:visibility hideFirstHeader="0" hideFirstFooter="0" '
        'hideFirstMasterPage="0" border="SHOW_ALL" fill="SHOW_ALL" '
        'hideFirstPageNum="0" hideFirstEmptyLine="0" showLineNumber="0"/>'
        '<hp:lineNumberShape restartType="0" countBy="0" distance="0" startNumber="0"/>'
        f'<hp:pagePr landscape="WIDELY" width="{PAGE_WIDTH}" height="{PAGE_HEIGHT}" '
        'gutterType="LEFT_ONLY">'
        f'<hp:margin header="{MARGIN_HEADER}" footer="{MARGIN_FOOTER}" gutter="0" '
        f'left="{MARGIN_LEFT}" right="{MARGIN_RIGHT}" top="{MARGIN_TOP}" '
        f'bottom="{MARGIN_BOTTOM}"/>'
        '</hp:pagePr>'
        '<hp:footNotePr>'
        '<hp:autoNumFormat type="DIGIT" userChar="" prefixChar="" suffixChar=")" supscript="0"/>'
        '<hp:noteLine length="-1" type="SOLID" width="0.12 mm" color="#000000"/>'
        '<hp:noteSpacing betweenNotes="283" belowLine="567" aboveLine="850"/>'
        '<hp:numbering type="CONTINUOUS" newNum="1"/>'
        '<hp:placement place="EACH_COLUMN" beneathText="0"/>'
        '</hp:footNotePr>'
        '<hp:endNotePr>'
        '<hp:autoNumFormat type="DIGIT" userChar="" prefixChar="" suffixChar=")" supscript="0"/>'
        '<hp:noteLine length="14692344" type="SOLID" width="0.12 mm" color="#000000"/>'
        '<hp:noteSpacing betweenNotes="0" belowLine="567" aboveLine="850"/>'
        '<hp:numbering type="CONTINUOUS" newNum="1"/>'
        '<hp:placement place="END_OF_DOCUMENT" beneathText="0"/>'
        '</hp:endNotePr>'
        '<hp:pageBorderFill type="BOTH" borderFillIDRef="1" textBorder="PAPER" '
        'headerInside="0" footerInside="0" fillArea="PAPER">'
        '<hp:offset left="1417" right="1417" top="1417" bottom="1417"/>'
        '</hp:pageBorderFill>'
        '</hp:secPr>'
    )


def _render_run(run: Run) -> str:
    charpr = _charpr_for_run(run)
    return f'<hp:run charPrIDRef="{charpr}"><hp:t>{_esc(run.text)}</hp:t></hp:run>'


def _render_paragraph(par: Paragraph, para_id: int, first: bool) -> str:
    style_id, parapr_id, base_charpr = STYLE_MAP.get(par.style, STYLE_MAP[Style.NORMAL])

    inner = []
    if first:
        # The section properties live inside the first paragraph's first run.
        inner.append(f'<hp:run charPrIDRef="0">{_sec_pr()}</hp:run>')

    if base_charpr is not None:
        # Heading/title/code paragraphs: one run using the style's base char props.
        text = "".join(r.text for r in par.runs)
        inner.append(
            f'<hp:run charPrIDRef="{base_charpr}"><hp:t>{_esc(text)}</hp:t></hp:run>'
        )
    elif par.runs:
        for run in par.runs:
            inner.append(_render_run(run))
    else:
        inner.append('<hp:run charPrIDRef="0"><hp:t></hp:t></hp:run>')

    return (
        f'<hp:p id="{para_id}" paraPrIDRef="{parapr_id}" styleIDRef="{style_id}" '
        f'pageBreak="0" columnBreak="0" merged="0">{"".join(inner)}</hp:p>'
    )


def build_section_xml(doc: Document) -> str:
    paragraphs = doc.paragraphs or [Paragraph(style=Style.NORMAL, runs=[Run("")])]
    body = []
    for i, par in enumerate(paragraphs):
        body.append(_render_paragraph(par, i, first=(i == 0)))
    return f'{_XML_DECL}<hs:sec {_NS}>{"".join(body)}</hs:sec>'


# --------------------------------------------------------------------------- #
# Package-level files.
# --------------------------------------------------------------------------- #
def build_content_hpf(doc: Document) -> str:
    title = _esc(doc.title or "")
    author = _esc(doc.author or "")
    return (
        f'{_XML_DECL}<opf:package '
        'xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" '
        'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
        'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
        'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" '
        'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
        'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:opf="http://www.idpf.org/2007/opf/" '
        'version="" unique-identifier="" id="">'
        '<opf:metadata>'
        f'<opf:title>{title}</opf:title>'
        '<opf:language>ko</opf:language>'
        f'<opf:meta name="creator" content="text">{author}</opf:meta>'
        '</opf:metadata>'
        '<opf:manifest>'
        '<opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
        '<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/>'
        '<opf:item id="settings" href="settings.xml" media-type="application/xml"/>'
        '</opf:manifest>'
        '<opf:spine>'
        '<opf:itemref idref="header" linear="yes"/>'
        '<opf:itemref idref="section0" linear="yes"/>'
        '</opf:spine>'
        '</opf:package>'
    )


VERSION_XML = (
    f'{_XML_DECL}<hv:HCFVersion '
    'xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" '
    'tagetApplication="WORDPROCESSOR" major="5" minor="1" micro="1" '
    'buildNumber="0" os="1" xmlVersion="1.5" application="typst2hwp" '
    'appVersion="0.1.0"/>'
)

CONTAINER_XML = (
    f'{_XML_DECL}<ocf:container '
    'xmlns:ocf="urn:oasis:names:tc:opendocument:xmlns:container" '
    'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf">'
    '<ocf:rootfiles>'
    '<ocf:rootfile full-path="Contents/content.hpf" '
    'media-type="application/hwpml-package+xml"/>'
    '<ocf:rootfile full-path="Preview/PrvText.txt" media-type="text/plain"/>'
    '<ocf:rootfile full-path="META-INF/container.rdf" media-type="application/rdf+xml"/>'
    '</ocf:rootfiles>'
    '</ocf:container>'
)

CONTAINER_RDF = (
    f'{_XML_DECL}<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    '<rdf:Description rdf:about="">'
    '<ns0:hasPart xmlns:ns0="http://www.hancom.co.kr/hwpml/2016/meta/pkg#" '
    'rdf:resource="Contents/header.xml"/></rdf:Description>'
    '<rdf:Description rdf:about="Contents/header.xml">'
    '<rdf:type rdf:resource="http://www.hancom.co.kr/hwpml/2016/meta/pkg#HeaderFile"/>'
    '</rdf:Description>'
    '<rdf:Description rdf:about="">'
    '<ns0:hasPart xmlns:ns0="http://www.hancom.co.kr/hwpml/2016/meta/pkg#" '
    'rdf:resource="Contents/section0.xml"/></rdf:Description>'
    '<rdf:Description rdf:about="Contents/section0.xml">'
    '<rdf:type rdf:resource="http://www.hancom.co.kr/hwpml/2016/meta/pkg#SectionFile"/>'
    '</rdf:Description>'
    '<rdf:Description rdf:about="">'
    '<rdf:type rdf:resource="http://www.hancom.co.kr/hwpml/2016/meta/pkg#Document"/>'
    '</rdf:Description></rdf:RDF>'
)

MANIFEST_XML = (
    f'{_XML_DECL}<odf:manifest '
    'xmlns:odf="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"/>'
)

SETTINGS_XML = (
    f'{_XML_DECL}<ha:HWPApplicationSetting '
    'xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" '
    'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0">'
    '<ha:CaretPosition listIDRef="0" paraIDRef="0" pos="0"/>'
    '</ha:HWPApplicationSetting>'
)


def build_prv_text(doc: Document) -> str:
    return doc.plain_text


# --------------------------------------------------------------------------- #
# Assembly.
# --------------------------------------------------------------------------- #
def build_hwpx_bytes(doc: Document) -> bytes:
    """Return the full byte content of a ``.hwpx`` package for *doc*."""
    files = {
        "version.xml": VERSION_XML,
        "Contents/content.hpf": build_content_hpf(doc),
        "Contents/header.xml": build_header_xml(),
        "Contents/section0.xml": build_section_xml(doc),
        "settings.xml": SETTINGS_XML,
        "META-INF/container.xml": CONTAINER_XML,
        "META-INF/container.rdf": CONTAINER_RDF,
        "META-INF/manifest.xml": MANIFEST_XML,
        "Preview/PrvText.txt": build_prv_text(doc),
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # OCF requires 'mimetype' to be the first entry and stored uncompressed.
        mime = zipfile.ZipInfo("mimetype")
        mime.compress_type = zipfile.ZIP_STORED
        zf.writestr(mime, "application/hwp+zip")
        for name, content in files.items():
            zf.writestr(name, content.encode("utf-8"))
    return buf.getvalue()


def write_hwpx(doc: Document, output_path: str) -> None:
    with open(output_path, "wb") as fh:
        fh.write(build_hwpx_bytes(doc))
