"""Structural validation of the Typst -> HWPX conversion.

Runnable with either ``pytest`` or ``python tests/test_convert.py``.
"""

import io
import os
import sys
import xml.dom.minidom as minidom
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typst2hwp import convert_string, parse  # noqa: E402
from typst2hwp.model import Style  # noqa: E402


REQUIRED_ENTRIES = {
    "mimetype",
    "version.xml",
    "Contents/content.hpf",
    "Contents/header.xml",
    "Contents/section0.xml",
    "settings.xml",
    "META-INF/container.xml",
    "META-INF/container.rdf",
    "META-INF/manifest.xml",
    "Preview/PrvText.txt",
}

SAMPLE = """\
#set document(title: "제목", author: "저자")

= 큰 제목

첫 문단입니다. *굵게* 와 _기울임_ 그리고 `코드` 를 포함합니다.
줄바꿈으로 이어진 두 번째 줄.

== 소제목

- 항목 하나
- 항목 둘

+ 첫째
+ 둘째

```python
print("hello")
```
"""


def _open(data: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(data))


def test_zip_structure():
    z = _open(convert_string(SAMPLE))
    assert z.testzip() is None
    names = z.namelist()
    assert names[0] == "mimetype", "mimetype must be the first entry"
    info = z.getinfo("mimetype")
    assert info.compress_type == zipfile.ZIP_STORED, "mimetype must be stored"
    assert z.read("mimetype") == b"application/hwp+zip"
    assert REQUIRED_ENTRIES.issubset(set(names))


def test_all_xml_wellformed():
    z = _open(convert_string(SAMPLE))
    for name in z.namelist():
        if name.endswith(".xml") or name.endswith(".hpf") or name.endswith(".rdf"):
            minidom.parseString(z.read(name))  # raises on malformed XML


def test_no_raw_newline_in_text_runs():
    z = _open(convert_string(SAMPLE))
    section = z.read("Contents/section0.xml").decode("utf-8")
    # Wrapped lines must be joined with spaces, never a literal newline in <hp:t>.
    import re

    for t in re.findall(r"<hp:t>(.*?)</hp:t>", section, re.DOTALL):
        assert "\n" not in t, "text runs must not contain raw newlines"


def test_metadata_and_content():
    z = _open(convert_string(SAMPLE))
    hpf = z.read("Contents/content.hpf").decode("utf-8")
    assert "<opf:title>제목</opf:title>" in hpf
    assert "저자" in hpf
    prv = z.read("Preview/PrvText.txt").decode("utf-8")
    assert "큰 제목" in prv
    assert "hello" in prv


def test_parser_styles():
    doc = parse(SAMPLE)
    styles = [p.style for p in doc.paragraphs]
    assert Style.HEADING1 in styles
    assert Style.HEADING2 in styles
    assert Style.BULLET in styles
    assert Style.NUMBERED in styles
    assert Style.CODE in styles
    assert doc.title == "제목"
    assert doc.author == "저자"


def test_inline_formatting():
    doc = parse("보통 *굵게* 보통 _기울임_ 끝 `코드`.")
    runs = doc.paragraphs[0].runs
    assert any(r.bold and r.text == "굵게" for r in runs)
    assert any(r.italic and r.text == "기울임" for r in runs)
    assert any(r.code and r.text == "코드" for r in runs)


def test_snake_case_not_italicised():
    # Underscores mid-word must not toggle emphasis.
    doc = parse("변수 이름은 my_var_name 입니다.")
    assert not any(r.italic for r in doc.paragraphs[0].runs)
    assert doc.paragraphs[0].plain_text == "변수 이름은 my_var_name 입니다."


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL  {fn.__name__}: {exc}")
        except Exception as exc:  # pragma: no cover
            failed += 1
            print(f"ERROR {fn.__name__}: {exc!r}")
    print(f"\n{len(fns) - failed}/{len(fns)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
