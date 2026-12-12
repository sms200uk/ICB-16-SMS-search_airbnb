# Airbnb 다낭 숙소 데이터 수집 방법론

다낭 숙소 검색 화면이 받은 `StaysSearch` 응답을 Chrome 개발자 도구에서 JSON으로 복사했습니다. Python은 그 응답에서 숙소 목록 18건을 추출해 SQLite에 저장했습니다. 수집 조건은 **2026년 12월 23~27일, 성인 2명, 원화(KRW)**입니다. 한 행은 이 검색 조건에서 확인된 고유 숙소 한 곳입니다.

## 1. 개발자 도구에서 검색 응답 확보

1. Airbnb에서 다낭과 숙박 날짜, 인원을 설정합니다.
2. Chrome 개발자 도구의 **Network → Fetch/XHR**를 열고 검색 요청을 발생시킵니다.
3. `StaysSearch` 요청을 선택합니다. **Headers**에서 요청 URL과 POST 메서드를 확인하고, **Payload**에서 `operationName`, `variables`, `extensions.persistedQuery`를 확인합니다. 숙박 날짜와 인원은 `variables.staysSearchRequest.rawParams`에 들어 있습니다.
4. **Response** 탭의 전체 내용을 복사해 UTF-8 JSON 파일로 저장합니다. 이 응답에서 목록 카드 배열의 경로는 `data.presentation.staysSearch.results.searchResults`였습니다.

[collector.py](collector.py)의 `search_payload()`는 관찰한 요청 본문을 조립합니다. `remote_search()`는 `httpx.post()`로 본문을 전송한 뒤 HTTP 상태와 JSON 콘텐츠 유형을 검사하는 선택 경로입니다. 이번 18건은 브라우저에서 확보한 응답 파일을 가져와 검증했습니다. 자동 접근이 허용된 환경에서는 해당 POST 경로를 사용할 수 있습니다. [Airbnb 이용약관](https://www.airbnb.com/help/article/2857)

### 직접 확인한 개발자 도구 화면

#### 첫 번째 스크린샷 · Headers에서 POST 요청 확인

다낭 검색 결과가 왼쪽에 표시된 상태에서 **Network → Fetch/XHR**로 요청을 좁혔습니다. 요청 목록에서 `870a3712…`로 시작하는 항목을 선택한 뒤 **Headers → General**에서 다음 값을 확인했습니다.

| 개발자 도구 항목 | 확인한 내용 |
|---|---|
| Request URL 경로 | `/api/v3/StaysSearch/870a371253b0e096972a6fcd7615cb0e34c8e99d3f1361abed2a5abdc6b9b627` |
| URL 쿼리 파라미터 | `operationName=StaysSearch`, `locale=ko`, `currency=KRW` |
| Request Method | `POST` |
| Status Code | `200 OK` |

같은 요청의 **Payload** 탭에서 본문을 복사해 별도로 제공했습니다. 본문의 `operationName`은 `StaysSearch`였고, `extensions.persistedQuery`에는 버전 `1`과 URL 경로에 들어 있는 동일한 SHA-256 해시가 있었습니다. `variables`에는 `staysSearchRequest`와 `staysMapSearchRequestV2`가 있었으며 두 요청의 `rawParams`에서 `query=다낭`, `checkin=2026-12-23`, `checkout=2026-12-27`, `adults=2`를 확인했습니다. 목록 요청의 `itemsPerGrid` 값은 `18`이었습니다. 이 값들을 [`search_payload()`](collector.py#L29)에 반영했습니다.

#### 두 번째 스크린샷 · Response에서 숙소 데이터 확인

같은 해시의 요청을 선택한 채 **Response** 탭으로 이동했습니다. 오른쪽 응답 본문에서 JSON이 `data → presentation → staysSearch`로 시작하는 것을 확인하고 전체를 복사해 전달했습니다. 복사한 JSON 파일을 열어 그 아래의 `results → searchResults`에 목록 카드 **18개**가 들어 있음을 확인했습니다.

첫 번째 카드에서 `demandStayListing.id`로 숙소 ID를, `contextualPictures[0].picture`로 대표 이미지 주소를, `structuredDisplayPrice.primaryLine.price`로 총액을 확인했습니다. 응답의 첫 두 카드 총액 **₩286,183**, **₩319,252**는 왼쪽 검색 화면에 표시된 가격과 일치했습니다. 이 JSON 경로가 [`parse_search()`](collector.py#L84)에서 숙소 데이터를 추출하는 근거입니다.

## 2. Python으로 목록 파싱

핵심은 [`parse_search()`](collector.py#L84)입니다. JSON 객체를 순회해 `searchResults` 배열을 찾고, 각 카드에서 분석에 쓸 필드를 꺼냅니다. 다음은 실제 파서에서 목록 배열을 선택하는 부분입니다.

```python
arrays = [node["searchResults"] for node in walk(document.get("data"))
          if isinstance(node.get("searchResults"), list)]
if not arrays:
    raise ValueError("응답에서 searchResults 배열을 찾지 못했습니다.")
```

| 추출 필드 | 응답에서 읽는 위치와 처리 |
|---|---|
| 숙소 ID | `demandStayListing.id`의 Base64 값을 디코딩하고 `DemandStayListing:` 뒤의 숫자를 사용합니다. 같은 ID가 반복되면 첫 정상 카드를 사용합니다. |
| 숙소 제목과 유형 | `demandStayListing.description.name.localizedStringWithTranslationPreference`에서 실제 숙소 제목을 읽고, 카드의 `title`은 검색 화면의 숙소 유형 표기로 저장합니다. |
| 4박 총액 | `structuredDisplayPrice`에서 총액으로 표시된 가격을 찾습니다. 할인 가격 필드가 있으면 먼저 읽고, 통화 기호와 쉼표를 제거해 원 단위 정수로 저장합니다. |
| 평점과 후기 수 | `avgRatingLocalized`의 `4.98 (54)` 같은 문자열을 평점과 후기 수로 나눕니다. 확인할 수 없는 값은 결측으로 둡니다. |
| 대표 이미지와 원본 URL | `contextualPictures`에서 첫 번째 유효한 이미지 URL을 저장합니다. 원본 URL은 숫자 숙소 ID에 날짜와 인원을 붙여 만듭니다. |

GraphQL 오류가 들어 있거나 목록 구조를 찾을 수 없으면 오류를 내고 저장을 중단합니다. 목록이 들어 있지만 ID와 제목을 한 건도 읽을 수 없는 경우도 오류로 처리합니다.

## 3. SQLite 저장과 대시보드 연결

[`save_search()`](collector.py#L154)는 파싱 결과를 `data/stays.sqlite3`의 `stays` 테이블에 저장합니다. 숙소 ID가 기본 키이므로 같은 응답을 다시 가져오면 해당 ID의 레코드를 갱신합니다. 원본 응답 전체는 SQLite에 적재하지 않습니다.

```python
rows = parse_search(document)
with database(path) as conn:
    conn.executemany("INSERT OR REPLACE INTO stays VALUES (?,?)",
                     [(row["id"], json.dumps(row, ensure_ascii=False)) for row in rows])
```

Streamlit의 **상세 수집기 → 검색 결과 가져오기**에서 JSON을 업로드하면 같은 함수를 실행합니다. [Streamlit 앱](app.py)과 [marimo 노트북](notebook.py)은 모두 `load_stays()`로 이 테이블을 읽습니다.

프로젝트 폴더에서 CLI로도 가져올 수 있습니다.

```powershell
uv sync --python 3.12
uv run python collector.py --response stays-response.json
```

## 4. 체크박스로 선택한 숙소의 상세 수집

[Streamlit의 선택 로직](app.py#L116)은 체크된 숙소 ID를 모아 [`collect_detail()`](collector.py#L189)을 호출합니다. 저장한 상세 HTML의 파일명이 `숙소ID.html`이면 그 파일을 사용합니다. 자동 접근이 허용된 경우에는 같은 함수가 해당 숙소의 원본 URL에서 HTML을 가져올 수 있습니다.

[`parse_detail()`](collector.py#L178)은 Scrapling의 CSS 선택자로 HTML 메타데이터를 읽습니다. 예를 들어 아래 코드는 상세 페이지 제목과 설명을 추출합니다.

```python
page = Selector(html)
title = page.css('meta[property="og:title"]::attr(content)').get()
description = (page.css('meta[property="og:description"]::attr(content)').get()
               or page.css('meta[name="description"]::attr(content)').get())
```

대표 이미지도 `og:image`에서 읽습니다. 저장에 성공하면 `details` 테이블을 갱신하고, 시도 결과는 성공 여부와 관계없이 `attempts` 테이블에 기록합니다. 대시보드 제목 링크를 열면 목록에서 읽은 가격·평점과 저장된 상세 정보를 함께 조회할 수 있습니다.

## 5. 검증 범위와 결과

- 목록 카드 **18건**을 저장했고, 숙소 ID는 모두 고유했습니다.
- **18건 모두** 4박 총액, 대표 이미지 주소, 원본 링크가 있었습니다. 첫 두 카드의 **₩286,183**, **₩319,252**는 첨부 화면과 일치했습니다.
- 가격 중앙값은 **₩225,637.50**이었고 평점 및 후기 수는 각각 2건이 결측이었습니다. [데이터 프로파일](profile.md)
- 이번 분석 범위는 단일 응답의 목록 18건입니다. 페이지네이션은 실행하지 않았습니다.
- 상세 HTML 파싱과 시도 이력은 테스트 HTML로 확인했습니다. 이번 검색 응답에는 상세 원본 HTML이 없어 실제 상세 페이지 추출은 검증 대기 상태입니다.
