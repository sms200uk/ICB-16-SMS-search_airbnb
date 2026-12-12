import marimo

__generated_with = '0.26.1'
app = marimo.App(width="medium")


@app.cell
def imports():
    import marimo as mo
    import altair as alt
    from collector import load_stays
    from analysis_data import analyze, preview, won
    return alt, analyze, load_stays, mo, preview, won


@app.cell
def controls(load_stays, mo, preview):
    refresh = mo.ui.refresh(options=["10s", "30s", "1m"], default_interval=None)
    mo.vstack([mo.md("# 다낭 숙소 · 탐색적 데이터 분석"), refresh])
    return (refresh,)


@app.cell
def source(load_stays, mo, preview, refresh):
    refresh.value
    actual = load_stays()
    rows = actual or preview()
    label = "SQLite 저장 결과" if actual else "첨부 화면 전사 표본 · 실제 수집 대기"
    mo.md(f"**{label}** · 2026-12-23~27 · 성인 2명 · KRW")
    return (rows,)


@app.cell
def category(mo, rows):
    options = sorted({row["category"] for row in rows if row["category"]})
    categories = mo.ui.multiselect(options, label="숙소 유형")
    categories
    return (categories,)


@app.cell
def explore(alt, analyze, categories, mo, rows, won):
    frame, missing, stats = analyze([row for row in rows if not categories.value or row["category"] in categories.value])
    priced = frame.dropna(subset=["total_krw"])
    chart = alt.Chart(priced).mark_bar(color="#287b6d").encode(
        x=alt.X("total_krw:Q", bin=True, title="4박 총액 (₩)"), y=alt.Y("count():Q", title="숙소 수"))
    mo.vstack([
        mo.md(f"숙소 **{len(frame)}건** · 총액 중간값 **{won(frame.total_krw.median())}** · 총액 확인 **{len(priced)}건**"),
        mo.ui.altair_chart(chart),
        mo.md("## 필드별 결측"),
        mo.ui.table(missing.reset_index(names="필드")),
        mo.md("## 수치 요약"),
        mo.ui.table(stats.reset_index(names="통계량")),
        mo.md("## 숙소 목록"),
        mo.ui.table(frame.drop(columns=["image"])),
    ])
    return


if __name__ == "__main__":
    app.run()
