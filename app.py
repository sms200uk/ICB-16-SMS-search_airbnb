import json
import os
import time
from dataclasses import asdict
from datetime import date
from urllib.parse import urlencode

import altair as alt
import httpx
import streamlit as st

from analysis_data import analyze, preview, won
from collector import Search, collect_detail, fetch_search_feed, history, load_stays, read_detail, save_search

st.set_page_config(page_title="Airbnb 숙소 탐색", page_icon="🏝️", layout="wide")
st.html("""<style>
.block-container {max-width: 1180px; padding-top: 3rem;}
[data-testid="stMetric"] {background: #eaf5f2; border: 1px solid #d5ece5;
border-radius: 12px; padding: 15px; color: #17463e;}
</style>""")

pages = {"list": "숙소 목록", "eda": "프로파일링 · EDA", "collect": "상세 수집기"}
current = st.query_params.get("page", "list")
default = Search()
try:
    active = Search(
        country=st.query_params.get("country", default.country).strip(),
        city=st.query_params.get("city", default.city).strip(),
        checkin=st.query_params.get("checkin", default.checkin),
        checkout=st.query_params.get("checkout", default.checkout),
        adults=int(st.query_params.get("adults", default.adults)),
    )
except ValueError:
    st.error("URL의 검색 조건이 잘못되었습니다.")
    st.stop()


def route_url(page, **values):
    return "?" + urlencode(dict(asdict(active), page=page, **values))


for route, label in pages.items():
    st.sidebar.markdown(f"[{label}]({route_url(route)})")

feed_enabled = bool(os.environ.get("STAYS_SEARCH_FEED_URL", "").strip())
with st.sidebar.form("search_conditions"):
    st.subheader("검색 조건")
    countries = ["베트남", "대한민국", "일본", "태국", "싱가포르", "미국", "프랑스", "기타"]
    country_option = st.selectbox("국가", countries, index=countries.index(active.country)
                                  if active.country in countries else countries.index("기타"))
    other_country = st.text_input("국가 직접 입력", value=active.country if active.country not in countries else "",
                                 help="국가에서 기타를 선택한 경우 사용합니다.")
    city = st.text_input("도시", value=active.city)
    checkin = st.date_input("체크인", value=date.fromisoformat(active.checkin))
    checkout = st.date_input("체크아웃", value=date.fromisoformat(active.checkout))
    adults = st.number_input("성인", min_value=1, max_value=16, value=active.adults)
    search_now = st.form_submit_button("검색 및 저장", type="primary", disabled=not feed_enabled)
    show_saved = st.form_submit_button("저장된 결과 조회")
    if not feed_enabled:
        st.caption("자동 검색에 사용할 데이터 공급자가 아직 설정되지 않았습니다.")
    if search_now or show_saved:
        country = other_country if country_option == "기타" else country_option
        try:
            search = Search(country.strip(), city.strip(), checkin.isoformat(), checkout.isoformat(), int(adults))
        except ValueError as error:
            st.error(str(error))
        else:
            if search_now:
                try:
                    with st.spinner("검색 결과를 가져오는 중입니다..."):
                        count = save_search(fetch_search_feed(search), search=search)
                except ValueError as error:
                    st.error(str(error))
                    st.stop()
                st.session_state.search_message = f"검색 응답의 숙소 {count}건을 저장했습니다."
            st.query_params.from_dict(dict(asdict(search), page="list"))
            st.rerun()

path = active.path
rows = load_stays(path) if path.exists() else []
sample = not rows and active == default
visible = rows or (preview() if sample else [])
by_id = {row["id"]: row for row in visible}
price_label = f"{active.nights}박 총액"
st.title(f"{active.city} 숙소 탐색")
if "search_message" in st.session_state:
    st.success(st.session_state.pop("search_message"))
st.caption(f"{active.country} · {active.checkin} ~ {active.checkout} · 성인 {active.adults}명 · KRW")
if sample:
    st.info("첨부 화면에 보이는 숙소 4건을 옮긴 미리보기입니다. 숙소 ID, 이미지 URL, 상세 원본은 수집 후 표시됩니다.")
elif not rows and current != "collect":
    st.info("이 조건에 저장된 검색 결과가 없습니다.")
    st.markdown(f"[상세 수집기에서 검색 결과 가져오기]({route_url('collect')})")

if current == "detail":
    key = st.query_params.get("id")
    row = by_id.get(key)
    st.markdown(f"[← 숙소 목록]({route_url('list')})")
    if row is None:
        st.error("저장된 숙소를 찾을 수 없습니다.")
        st.stop()
    detail = read_detail(key, path)
    st.header((detail or {}).get("title") or row["title"])
    st.write(f"{row['category']} · {price_label} {won(row['total_krw'])}")
    if row["rating"] is not None:
        st.write(f"평점 {row['rating']:.2f} · 후기 {row['reviews'] if row['reviews'] is not None else '미확인'}")
    photo = (detail or {}).get("image") or row["image"]
    if photo:
        st.image(photo, width=620)
    if detail and detail.get("description"):
        st.write(detail["description"])
    elif not detail:
        st.caption("상세 수집기에서 이 숙소의 상세 정보를 가져올 수 있습니다.")
    if row["url"]:
        st.link_button("Airbnb 원본 페이지", row["url"])

elif current == "eda":
    st.header("프로파일링 · EDA")
    frame, missing, stats = analyze(visible)
    cols = st.columns(4)
    cols[0].metric("숙소", len(frame))
    cols[1].metric(f"{price_label} 중앙값", won(frame.total_krw.median()))
    cols[2].metric("평점 평균", f"{frame.rating.mean():.2f}" if frame.rating.count() else "미확인")
    cols[3].metric("중복 ID", int(frame.id.duplicated().sum()))
    st.caption(f"총액 확인 {frame.total_krw.count()}/{len(frame)}건 · 평점 확인 {frame.rating.count()}/{len(frame)}건")
    left, right = st.columns(2)
    with left:
        st.subheader("숙소 유형")
        st.bar_chart(frame["category"].replace("", "미확인").value_counts(), color="#287b6d")
    with right:
        st.subheader(f"{price_label} 분포")
        priced = frame.dropna(subset=["total_krw"])
        if priced.empty:
            st.info("총액이 확인된 숙소가 없습니다.")
        else:
            chart = alt.Chart(priced).mark_bar(color="#287b6d").encode(
                x=alt.X("total_krw:Q", bin=alt.Bin(maxbins=12), title="총액 (₩)"),
                y=alt.Y("count():Q", title="숙소 수"))
            st.altair_chart(chart, width="stretch")
    st.subheader("필드별 결측")
    st.dataframe(missing, width="stretch")
    st.subheader("수치 요약")
    st.dataframe(stats, width="stretch")

elif current == "collect":
    st.header("상세 수집기")
    with st.expander("검색 결과 파일 가져오기"):
        uploaded = st.file_uploader("StaysSearch Response JSON", type="json")
        st.caption("자동 검색을 사용할 수 없는 경우 현재 조건과 일치하는 응답을 가져옵니다.")
        if st.button("JSON 가져오기", disabled=uploaded is None):
            try:
                count = save_search(json.load(uploaded), search=active)
                st.session_state.import_message = f"응답의 숙소 {count}건을 저장했습니다."
                st.rerun()
            except ValueError as error:
                st.error(str(error))
    if "import_message" in st.session_state:
        st.success(st.session_state.pop("import_message"))

    latest = {}
    for key, status, message, timestamp in (history(path) if path.exists() else []):
        latest.setdefault(key, status)
    columns = st.columns(3)
    stored_count = sum(read_detail(row["id"], path) is not None for row in rows)
    columns[0].metric("저장된 상세", stored_count)
    columns[1].metric("최근 시도 실패", sum(status == "실패" for status in latest.values()))
    columns[2].metric("시도 전", len(rows) - len(latest))

    allowed = st.checkbox("상세 페이지 자동 접근이 허용된 환경입니다.")
    files = st.file_uploader("저장한 상세 HTML · 파일명은 숙소ID.html", type=["html", "htm"],
                             accept_multiple_files=True, key="details")
    html_by_id = {file.name.rsplit(".", 1)[0]: file for file in files}
    if rows:
        entries = [dict(선택=False, 숙소ID=row["id"], 숙소=row["title"], 상태=latest.get(row["id"], "대기"))
                   for row in rows]
        selected = st.data_editor(entries, disabled=["숙소ID", "숙소", "상태"], hide_index=True,
                                  width="stretch", key="selection",
                                  column_config={"선택": st.column_config.CheckboxColumn()})
        keys = [entry["숙소ID"] for entry in selected if entry["선택"]]
        if st.button("선택 항목 상세 수집", type="primary", disabled=not keys):
            missing = [key for key in keys if key not in html_by_id]
            if missing and not allowed:
                st.error("선택한 항목에 해당하는 HTML을 업로드하거나 허용된 환경에서 자동 접근을 선택해 주세요.")
            else:
                progress = st.progress(0, text="상세 수집 시작")
                for index, key in enumerate(keys, 1):
                    file = html_by_id.get(key)
                    html = file.getvalue().decode("utf-8-sig", errors="replace") if file else None
                    if index > 1 and html is None:
                        time.sleep(1)
                    result = collect_detail(by_id[key], html, path)
                    progress.progress(index / len(keys), text=f"{index}/{len(keys)} · {key} · {'완료' if result else '실패'}")
                st.session_state.import_message = f"선택한 상세 {len(keys)}건의 처리 결과를 이력에 기록했습니다."
                st.rerun()
    else:
        st.caption("검색 결과를 가져오면 수집할 숙소를 체크할 수 있습니다.")
    st.subheader("수집 이력")
    st.dataframe([dict(숙소ID=key, 상태=status, 결과=message, **{"시각 (UTC)": timestamp})
                  for key, status, message, timestamp in (history(path) if path.exists() else [])], hide_index=True, width="stretch")

else:
    st.header("숙소 목록")
    categories = sorted({row["category"] for row in visible if row["category"]})
    selected = st.multiselect("숙소 유형", categories)
    filtered = [row for row in visible if not selected or row["category"] in selected]
    st.caption(f"{len(filtered)}개 숙소 · {price_label}")
    for start in range(0, len(filtered), 3):
        for column, row in zip(st.columns(3), filtered[start:start + 3]):
            with column.container(border=True):
                if row["image"]:
                    st.image(row["image"], width="stretch")
                else:
                    st.caption("이미지 미확인")
                st.markdown(f"**[{row['title'].replace('[', '［').replace(']', '］')}]({route_url('detail', id=row['id'])})**")
                st.caption(row["category"] or "유형 미확인")
                st.write(won(row["total_krw"]))
                if row["rating"] is not None:
                    st.caption(f"평점 {row['rating']:.2f} · 후기 {row['reviews'] if row['reviews'] is not None else '미확인'}")
                if row["url"]:
                    st.link_button("Airbnb 원본", row["url"])
