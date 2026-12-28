import base64
import calendar
import datetime
import json
import os
import altair as alt
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_icon="icon.jpg")
st.set_page_config(page_title="目標管理シート", layout="centered")

st.title("🎯 目標管理シート")

# --- 日本時間（JST）の取得 ---
JST = datetime.timezone(datetime.timedelta(hours=9))


def get_today_jst():
    return datetime.datetime.now(JST).date()


# --- 自動保存用のファイル名 ---
DATA_FILE = "data_store.json"


def _get_github_config():
    token = st.secrets.get("GITHUB_TOKEN") if hasattr(st, "secrets") else None
    repo = st.secrets.get("GITHUB_REPO") if hasattr(st, "secrets") else None
    path = (
        st.secrets.get("GITHUB_FILE_PATH", DATA_FILE)
        if hasattr(st, "secrets")
        else DATA_FILE
    )
    if token and repo:
        return token, repo, path
    return None, None, DATA_FILE


def _load_raw_json_from_github():
    token, repo, path = _get_github_config()
    if not token or not repo:
        return None, None

    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    res = requests.get(url, headers=headers, timeout=15)
    if res.status_code == 200:
        body = res.json()
        content = base64.b64decode(body["content"]).decode("utf-8")
        return json.loads(content), body.get("sha")
    if res.status_code == 404:
        return {}, None
    raise RuntimeError(f"GitHub読み込みエラー ({res.status_code}): {res.text}")


def _save_raw_json_to_github(raw_dict, message="Update data_store.json"):
    token, repo, path = _get_github_config()
    if not token or not repo:
        return False

    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }

    get_res = requests.get(url, headers=headers, timeout=15)
    sha = get_res.json().get("sha") if get_res.status_code == 200 else None

    json_text = json.dumps(raw_dict, ensure_ascii=False, indent=4)
    encoded = base64.b64encode(json_text.encode("utf-8")).decode("utf-8")
    payload = {"message": message, "content": encoded}
    if sha:
        payload["sha"] = sha

    put_res = requests.put(url, headers=headers, json=payload, timeout=15)
    if put_res.status_code not in (200, 201):
        raise RuntimeError(f"GitHub保存エラー ({put_res.status_code}): {put_res.text}")
    return True


def _load_raw_json():
    token, repo, _ = _get_github_config()
    if token and repo:
        raw_data, _ = _load_raw_json_from_github()
        return raw_data if isinstance(raw_data, dict) else {}

    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
            return raw_data if isinstance(raw_data, dict) else {}
    return {}


# --- データの読み込み・保存関数 ---
def load_data():
    try:
        raw_data = _load_raw_json()
        loaded_store = {}
        for k, val in raw_data.items():
            if k == "meta":
                continue
            parts = k.split("-")
            if len(parts) == 3:
                loaded_store[(int(parts[0]), int(parts[1]), int(parts[2]))] = val
        return loaded_store
    except Exception as e:
        st.warning(f"データの読み込み中に問題が発生しました: {e}")
        return {}


def load_meta():
    try:
        raw_data = _load_raw_json()
        return raw_data.get("meta", {})
    except Exception:
        return {}


def save_data_to_file():
    try:
        export_data = {
            f"{y}-{m}-{d}": val
            for (y, m, d), val in st.session_state.data_store.items()
        }
        export_data["meta"] = {
            "target_title": st.session_state.get(
                "target_title", "基本情報技術者試験の取得"
            ),
            "target_deadline": str(
                st.session_state.get(
                    "target_deadline", datetime.date(2026, 12, 31)
                )
            ),
        }

        token, repo, _ = _get_github_config()
        if token and repo:
            _save_raw_json_to_github(export_data, message="Update target sheet data")
        else:
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(export_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        st.error(f"自動保存に失敗しました: {e}")


def get_day_record(y, m, d):
    saved_data = st.session_state.data_store.get((y, m, d), {})
    if "log" in saved_data and isinstance(saved_data["log"], dict):
        return saved_data["log"]
    if "result" in saved_data and isinstance(saved_data["result"], dict):
        return saved_data["result"]
    return {}


def has_day_record(y, m, d):
    saved_data = st.session_state.data_store.get((y, m, d), {})
    return bool(saved_data.get("log") or saved_data.get("result"))


# --- セッションステートの初期化 ---
today_jst = get_today_jst()

if "selected_day" not in st.session_state:
    st.session_state.selected_day = today_jst.day

if "data_store" not in st.session_state:
    st.session_state.data_store = load_data()

meta_data = load_meta()
if "target_title" not in st.session_state:
    st.session_state["target_title"] = meta_data.get(
        "target_title", "基本情報技術者試験の取得"
    )
if "target_deadline" not in st.session_state:
    saved_deadline = meta_data.get("target_deadline")
    if saved_deadline:
        try:
            st.session_state["target_deadline"] = datetime.date.fromisoformat(
                saved_deadline
            )
        except Exception:
            st.session_state["target_deadline"] = datetime.date(2026, 12, 31)
    else:
        st.session_state["target_deadline"] = datetime.date(2026, 12, 31)

if "saved_msg" not in st.session_state:
    st.session_state.saved_msg = ""


# --- 選択日付のデータをフォーム用キーに反映させる関数 ---
def update_form_values(y, m, d):
    rec = get_day_record(y, m, d)
    legacy_goal = st.session_state.data_store.get((y, m, d), {}).get("goal", {})

    st.session_state["target_note"] = rec.get(
        "target_note", legacy_goal.get("plan_target", "")
    )
    st.session_state["target_time"] = rec.get(
        "target_time", legacy_goal.get("target_time", 0)
    )

    st.session_state["english_note"] = rec.get("english_note", "")
    st.session_state["english_time"] = rec.get("english_time", 0)

    st.session_state["run_min"] = rec.get("run_min", 0)
    st.session_state["run_km"] = rec.get("run_km", 0.0)
    st.session_state["walk_min"] = rec.get("walk_min", 0)
    st.session_state["walk_km"] = rec.get("walk_km", 0.0)
    st.session_state["pushup_reps"] = rec.get("pushup_reps", 0)
    st.session_state["situp_reps"] = rec.get("situp_reps", 0)
    st.session_state["rope_min"] = rec.get("rope_min", 0)
    st.session_state["rope_sets"] = rec.get("rope_sets", 0)
    st.session_state["ab_roller_reps"] = rec.get("ab_roller_reps", 0)
    st.session_state["plank_min"] = rec.get("plank_min", 0)

    st.session_state["weight_kg"] = rec.get("weight_kg", 0.0)
    st.session_state["alcohol"] = rec.get("alcohol", "飲まなかった")


if "last_loaded_date" not in st.session_state:
    st.session_state.last_loaded_date = (
        today_jst.year,
        today_jst.month,
        st.session_state.selected_day,
    )
    update_form_values(
        st.session_state.last_loaded_date[0],
        st.session_state.last_loaded_date[1],
        st.session_state.last_loaded_date[2],
    )


# --- サイドバー：当面目標 ＆ バックアップ ---
with st.sidebar:
    st.header("📌 当面目標の設定")
    target_title = st.text_input("目標内容", key="target_title")
    target_deadline = st.date_input("目標期日", key="target_deadline")

    if st.button("当面目標を更新・保存"):
        save_data_to_file()
        st.success("当面目標を保存しました！")

    remaining_days = (target_deadline - today_jst).days
    st.info(
        f"🏆 **{target_title}**\n\n期日: {target_deadline}\n(残り **{remaining_days}** 日)"
    )

    st.divider()
    st.header("💾 データのバックアップ")
    st.caption("※データは自動保存されますが、期間を指定して書き出すことも可能です。")

    bk_mode = st.radio(
        "ダウンロード範囲", ["全期間データ", "期間を指定する"], key="bk_mode"
    )

    filtered_export_data = {}
    if bk_mode == "期間を指定する":
        col_from, col_to = st.columns(2)
        with col_from:
            d_from = st.date_input(
                "開始日", value=today_jst.replace(day=1), key="bk_from"
            )
        with col_to:
            d_to = st.date_input("終了日", value=today_jst, key="bk_to")

        for (y, m, d), val in st.session_state.data_store.items():
            try:
                current_d = datetime.date(y, m, d)
                if d_from <= current_d <= d_to:
                    filtered_export_data[f"{y}-{m}-{d}"] = val
            except Exception:
                pass
    else:
        filtered_export_data = {
            f"{y}-{m}-{d}": val
            for (y, m, d), val in st.session_state.data_store.items()
        }

    json_str = json.dumps(filtered_export_data, ensure_ascii=False, indent=4)
    st.download_button(
        label="📥 選択したデータをファイルに保存",
        data=json_str,
        file_name="target_sheet_custom.json",
        mime="application/json",
    )

    uploaded_file = st.file_uploader(
        "📤 別のファイルを読み込んでマージ", type=["json"]
    )
    if uploaded_file is not None:
        try:
            imported_raw = json.load(uploaded_file)
            for k, val in imported_raw.items():
                if k == "meta":
                    continue
                parts = k.split("-")
                st.session_state.data_store[
                    (int(parts[0]), int(parts[1]), int(parts[2]))
                ] = val
            save_data_to_file()
            st.success("ファイルを追加読み込みしました！")
            st.rerun()
        except Exception as e:
            st.error(f"ファイルの読み込みに失敗しました: {e}")


# ==========================================
# 月別カレンダー
# ==========================================
st.subheader("📅 月別カレンダー")

year_options = list(range(2025, 2031))
default_year_idx = (
    year_options.index(today_jst.year) if today_jst.year in year_options else 1
)

col_y, col_m = st.columns(2)
with col_y:
    selected_year = st.selectbox(
        "年を選択", year_options, index=default_year_idx, key="goal_year"
    )
with col_m:
    selected_month = st.selectbox(
        "月を選択",
        range(1, 13),
        index=today_jst.month - 1,
        key="goal_month",
    )

st.divider()

cal = calendar.monthrange(selected_year, selected_month)
num_days = cal[1]

if st.session_state.selected_day > num_days:
    st.session_state.selected_day = num_days

cols = st.columns(7)
week_days = ["日", "月", "火", "水", "木", "金", "土"]
for i, day_name in enumerate(week_days):
    cols[i].markdown(f"**{day_name}**")

first_date = datetime.date(selected_year, selected_month, 1)
first_sun_idx = (first_date.weekday() + 1) % 7

for empty_idx in range(first_sun_idx):
    cols[empty_idx].write("")

col_cursor = first_sun_idx
for day in range(1, num_days + 1):
    date_obj = datetime.date(selected_year, selected_month, day)

    is_today = date_obj == today_jst
    is_selected = day == st.session_state.selected_day
    is_deadline = date_obj == target_deadline

    status_mark = " ✅" if has_day_record(selected_year, selected_month, day) else ""

    if is_selected:
        btn_label = f"👉 {day}日{status_mark}"
        btn_type = "primary"
    elif is_deadline:
        btn_label = f"🎯 {day}日{status_mark}"
        btn_type = "secondary"
    elif is_today:
        btn_label = f"⭐ {day}日{status_mark}"
        btn_type = "secondary"
    else:
        btn_label = f"{day}日{status_mark}"
        btn_type = "secondary"

    if cols[col_cursor].button(btn_label, key=f"day_{day}", type=btn_type):
        st.session_state.selected_day = day
        st.session_state.saved_msg = ""
        st.session_state.last_loaded_date = (selected_year, selected_month, day)
        update_form_values(selected_year, selected_month, day)
        st.rerun()

    col_cursor += 1
    if col_cursor == 7 and day < num_days:
        cols = st.columns(7)
        col_cursor = 0

st.caption("凡例：✅ 記録済 ／ 🎯 目標期日 ／ ⭐ 今日")
st.divider()


# ==========================================
# その日にやったこと（単一フォーム）
# ==========================================
target_day = st.session_state.selected_day
st.markdown(f"### ✏️ {selected_year}年{selected_month}月{target_day}日にやったこと")

with st.form(key="daily_log_form"):
    st.markdown("#### 🎯 当面目標に向けてやったこと")
    target_note = st.text_input("勉強・作業内容", key="target_note")
    target_time = st.number_input(
        "実施時間 (分)", min_value=0, step=5, key="target_time"
    )

    st.markdown("#### 📘 英語の勉強")
    english_note = st.text_input("勉強内容", key="english_note")
    english_time = st.number_input(
        "勉強時間 (分)", min_value=0, step=5, key="english_time"
    )

    st.markdown("#### 🏃 運動")
    c_run1, c_run2 = st.columns(2)
    with c_run1:
        run_min = st.number_input("ランニング (分)", min_value=0, step=5, key="run_min")
    with c_run2:
        run_km = st.number_input(
            "ランニング (km)", min_value=0.0, step=0.1, key="run_km"
        )

    c_walk1, c_walk2 = st.columns(2)
    with c_walk1:
        walk_min = st.number_input("ウォーキング (分)", min_value=0, step=5, key="walk_min")
    with c_walk2:
        walk_km = st.number_input(
            "ウォーキング (km)", min_value=0.0, step=0.1, key="walk_km"
        )

    c_rep1, c_rep2 = st.columns(2)
    with c_rep1:
        pushup_reps = st.number_input("腕立て伏せ (回)", min_value=0, step=1, key="pushup_reps")
    with c_rep2:
        situp_reps = st.number_input("腹筋 (回)", min_value=0, step=1, key="situp_reps")

    c_rope1, c_rope2 = st.columns(2)
    with c_rope1:
        rope_min = st.number_input("縄飛び (分)", min_value=0, step=1, key="rope_min")
    with c_rope2:
        rope_sets = st.number_input("縄飛び (セット)", min_value=0, step=1, key="rope_sets")

    c_core1, c_core2 = st.columns(2)
    with c_core1:
        ab_roller_reps = st.number_input(
            "アブローラー (回)", min_value=0, step=1, key="ab_roller_reps"
        )
    with c_core2:
        plank_min = st.number_input("プランク (分)", min_value=0, step=1, key="plank_min")

    st.markdown("#### ⚖️ 体重管理 ＆ 🍺 飲酒")
    c_w, c_alc = st.columns(2)
    with c_w:
        weight_kg = st.number_input("体重 (kg)", min_value=0.0, step=0.1, key="weight_kg")
    with c_alc:
        alcohol = st.radio("飲酒の有無", ["飲まなかった", "飲んだ"], key="alcohol")

    submitted = st.form_submit_button("💾 保存する")

if submitted:
    key_date = (selected_year, selected_month, target_day)
    existing = st.session_state.data_store.get(key_date, {})
    log_payload = {
        "target_note": target_note,
        "target_time": int(target_time),
        "english_note": english_note,
        "english_time": int(english_time),
        "run_min": int(run_min),
        "run_km": float(run_km),
        "walk_min": int(walk_min),
        "walk_km": float(walk_km),
        "pushup_reps": int(pushup_reps),
        "situp_reps": int(situp_reps),
        "rope_min": int(rope_min),
        "rope_sets": int(rope_sets),
        "ab_roller_reps": int(ab_roller_reps),
        "plank_min": int(plank_min),
        "weight_kg": float(weight_kg),
        "alcohol": alcohol,
    }
    new_entry = {"log": log_payload}
    if "goal" in existing:
        new_entry["goal"] = existing["goal"]
    st.session_state.data_store[key_date] = new_entry

    save_data_to_file()
    st.session_state.saved_msg = (
        f"{selected_year}年{selected_month}月{target_day}日の記録を保存しました！"
    )
    st.rerun()

if st.session_state.saved_msg:
    st.success(st.session_state.saved_msg)


# ==========================================
# 月間集計サマリー
# ==========================================
month_records = []
for (y, m, d), _val in st.session_state.data_store.items():
    if y == selected_year and m == selected_month and has_day_record(y, m, d):
        month_records.append((datetime.date(y, m, d), get_day_record(y, m, d)))

tot_target_min = sum(r.get("target_time", 0) for _, r in month_records)
tot_english_min = sum(r.get("english_time", 0) for _, r in month_records)

tot_run_min = sum(r.get("run_min", 0) for _, r in month_records)
tot_run_km = sum(r.get("run_km", 0.0) for _, r in month_records)
tot_run_count = sum(
    1 for _, r in month_records if r.get("run_min", 0) > 0 or r.get("run_km", 0.0) > 0
)

tot_walk_min = sum(r.get("walk_min", 0) for _, r in month_records)
tot_walk_km = sum(r.get("walk_km", 0.0) for _, r in month_records)
tot_walk_count = sum(
    1 for _, r in month_records if r.get("walk_min", 0) > 0 or r.get("walk_km", 0.0) > 0
)

tot_pushup_reps = sum(r.get("pushup_reps", 0) for _, r in month_records)
tot_pushup_count = sum(1 for _, r in month_records if r.get("pushup_reps", 0) > 0)

tot_situp_reps = sum(r.get("situp_reps", 0) for _, r in month_records)
tot_situp_count = sum(1 for _, r in month_records if r.get("situp_reps", 0) > 0)

tot_rope_min = sum(r.get("rope_min", 0) for _, r in month_records)
tot_rope_sets = sum(r.get("rope_sets", 0) for _, r in month_records)
tot_rope_count = sum(
    1 for _, r in month_records if r.get("rope_min", 0) > 0 or r.get("rope_sets", 0) > 0
)

tot_ab_reps = sum(r.get("ab_roller_reps", 0) for _, r in month_records)
tot_ab_count = sum(1 for _, r in month_records if r.get("ab_roller_reps", 0) > 0)

tot_plank_min = sum(r.get("plank_min", 0) for _, r in month_records)
tot_plank_count = sum(1 for _, r in month_records if r.get("plank_min", 0) > 0)

alcohol_count = sum(1 for _, r in month_records if r.get("alcohol") == "飲んだ")

all_weights = []
for (y, m, d), _val in st.session_state.data_store.items():
    if has_day_record(y, m, d):
        w = get_day_record(y, m, d).get("weight_kg", 0.0)
        if w > 0:
            all_weights.append((datetime.date(y, m, d), w))
all_weights.sort(key=lambda x: x[0])

if all_weights:
    latest_w_date, latest_w_val = all_weights[-1]
    latest_weight_label = f"最新体重 ({latest_w_date.month}/{latest_w_date.day})"
    latest_weight_value = f"{latest_w_val:.1f} kg"
    latest_weight_delta = f"{latest_w_date.month}月{latest_w_date.day}日の体重"
else:
    latest_weight_label = "最新体重"
    latest_weight_value = "未記録"
    latest_weight_delta = None

weights_in_month = [
    (d, r.get("weight_kg", 0.0))
    for d, r in sorted(month_records, key=lambda x: x[0])
    if r.get("weight_kg", 0.0) > 0
]

st.divider()
st.markdown(f"### 🏆 {selected_year}年{selected_month}月度 集計サマリー")

m1, m2, m3, m4 = st.columns(4)
m1.metric("当面目標", f"{tot_target_min / 60:.1f} 時間", f"合計 {tot_target_min} 分")
m2.metric("英語", f"{tot_english_min / 60:.1f} 時間", f"合計 {tot_english_min} 分")
m3.metric(latest_weight_label, latest_weight_value, latest_weight_delta)
m4.metric("飲酒回数", f"{alcohol_count} 回")

st.markdown("#### 運動の合計回数・実績")
e1, e2, e3, e4 = st.columns(4)
e1.metric("ランニング", f"{tot_run_count} 回", f"{tot_run_km:.1f} km / {tot_run_min} 分")
e2.metric("ウォーキング", f"{tot_walk_count} 回", f"{tot_walk_km:.1f} km / {tot_walk_min} 分")
e3.metric("腕立て伏せ", f"{tot_pushup_count} 回", f"累計 {tot_pushup_reps} 回")
e4.metric("腹筋", f"{tot_situp_count} 回", f"累計 {tot_situp_reps} 回")

e5, e6, e7 = st.columns(3)
e5.metric("縄飛び", f"{tot_rope_count} 回", f"{tot_rope_sets} セット / {tot_rope_min} 分")
e6.metric("アブローラー", f"{tot_ab_count} 回", f"累計 {tot_ab_reps} 回")
e7.metric("プランク", f"{tot_plank_count} 回", f"累計 {tot_plank_min} 分")


# ==========================================
# 週間 vs 月間 比較グラフ（Altairで見やすく表示）
# ==========================================
st.divider()
st.markdown("### 📊 週間 vs 月間 比較グラフ")

week_start = today_jst - datetime.timedelta(days=6)
week_records = [
    (datetime.date(y, m, d), get_day_record(y, m, d))
    for (y, m, d), _val in st.session_state.data_store.items()
    if has_day_record(y, m, d)
    and week_start <= datetime.date(y, m, d) <= today_jst
]

week_label = "直近7日間(週間)"
month_label = f"{selected_month}月(月間)"


def _build_grouped_bar(df, x_title, y_title, height=300):
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
        .encode(
            x=alt.X("項目:N", title=x_title, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("値:Q", title=y_title),
            color=alt.Color(
                "期間:N",
                scale=alt.Scale(
                    domain=[week_label, month_label],
                    range=["#4C78A8", "#F58518"],
                ),
                legend=alt.Legend(title="比較期間", orient="top"),
            ),
            xOffset="期間:N",
            tooltip=["項目:N", "期間:N", "値:Q"],
        )
        .properties(height=height)
    )


# 1. 活動時間（分）の比較
time_items = [
    ("目標", "target_time"),
    ("英語", "english_time"),
    ("ラン", "run_min"),
    ("ウォーク", "walk_min"),
    ("プランク", "plank_min"),
]
time_rows = []
for label, key in time_items:
    w_val = sum(r.get(key, 0) for _, r in week_records)
    m_val = sum(r.get(key, 0) for _, r in month_records)
    time_rows.append({"項目": label, "期間": week_label, "値": w_val})
    time_rows.append({"項目": label, "期間": month_label, "値": m_val})

st.caption("活動時間（分）の比較")
st.altair_chart(
    _build_grouped_bar(pd.DataFrame(time_rows), "種別", "分"),
    use_container_width=True,
)

# 2. 運動・飲酒の合計回数（日単位）の比較
count_defs = [
    ("ラン", lambda r: r.get("run_min", 0) > 0 or r.get("run_km", 0.0) > 0),
    ("ウォーク", lambda r: r.get("walk_min", 0) > 0 or r.get("walk_km", 0.0) > 0),
    ("腕立て", lambda r: r.get("pushup_reps", 0) > 0),
    ("腹筋", lambda r: r.get("situp_reps", 0) > 0),
    ("縄飛び", lambda r: r.get("rope_min", 0) > 0 or r.get("rope_sets", 0) > 0),
    ("アブ", lambda r: r.get("ab_roller_reps", 0) > 0),
    ("プランク", lambda r: r.get("plank_min", 0) > 0),
    ("飲酒", lambda r: r.get("alcohol") == "飲んだ"),
]
count_rows = []
for label, pred in count_defs:
    w_val = sum(1 for _, r in week_records if pred(r))
    m_val = sum(1 for _, r in month_records if pred(r))
    count_rows.append({"項目": label, "期間": week_label, "値": w_val})
    count_rows.append({"項目": label, "期間": month_label, "値": m_val})

st.caption("運動・飲酒の合計回数（日単位）の比較")
st.altair_chart(
    _build_grouped_bar(pd.DataFrame(count_rows), "項目", "回数"),
    use_container_width=True,
)

# 3. 飲酒回数の比較（週間 vs 月間）
alc_rows = [
    {
        "項目": "飲酒した日",
        "期間": week_label,
        "値": sum(1 for _, r in week_records if r.get("alcohol") == "飲んだ"),
    },
    {
        "項目": "飲酒した日",
        "期間": month_label,
        "値": sum(1 for _, r in month_records if r.get("alcohol") == "飲んだ"),
    },
    {
        "項目": "休肝日",
        "期間": week_label,
        "値": sum(1 for _, r in week_records if r.get("alcohol") == "飲まなかった"),
    },
    {
        "項目": "休肝日",
        "期間": month_label,
        "値": sum(1 for _, r in month_records if r.get("alcohol") == "飲まなかった"),
    },
]
st.caption("飲酒・休肝日の比較")
st.altair_chart(
    _build_grouped_bar(pd.DataFrame(alc_rows), "区分", "日数", height=240),
    use_container_width=True,
)

# 4. 体重推移グラフ（55kg〜75kg / 1kg刻みで細かく表示）
if weights_in_month:
    st.caption(f"体重推移（{selected_year}年{selected_month}月 / 55〜75kg表示）")
    weight_df = pd.DataFrame(
        [
            {"日付": f"{d.month}/{d.day}", "体重(kg)": w}
            for d, w in weights_in_month
        ]
    )
    base_w = alt.Chart(weight_df).encode(
        x=alt.X("日付:N", title="日付", sort=None),
        y=alt.Y(
            "体重(kg):Q",
            title="体重 (kg)",
            scale=alt.Scale(domain=[55, 75], clamp=True),
            axis=alt.Axis(values=list(range(55, 76, 1)), tickMinStep=1),
        ),
        tooltip=["日付:N", "体重(kg):Q"],
    )
    weight_chart = (
        base_w.mark_line(color="#2E8B57", strokeWidth=2.5)
        + base_w.mark_point(color="#2E8B57", size=60)
    ).properties(height=360)
    st.altair_chart(weight_chart, use_container_width=True)
