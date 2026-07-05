# typst2hwp

**Typst 마크업으로 작성한 문서를 한글(HWP)에서 열 수 있는 `.hwpx` 파일로 변환**하는
순수 Python 도구입니다. 외부 의존성이 없습니다 (표준 라이브러리만 사용).

## 왜 HWPX인가?

한글 워드프로세서의 파일 형식은 두 가지입니다.

| 형식 | 구조 | 생성 가능성 |
|------|------|-------------|
| `.hwp`  | 비공개 바이너리 복합 문서(OLE/CFBF) | ❌ 문서화되지 않아 현실적으로 생성 불가 |
| `.hwpx` | **공개 표준 OWPML** (ZIP + XML, EPUB/ODF 계열) | ✅ 결정적으로 생성 가능 |

따라서 이 도구는 **`.hwpx`** 를 생성합니다. 생성된 파일은 한컴오피스 한글에서 바로 열리며,
필요하면 한글에서 `다른 이름으로 저장` → `.hwp` 로 변환할 수 있습니다.

## 설치

```bash
pip install -e .
```

또는 설치 없이 저장소 루트에서 바로 모듈로 실행할 수 있습니다.

## 사용법

### 명령줄

```bash
typst2hwp examples/sample.typ -o out.hwpx
# 또는 설치 없이
python -m typst2hwp.cli examples/sample.typ -o out.hwpx
```

`-o` 를 생략하면 입력 파일명에서 확장자만 `.hwpx` 로 바꿔 저장합니다.

### 파이썬 API

```python
from typst2hwp import convert_file, convert_string

convert_file("thesis.typ", "thesis.hwpx")

data: bytes = convert_string("= 제목\n\n본문 *굵게*.")
```

## 지원하는 Typst 구문

| 구문 | Typst 예시 | 결과 |
|------|-----------|------|
| 제목/개요 | `= H1`, `== H2`, `=== H3`, `==== H4` | 개요 단계 스타일 |
| 문단 | 빈 줄로 구분된 텍스트 블록 | 본문 문단 |
| 굵게 | `*굵게*` | **굵게** |
| 기울임 | `_기울임_` | *기울임* |
| 인라인 코드 | `` `code` `` | 고정폭 |
| 인라인 수식 | `$ E = m c^2 $` | 기울임 텍스트로 표현 |
| 순서 없는 목록 | `- 항목` | `•` 글머리표 (들여쓰기로 중첩) |
| 순서 있는 목록 | `+ 항목` / `1. 항목` | 자동 번호 |
| 코드 블록 | ` ```lang … ``` ` | 고정폭 블록 |
| 강제 줄바꿈 | 줄 끝 `\` | 문단 분리 |
| 주석 | `// 줄`, `/* 블록 */` | 무시 |
| 메타데이터 | `#set document(title: "…", author: "…")` | 문서 제목/작성자 |

인식하지 못하는 `#…` 함수/지시문 줄은 렌더링하지 않고 건너뜁니다.

### 한계 (v0.1)

- Typst는 튜링 완전한 스크립트 언어입니다. 이 도구는 임의의 스크립트/함수 호출을 실행하지
  않고, **문서 지향 마크업의 실용적 부분집합**만 변환합니다.
- 표, 이미지, 각주, 참고문헌, 복잡한 수식 조판은 아직 지원하지 않습니다.
- 수식은 조판되지 않고 원본 텍스트를 기울임으로 표시합니다.

## 생성되는 HWPX 구조

OCF ZIP 컨테이너 안에 OWPML XML 이 들어갑니다.

```
mimetype                 "application/hwp+zip"  (첫 항목, 무압축 저장)
version.xml
Contents/content.hpf     패키지 매니페스트 + 메타데이터
Contents/header.xml      글꼴·글자/문단 속성·스타일 정의
Contents/section0.xml    본문 (쪽 설정 + 문단)
settings.xml
META-INF/container.xml    OCF 진입점
META-INF/container.rdf
META-INF/manifest.xml
Preview/PrvText.txt       텍스트 미리보기
```

글자/문단 속성 요소의 자식 순서는 한컴오피스가 생성한 실제 `.hwpx`(`sample/` 폴더)를
기준으로 OWPML 스키마 순서에 맞춰 정렬했습니다.

## 프로젝트 구조

```
typst2hwp/
  __init__.py     공개 API (convert_file, convert_string)
  model.py        형식 중립 문서 모델 (Document/Paragraph/Run/Style)
  parser.py       Typst 부분집합 → 문서 모델
  hwpx.py         문서 모델 → HWPX 패키지
  cli.py          명령줄 진입점
examples/sample.typ, sample.hwpx
tests/test_convert.py
```

## 테스트

```bash
python tests/test_convert.py     # 또는: pytest
```

ZIP 구조, 모든 XML 의 well-formedness, id 참조 무결성, 인라인 서식,
목록/제목 스타일 매핑을 검증합니다.

## 라이선스

MIT
