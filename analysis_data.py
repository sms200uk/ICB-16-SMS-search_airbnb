import pandas as pd

SAMPLE = [
    ("신축 인도차이나 1BR 아파트", "방", 286183, 4.98, 54),
    ("미케 해변 건너편 오션뷰 숙소", "콘도미니엄", 319252, 4.92, 85),
    ("메이 홈 46㎡ 전면 발코니", "아파트", None, 4.98, 244),
    ("리버사이드 수영장 아파트", "아파트", None, 4.90, 31),
]


def preview():
    return [dict(id=f"sample-{i}", title=title, category=category, total_krw=total, rating=rating,
                 reviews=reviews, image=None, url=None)
            for i, (title, category, total, rating, reviews) in enumerate(SAMPLE, 1)]


def analyze(rows):
    frame = pd.DataFrame(rows, columns=["id", "title", "category", "total_krw", "rating", "reviews", "image", "url"])
    numeric = ["total_krw", "rating", "reviews"]
    frame[numeric] = frame[numeric].apply(pd.to_numeric, errors="coerce")
    missing = frame.replace("", pd.NA).isna().sum().rename("결측 건수").to_frame()
    missing["결측률 (%)"] = (missing["결측 건수"] * 100 / len(frame)).round(1) if len(frame) else None
    return frame, missing, frame[numeric].describe().round(2)


def won(value):
    return f"₩{value:,.0f}" if pd.notna(value) else "가격 미확인"
