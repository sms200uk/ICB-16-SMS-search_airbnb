import argparse
import base64
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx
from scrapling import Selector

BASE = "https://www.airbnb.co.kr"
HASH = "870a371253b0e096972a6fcd7615cb0e34c8e99d3f1361abed2a5abdc6b9b627"
CHECKIN, CHECKOUT = "2026-12-23", "2026-12-27"
FLAGS = """upfront_pricing_enabled feed_map_decouple_m11_treatment
recommended_amenities_2024_treatment_b filter_redesign_2024_treatment
filter_reordering_2024_roomtype_treatment p2_category_bar_removal_treatment
selected_filters_2024_treatment recommended_filters_2024_treatment_b
m13_search_input_phase2_treatment m13_search_input_services_enabled
m13_2025_experiences_p2_treatment homes_p25_refresh_2025_treatment""".split()
PARAMS = dict(acpId="fbf348f4-c71b-4922-8e87-3e4fbd8d9762", adults="2", cdnCacheSafe="false",
              checkin=CHECKIN, checkout=CHECKOUT, datePickerType="calendar",
              placeId="ChIJEyolkscZQjERBn5yhkvL8B0", query="다낭", refinementPaths="/homes",
              screenSize="large", tabId="home_tab", version="1.8.8")
DB = Path(__file__).with_name("data") / "stays.sqlite3"


@dataclass(frozen=True)
class Search:
    country: str = "베트남"
    city: str = "다낭"
    checkin: str = CHECKIN
    checkout: str = CHECKOUT
    adults: int = 2

    def __post_init__(self):
        if not self.country or not self.city or not 1 <= self.adults <= 16:
            raise ValueError("국가, 도시, 성인 인원을 확인해 주세요.")
        if self.nights < 1:
            raise ValueError("체크아웃은 체크인보다 늦어야 합니다.")

    @property
    def nights(self):
        return (date.fromisoformat(self.checkout) - date.fromisoformat(self.checkin)).days

    @property
    def path(self):
        if self == Search():
            return DB
        identity = dict(asdict(self), country=self.country.casefold(), city=self.city.casefold())
        digest = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return DB.parent / "searches" / f"{digest}.sqlite3"

    @property
    def room_params(self):
        return dict(check_in=self.checkin, check_out=self.checkout, adults=self.adults)


def search_payload(search=None, *, place_id="", acp_id=""):
    params = PARAMS.copy()
    search_type = "autocomplete_click"
    if search is not None:
        params.update(checkin=search.checkin, checkout=search.checkout, adults=str(search.adults))
        if (search.country, search.city) != ("베트남", "다낭") or place_id or acp_id:
            params.pop("placeId")
            params.pop("acpId")
            params["query"] = f"{search.city}, {search.country}"
            search_type = "manual_search"
            if place_id:
                params["placeId"] = place_id
            if acp_id:
                params["acpId"] = acp_id
            if place_id and acp_id:
                params["query"] = search.city
                search_type = "autocomplete_click"
    common = dict(metadataOnly=False, requestedPageType="STAYS_SEARCH",
                  searchType=search_type, treatmentFlags=FLAGS)
    filters = lambda params: [dict(filterName=k, filterValues=[v]) for k, v in params.items()]
    return dict(operationName="StaysSearch", extensions=dict(persistedQuery=dict(version=1, sha256Hash=HASH)),
                variables=dict(staysMapSearchRequestV2=dict(common, rawParams=filters(params)),
                               staysSearchRequest=dict(common, maxMapItems=9999,
                                                       rawParams=filters(dict(params, itemsPerGrid="18")))))


def remote_search(search=None, *, place_id="", acp_id=""):
    response = httpx.post(f"{BASE}/api/v3/StaysSearch/{HASH}",
                          params=dict(operationName="StaysSearch", locale="ko", currency="KRW"),
                          json=search_payload(search, place_id=place_id, acp_id=acp_id), timeout=20)
    response.raise_for_status()
    if "json" not in response.headers.get("content-type", ""):
        raise ValueError("검색 응답이 JSON이 아닙니다.")
    return response.json()


def fetch_search_feed(search):
    """Retrieve a StaysSearch-shaped response from an operator-configured data provider."""
    endpoint = os.environ.get("STAYS_SEARCH_FEED_URL", "").strip()
    parts = urlsplit(endpoint)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("관리자가 승인된 HTTPS 검색 공급 URL을 설정해야 합니다.")
    token = os.environ.get("STAYS_SEARCH_FEED_TOKEN", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    filters = dict(asdict(search), locale="ko", currency="KRW")
    try:
        response = httpx.get(endpoint, params=filters, headers=headers, timeout=20, follow_redirects=False)
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise ValueError(f"검색 공급자가 HTTP {error.response.status_code}를 반환했습니다.") from error
    except httpx.RequestError as error:
        raise ValueError("검색 공급자에 연결하지 못했습니다.") from error
    if "json" not in response.headers.get("content-type", "").lower():
        raise ValueError("검색 공급자가 JSON 응답을 반환하지 않았습니다.")
    return response.json()


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def room_id(value):
    value = str(value or "")
    if value.isascii() and value.isdigit():
        return value
    try:
        decoded = base64.b64decode(value + "=" * (-len(value) % 4), validate=True).decode()
    except (ValueError, UnicodeError):
        return None
    match = re.fullmatch(r"(?:StayListing|DemandStayListing|Listing):(\d+)", decoded)
    return match[1] if match else None


def image_url(value):
    if not isinstance(value, str):
        return None
    parts = urlsplit(value)
    if parts.scheme == "https" and parts.hostname in {"a0.muscache.com", "a1.muscache.com", "a2.muscache.com"}:
        return value
    return None


def first_text(*values):
    return next((value for value in values if isinstance(value, str) and value.strip()), "")


def parse_search(document, search=Search()):
    if not isinstance(document, dict) or document.get("errors"):
        raise ValueError("GraphQL 오류가 있거나 예상한 응답 객체가 아닙니다.")
    arrays = [node["searchResults"] for node in walk(document.get("data"))
              if isinstance(node.get("searchResults"), list)]
    if not arrays:
        raise ValueError("응답에서 searchResults 배열을 찾지 못했습니다.")
    rows = {}
    for group in arrays:
        for item in group:
            if not isinstance(item, dict):
                continue
            listing = item.get("listing") or item.get("demandStayListing") or {}
            if not isinstance(listing, dict):
                continue
            key = room_id(listing.get("id") or listing.get("listingId") or item.get("listingId"))
            if not key:
                continue
            description = listing.get("description") or {}
            localized_name = description.get("name") or {} if isinstance(description, dict) else {}
            display_name = (localized_name.get("localizedStringWithTranslationPreference")
                            if isinstance(localized_name, dict) else localized_name)
            title = first_text(display_name, item.get("nameLocalized"), listing.get("name"),
                               item.get("name"), item.get("title"), listing.get("title"))
            if not title:
                continue
            pricing = item.get("structuredDisplayPrice") or {}
            total = None
            for line in walk(pricing):
                label = " ".join(str(line.get(k) or "") for k in ("accessibilityLabel", "qualifier", "description"))
                if "총액" in label or "total" in label.lower():
                    price = first_text(line.get("discountedPrice"), line.get("price"), line.get("accessibilityLabel"))
                    match = re.search(r"(?:₩|KRW\s*)([\d,]+)", price)
                    if match:
                        total = int(match[1].replace(",", ""))
                        break
            reviews = first_text(item.get("avgRatingLocalized"), listing.get("avgRatingLocalized"))
            rating_match = re.search(r"(?<![\d.])[0-5](?:\.\d+)?(?![\d.])", reviews)
            count_match = re.search(r"\(([\d,]+)\)", reviews)
            photos = [url for node in walk([item.get("contextualPictures"), listing.get("contextualPictures"),
                                            listing.get("photos")])
                      if (url := image_url(node.get("picture") or node.get("pictureUrl") or node.get("url")))]
            rows.setdefault(key, dict(id=key, title=title, category=first_text(item.get("title"), listing.get("roomType")),
                                      total_krw=total, rating=float(rating_match[0]) if rating_match else None,
                                      reviews=int(count_match[1].replace(",", "")) if count_match else None,
                                      image=photos[0] if photos else None,
                                      url=f"{BASE}/rooms/{key}?{urlencode(search.room_params)}"))
    if not rows and any(arrays):
        raise ValueError("결과는 있으나 숙소 ID와 제목을 해석하지 못했습니다.")
    return list(rows.values())


@contextmanager
def database(path=DB):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS stays(id TEXT PRIMARY KEY, record TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS details(id TEXT PRIMARY KEY, record TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts(
            id INTEGER PRIMARY KEY, stay_id TEXT NOT NULL, status TEXT NOT NULL,
            message TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        """)
        with conn:
            yield conn
    finally:
        conn.close()


def save_search(document, path=None, *, search=Search()):
    rows = parse_search(document, search)
    with database(search.path if path is None else path) as conn:
        conn.executemany("INSERT OR REPLACE INTO stays VALUES (?,?)",
                         [(row["id"], json.dumps(row, ensure_ascii=False)) for row in rows])
    return len(rows)


def load_stays(path=DB):
    with database(path) as conn:
        return [json.loads(record) for (record,) in conn.execute("SELECT record FROM stays ORDER BY rowid")]


def read_detail(key, path=DB):
    with database(path) as conn:
        row = conn.execute("SELECT record FROM details WHERE id=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def history(path=DB):
    with database(path) as conn:
        return conn.execute("SELECT stay_id,status,message,created_at FROM attempts ORDER BY id DESC").fetchall()


def parse_detail(html):
    page = Selector(html)
    title = page.css('meta[property="og:title"]::attr(content)').get()
    description = (page.css('meta[property="og:description"]::attr(content)').get()
                   or page.css('meta[name="description"]::attr(content)').get())
    image = image_url(page.css('meta[property="og:image"]::attr(content)').get())
    if not title or not (description or image) or re.match(r"^(Airbnb|에어비앤비)(\s*[:|–-]|$)", title, re.I):
        raise ValueError("숙소 상세 메타데이터를 확인할 수 없습니다.")
    return dict(title=title, description=description, image=image)


def collect_detail(row, html=None, path=DB):
    key = row["id"]
    try:
        if html is None:
            url = f"{BASE}/rooms/{key}"
            if room_id(key) != key:
                raise ValueError("원본 숙소 ID가 필요합니다.")
            room_params = dict(parse_qsl(urlsplit(row.get("url") or "").query)) or Search().room_params
            response = httpx.get(url, params=room_params,
                                 timeout=20, follow_redirects=False)
            response.raise_for_status()
            if "text/html" not in response.headers.get("content-type", ""):
                raise ValueError("상세 응답이 HTML이 아닙니다.")
            html = response.text
        detail = parse_detail(html)
        with database(path) as conn:
            conn.execute("INSERT OR REPLACE INTO details VALUES (?,?)",
                         (key, json.dumps(detail, ensure_ascii=False)))
            conn.execute("INSERT INTO attempts(stay_id,status,message) VALUES (?,?,?)",
                         (key, "완료", "숙소 상세 저장"))
        return True
    except (ValueError, httpx.HTTPError) as error:
        with database(path) as conn:
            conn.execute("INSERT INTO attempts(stay_id,status,message) VALUES (?,?,?)",
                         (key, "실패", str(error)))
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="StaysSearch 응답 수집 및 저장")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--response", type=Path)
    source.add_argument("--authorized-live", action="store_true", help="자동 접근이 허용된 경우 POST 실행")
    args = parser.parse_args()
    document = remote_search() if args.authorized_live else json.loads(args.response.read_text(encoding="utf-8-sig"))
    print(f"{save_search(document)}개 숙소 저장")
