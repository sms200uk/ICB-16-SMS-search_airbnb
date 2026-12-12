# 다낭 숙소 탐색

검색 범위는 다낭, 2026년 12월 23일 체크인 ~ 27일 체크아웃, 성인 2명입니다. 가격은 응답에서 **총액으로 표시된 KRW 값**만 읽습니다. 한 응답에서 확인한 숙소를 ID별로 저장합니다.

## 실행

프로젝트 폴더에서 PowerShell로 실행합니다.

```powershell
uv sync --python 3.12
uv run streamlit run app.py
```

별도 터미널에서 marimo를 실행합니다.

```powershell
uv run marimo run notebook.py
```

## JSON 업로드 없는 자동 검색

앱 관리자가 사용 승인을 받은 숙소 검색 공급자를 연결하면 사이드바의 **검색 및 저장** 버튼이 활성화됩니다. Community Cloud에서는 앱의 Secrets에 아래 값들을 최상위 항목으로 설정합니다.

```toml
STAYS_SEARCH_FEED_URL = "https://example.org/stays/search"
STAYS_SEARCH_FEED_TOKEN = "공급자가 발급한 토큰"
```

토큰을 사용하지 않는 공급자라면 해당 항목을 생략합니다. 앱은 HTTPS GET 요청에 `country`, `city`, `checkin`, `checkout`, `adults`, `locale=ko`, `currency=KRW`를 전달합니다. 공급자나 연동 서버는 KRW 총액이 들어 있는 StaysSearch 호환 JSON을 반환해야 합니다. 공급 URL을 설정하기 전에는 저장된 결과를 조회하거나 파일 가져오기를 사용할 수 있습니다.

## 검색 결과와 상세 수집

1. 개발자 도구 Network에서 StaysSearch 요청의 **Response**를 JSON 파일로 저장합니다.
2. Streamlit의 **상세 수집기 → 검색 결과 가져오기**에서 파일을 업로드합니다. CLI에서도 같은 작업을 할 수 있습니다.

   ```powershell
   uv run python collector.py --response stays-response.json
   ```

3. 숙소 ID와 같은 이름으로 저장한 상세 HTML을 업로드합니다. 예를 들어 숙소 ID가 `12345`이면 파일 이름은 `12345.html`입니다. 체크박스로 숙소를 고르고 **선택 항목 상세 수집**을 누릅니다. 화면에 저장 건수와 시도 이력이 표시됩니다.
4. **숙소 목록**에서 이미지와 가격을 확인하고 제목을 눌러 저장한 상세 제목·설명·대표 이미지를 조회합니다. **Airbnb 원본** 링크는 같은 날짜와 인원으로 숙소 페이지를 엽니다.
5. **프로파일링 · EDA**와 marimo에서 SQLite의 같은 데이터를 확인합니다. marimo는 새로고침 주기를 설정해 변경을 반영할 수 있습니다.

Airbnb 이용약관이 자동 수집을 제한하므로 자동 접근이 허용된 환경에서만 **POST 검색 실행** 및 원격 상세 수집을 사용합니다. CLI에서 해당 옵션은 `uv run python collector.py --authorized-live`입니다. POST는 제공된 persisted query 해시와 Payload를 사용하며, 해시가 바뀌거나 서버가 요청을 거부하면 현재 Response JSON을 가져옵니다. 현재 검색기는 단일 응답을 처리합니다. [Airbnb 이용약관](https://www.airbnb.com/help/article/2857)

검색 결과와 상세 시도 이력은 `data/stays.sqlite3`에 저장됩니다. 원본 파일은 보관하지 않습니다. 목록 수집 전에는 첨부 스크린샷에서 전사한 4건을 표시합니다. 해당 표본에는 숙소 ID, 원본 URL과 이미지 주소가 없습니다.
