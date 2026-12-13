import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import plotly.express as px
from database import init_db, get_connection, get_tw_now, get_tw_today

st.set_page_config(page_title="CareFlow 慢性病居家量測追蹤系統", page_icon="🩺", layout="wide")

# 初始化資料庫
init_db()

# 初始化狀態
if "patient_auth" not in st.session_state:
    st.session_state.patient_auth = {}
if "nurse_auth" not in st.session_state:
    st.session_state.nurse_auth = False
if "pending_submit" not in st.session_state:
    st.session_state.pending_submit = None
if "pending_register" not in st.session_state:
    st.session_state.pending_register = None
if "unmask_privacy" not in st.session_state:
    st.session_state.unmask_privacy = False
if "show_line_preview" not in st.session_state:
    st.session_state.show_line_preview = False

NL = chr(10)

# 隱私遮罩輔助函式
def mask_name(name, unmask=False):
    if unmask or not name:
        return name
    if len(name) == 2:
        return name[0] + "Ｏ"
    return name[0] + "Ｏ" * (len(name) - 2) + name[-1]

def mask_phone(phone, unmask=False):
    if unmask or not phone or len(phone) < 7:
        return phone
    return phone[:4] + "-***-" + phone[-3:]

# 依醫囑取得該病患需要的服藥時段設定
SCHEDULE_SLOTS_MAP = {
    "早晚兩次": [
        {"key": "🌅 早上飯後藥", "range_label": "05:00 – 10:59", "start_h": 5, "end_h": 11},
        {"key": "🌙 晚上／睡前藥", "range_label": "17:00 – 23:59", "start_h": 17, "end_h": 24},
    ],
    "早中晚三次": [
        {"key": "🌅 早上飯後藥", "range_label": "05:00 – 10:59", "start_h": 5, "end_h": 11},
        {"key": "☀️ 中午飯後藥", "range_label": "11:00 – 16:59", "start_h": 11, "end_h": 17},
        {"key": "🌙 晚上／睡前藥", "range_label": "17:00 – 23:59", "start_h": 17, "end_h": 24},
    ],
    "僅早上一次": [
        {"key": "🌅 早上飯後藥", "range_label": "05:00 – 10:59", "start_h": 5, "end_h": 11},
    ],
    "僅晚上一次": [
        {"key": "🌙 晚上／睡前藥", "range_label": "17:00 – 23:59", "start_h": 17, "end_h": 24},
    ],
    "無需固定服藥": []
}

# 瀏覽器內建語音朗讀元件
def render_voice_reader(text_to_speak):
    safe_txt = text_to_speak.replace('"', '').replace("'", "").replace(NL, "，")
    html_code = f"""
    <div style="margin: 6px 0;">
        <button onclick="speakNow()" style="
            background-color: #0F766E; color: white; border: none; border-radius: 10px;
            padding: 12px 20px; font-size: 19px; font-weight: bold; cursor: pointer; width: 100%;
            box-shadow: 0 2px 6px rgba(0,0,0,0.15);">
            🔊 點擊語音朗讀目前健康結果與提醒（長輩聽覺輔助）
        </button>
    </div>
    <script>
        function speakNow() {{
            if ('speechSynthesis' in window) {{
                window.speechSynthesis.cancel();
                var msg = new SpeechSynthesisUtterance("{safe_txt}");
                msg.lang = 'zh-TW';
                msg.rate = 0.88;
                window.speechSynthesis.speak(msg);
            }} else {{
                alert("您的瀏覽器不支援語音朗讀功能");
            }}
        }}
    </script>
    """
    components.html(html_code, height=62)

# 頂部標題與長輩特大字體開關
head_c1, head_c2 = st.columns([3.5, 1.2])
with head_c1:
    st.title("🩺 CareFlow 慢性病居家量測追蹤系統")
    st.caption("第 8 組｜台灣時區精準服藥防呆、個人化用藥頻率、高齡語音介面、異常主動通知、病案隱私與回饋看板")
with head_c2:
    elder_large_font = st.toggle("👓 長輩特大字體模式", value=True, help="開啟後全站放大字體與按鈕，方便年長者閱讀")

if elder_large_font:
    st.markdown("""
    <style>
        html, body, [class*="css"] { font-size: 20px !important; }
        p, li, label, .stMarkdown { font-size: 20px !important; line-height: 1.65 !important; }
        h1 { font-size: 34px !important; }
        h2 { font-size: 27px !important; }
        h3 { font-size: 23px !important; }
        input, textarea, select { font-size: 20px !important; min-height: 48px !important; }
        button[kind="primary"], button[kind="secondary"] {
            font-size: 20px !important; min-height: 52px !important; font-weight: 700 !important;
        }
        [data-testid="stMetricValue"] { font-size: 30px !important; font-weight: 800 !important; }
        [data-testid="stMetricLabel"] { font-size: 18px !important; }
        .stTabs [data-baseweb="tab"] { font-size: 21px !important; padding: 12px 18px !important; font-weight: 700 !important; }
    </style>
    """, unsafe_allow_html=True)

tab_patient, tab_nurse = st.tabs([
    "👤 病患／家屬與居服員端（量測、個人化吃藥打卡與回饋）",
    "👩‍⚕️ 診所醫護端（異常通知、隱私稽核、醫師摘要與回饋看板）"
])

# ==========================================
# 1. 病患／家屬／居服員端
# ==========================================
with tab_patient:
    conn = get_connection()
    patients_df = pd.read_sql_query("SELECT * FROM patients ORDER BY patient_id", conn)

    with st.expander("📖 第一次使用嗎？點此查看「操作步驟與無 3C 長輩替代方案」詳細解說", expanded=False):
        st.markdown(
            "**1. 個人化與時段防呆吃藥打卡（防止吃錯藥或重複服藥）：**\n"
            "- 系統依每位長輩醫囑設定（例如**早晚兩次**或**早中晚三次**）僅顯示該病患需要的服藥卡片。\n"
            "- 系統自動抓取**台灣標準時間 (UTC+8)**，**僅開放「當下所屬時段」點擊打卡**；若已超過該時段（例如中午才點早上藥）會自動鎖定為「已逾時錯過」，提醒長輩切勿補吃雙倍藥量。\n"
            "**2. 兩種輸入方式（支援獨居或不擅長 3C 的長輩）：**\n"
            "- **家屬／居服員協助代填**，或由**長輩親自操作搭配「🔊 語音朗讀」**聽取健康評估結果。"
        )

    # 新增病患建檔
    with st.expander("➕ 找不到名字？點此註冊新增病患檔案（含醫囑服藥頻率與緊急聯絡人）", expanded=bool(st.session_state.pending_register)):
        with st.form("register_patient_form", clear_on_submit=False):
            st.markdown("請填寫以下資料建立個人健康檔案（出生年月日 8 碼即為登入密碼）：")
            r1, r2, r3 = st.columns(3)
            reg_name = r1.text_input("病患姓名 *", placeholder="例如：黃爺爺")
            reg_birth = r2.text_input("出生年月日（8碼登入密碼）*", placeholder="例如：19600315")
            reg_age = r3.number_input("年齡 *", min_value=1, max_value=120, value=65)

            r4, r5, r6 = st.columns(3)
            reg_gender = r4.selectbox("性別", ["男", "女", "其他"])
            reg_cond = r5.selectbox("主要追蹤慢性病別 *", ["高血壓", "第二型糖尿病", "高血壓＋高血脂", "高血壓＋糖尿病", "一般慢性病追蹤"])
            reg_med_sched = r6.selectbox("每日醫囑服藥頻率 *", ["早晚兩次", "早中晚三次", "僅早上一次", "僅晚上一次", "無需固定服藥"])

            r7, r8 = st.columns(2)
            reg_phone = r7.text_input("病患聯絡電話", placeholder="例如：0911-222-333")
            reg_ec = r8.text_input("異常主動通知對象（緊急聯絡人姓名與電話）*", placeholder="例如：黃小姐（女兒）0922-888-999")

            if st.form_submit_button("下一步：核對建檔資料", type="primary", use_container_width=True):
                if not reg_name.strip():
                    st.error("❌ 請輸入病患姓名！")
                elif len(reg_birth.strip()) != 8 or not reg_birth.strip().isdigit():
                    st.error("❌ 出生年月日密碼必須為 8 碼純數字（例如 19600315）！")
                else:
                    cur = conn.cursor()
                    max_row = cur.execute("SELECT patient_id FROM patients ORDER BY patient_id DESC LIMIT 1").fetchone()
                    next_num = int(max_row[0][1:]) + 1 if (max_row and max_row[0].startswith("P")) else len(patients_df) + 1
                    st.session_state.pending_register = {
                        "patient_id": f"P{next_num:03d}",
                        "name": reg_name.strip(),
                        "birth_date": reg_birth.strip(),
                        "age": int(reg_age),
                        "gender": reg_gender,
                        "condition_type": reg_cond,
                        "med_schedule": reg_med_sched,
                        "phone": reg_phone.strip() or "未填寫",
                        "emergency_contact": reg_ec.strip() or "未設定緊急聯絡人"
                    }

        if st.session_state.pending_register:
            rdata = st.session_state.pending_register
            with st.container(border=True):
                st.warning("📋 **病患建檔確認單：請核對資料、服藥頻率與異常通知聯絡人是否正確**")
                reg_lines = [
                    f"- **系統編號：** `{rdata['patient_id']}` ｜ **姓名：** **{rdata['name']}**（{rdata['gender']}，{rdata['age']} 歲）",
                    f"- **登入密碼（出生年月日）：** **`{rdata['birth_date']}`**",
                    f"- **追蹤慢性病別：** `{rdata['condition_type']}` ｜ **每日醫囑服藥頻率：** **`{rdata['med_schedule']}`**",
                    f"- **異常主動通知對象：** {rdata['emergency_contact']}"
                ]
                st.markdown(NL.join(reg_lines))
                rc1, rc2 = st.columns(2)
                with rc1:
                    if st.button("✅ 確認資料無誤，完成建檔並登入", type="primary", use_container_width=True):
                        cur = conn.cursor()
                        cur.execute(
                            """INSERT INTO patients (patient_id, name, birth_date, age, gender, condition_type, med_schedule, phone, emergency_contact)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (rdata["patient_id"], rdata["name"], rdata["birth_date"], rdata["age"],
                             rdata["gender"], rdata["condition_type"], rdata["med_schedule"], rdata["phone"], rdata["emergency_contact"])
                        )
                        conn.commit()
                        st.session_state.patient_auth[rdata["patient_id"]] = True
                        st.session_state.pat_select = f"{rdata['patient_id']} - {rdata['name']} ({rdata['condition_type']}｜服藥：{rdata['med_schedule']})"
                        st.session_state.pending_register = None
                        st.rerun()
                with rc2:
                    if st.button("↩️ 返回修改建檔資料", use_container_width=True):
                        st.session_state.pending_register = None
                        st.rerun()

    # 選擇病患身分
    patients_df = pd.read_sql_query("SELECT * FROM patients ORDER BY patient_id", conn)
    patient_options = {
        f"{row['patient_id']} - {row['name']} ({row['condition_type']}｜服藥：{row['med_schedule']})": row['patient_id']
        for _, row in patients_df.iterrows()
    }
    selected_label = st.selectbox("請先選擇要登入的病患身分", list(patient_options.keys()), key="pat_select")
    selected_pid = patient_options[selected_label]
    p_info = patients_df[patients_df["patient_id"] == selected_pid].iloc[0]

    is_pat_logged_in = st.session_state.patient_auth.get(selected_pid, False)

    if not is_pat_logged_in:
        st.warning(f"🔒 **病案隱私保護**：請輸入「{p_info['name']}」的 8 碼出生年月日密碼（輸入後可直接按 Enter 鍵進入）。")
        col_login, _ = st.columns([1.2, 1])
        with col_login:
            with st.form(f"pat_login_form_{selected_pid}"):
                st.markdown(f"**Demo 測試密碼提示：** `{p_info['birth_date']}`")
                pwd_input = st.text_input("請輸入出生年月日（8碼）", type="password")
                recorder_choice = st.radio(
                    "本次操作身分（支援不會使用 3C 之長輩由親友代填）",
                    ["長輩本人操作", "家屬／居服員協助代填"],
                    horizontal=True
                )
                if st.form_submit_button("驗證身分並進入系統", type="primary", use_container_width=True):
                    if pwd_input.strip() == str(p_info["birth_date"]):
                        st.session_state.patient_auth[selected_pid] = True
                        st.session_state[f"rec_role_{selected_pid}"] = recorder_choice
                        st.rerun()
                    else:
                        st.error("❌ 出生年月日密碼錯誤，請重新確認！")
    else:
        current_role = st.session_state.get(f"rec_role_{selected_pid}", "長輩本人操作")
        m_df = pd.read_sql_query(
            """SELECT record_id, record_date AS 量測日期, systolic AS 收縮壓, diastolic AS 舒張壓,
                      pulse AS 脈搏, blood_sugar AS 空腹血糖, postprandial_sugar AS 飯後血糖,
                      weight AS 體重, medication_taken AS 服藥狀態, recorder_role AS 登錄方式, symptoms AS 症狀
               FROM measurements WHERE patient_id = ? ORDER BY record_date ASC, record_id ASC""",
            conn, params=(selected_pid,)
        )

        # 頂部狀態列＋成就徽章
        top_b1, top_b2 = st.columns([4, 1])
        with top_b1:
            streak_badge = f"🏅 累計量測 {len(m_df)} 筆" if len(m_df) > 0 else "🌱 新加入追蹤"
            st.success(f"✅ 目前登入：**{p_info['name']}**（{p_info['age']} 歲｜{p_info['condition_type']}｜醫囑：**{p_info['med_schedule']}**） ｜ **{streak_badge}**")
        with top_b2:
            if st.button("🚪 登出鎖定", key="pat_logout", use_container_width=True):
                st.session_state.patient_auth[selected_pid] = False
                st.session_state.pending_submit = None
                st.session_state.show_line_preview = False
                st.rerun()

        # 頂部健康紅綠燈警示與語音朗讀
        if not m_df.empty:
            latest = m_df.iloc[-1]
            is_bp_high = latest["收縮壓"] > 140 or latest["舒張壓"] > 90
            is_bs_high = latest["空腹血糖"] > 130 or latest["飯後血糖"] > 180

            if is_bp_high or is_bs_high:
                alert_reasons = []
                if is_bp_high:
                    alert_reasons.append(f"血壓偏高（{latest['收縮壓']}/{latest['舒張壓']} mmHg，警戒標準 >140/90）")
                if is_bs_high:
                    alert_reasons.append(f"血糖偏高（空腹 {latest['空腹血糖']} / 飯後 {latest['飯後血糖']} mg/dL）")
                reason_join = "、".join(alert_reasons)

                st.markdown(f"""
                <div style="background-color:#FEE2E2; border: 4px solid #DC2626; border-radius: 12px; padding: 18px; margin-bottom: 10px;">
                    <div style="color:#991B1B; font-size:26px; font-weight:900;">🚨 【紅色高風險健康警示】數值已超出安全範圍！</div>
                    <div style="color:#7F1D1D; font-size:21px; font-weight:700; margin-top:6px;">異常項目：{reason_join}</div>
                    <div style="color:#991B1B; font-size:19px; margin-top:8px;">
                        📢 <b>主動通知已啟動：</b>系統已即時通報「診所衛教護理師」，並同步通知您的緊急聯絡人：<b>{p_info['emergency_contact']}</b>。請先坐下休息 15 分鐘，若有胸悶或劇烈頭暈請立即就醫！
                    </div>
                </div>
                """, unsafe_allow_html=True)

                act_v1, act_v2 = st.columns([1.4, 1])
                with act_v1:
                    voice_summary = f"{p_info['name']}您好，注意紅色健康警示，您最新的{reason_join}，系統已主動通知診所護理師與您的緊急聯絡人，請先坐下休息並留意身體狀況。"
                    render_voice_reader(voice_summary)
                with act_v2:
                    st.markdown("<div style='margin-top:6px;'></div>", unsafe_allow_html=True)
                    if st.button("📲 檢視家屬 LINE / 簡訊主動通報通知單", use_container_width=True):
                        st.session_state.show_line_preview = not st.session_state.show_line_preview

                if st.session_state.show_line_preview:
                    st.markdown(f"""
                    <div style="background-color:#ECFDF5; border: 2px solid #059669; border-radius: 10px; padding: 14px; margin-bottom: 12px;">
                        <div style="color:#065F46; font-weight:800; font-size:19px;">💬 【模擬家屬手機 LINE 緊急關懷推播預覽】</div>
                        <div style="color:#047857; font-size:18px; margin-top:4px;">
                            收件人：<b>{p_info['emergency_contact']}</b><br>
                            訊息內容：「【CareFlow 居家照護中心通知】您的家人 <b>{p_info['name']}</b> 今日量測異常（{reason_join}），診所李護理師已收到警訊並將進行關懷，建議您撥通電話關心長輩狀況！」
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                <div style="background-color:#DCFCE7; border: 3px solid #16A34A; border-radius: 12px; padding: 14px; margin-bottom: 10px;">
                    <div style="color:#166534; font-size:24px; font-weight:900;">🟢 【健康狀態良好】最新量測數值皆在安全範圍內！</div>
                    <div style="color:#14532D; font-size:19px; margin-top:4px;">最新紀錄（{latest['量測日期']}）：血壓 {latest['收縮壓']}/{latest['舒張壓']} mmHg、空腹血糖 {latest['空腹血糖']} mg/dL、體重 {latest['體重']} kg。請繼續保持！</div>
                </div>
                """, unsafe_allow_html=True)
                voice_summary = f"{p_info['name']}您好，您最新的血壓為{latest['收縮壓']}與{latest['舒張壓']}，空腹血糖為{latest['空腹血糖']}，全部都在綠燈安全範圍內，請繼續保持規律服藥。"
                render_voice_reader(voice_summary)

        # =====================================================================
        # 修正重點：台灣標準時間 (UTC+8) + 嚴格時段鎖定 + 個人化醫囑服藥頻率打卡區
        # =====================================================================
        with st.container(border=True):
            tw_now = get_tw_now()
            today_iso = tw_now.date().isoformat()
            real_time_str = tw_now.strftime("%H:%M")

            m_head1, m_head2 = st.columns([2.6, 1.4])
            with m_head1:
                st.markdown(f"#### 💊 今日規律服藥防呆打卡（醫囑頻率：**{p_info['med_schedule']}**）")
                st.caption(f"🕒 目前台灣標準時間：**{today_iso} {real_time_str}**（僅開放當下時段打卡，逾時自動鎖定防止補吃雙倍藥量）")
            with m_head2:
                sim_time_mode = st.selectbox(
                    "🧪 時段狀態測試（預設跟隨台灣真實時間）",
                    ["跟隨台灣真實時間", "模擬早上 (08:30)", "模擬中午 (13:30)", "模擬晚上 (20:00)"],
                    key=f"sim_clock_{selected_pid}",
                    help="平時自動依台灣真實時間判斷；展示時可切換模擬不同時段的鎖定防呆效果"
                )

            if sim_time_mode == "模擬早上 (08:30)":
                eval_hour, record_stamp = 8, "08:30 (模擬)"
            elif sim_time_mode == "模擬中午 (13:30)":
                eval_hour, record_stamp = 13, "13:30 (模擬)"
            elif sim_time_mode == "模擬晚上 (20:00)":
                eval_hour, record_stamp = 20, "20:00 (模擬)"
            else:
                eval_hour, record_stamp = tw_now.hour, real_time_str

            user_slots = SCHEDULE_SLOTS_MAP.get(p_info["med_schedule"], SCHEDULE_SLOTS_MAP["早晚兩次"])

            if not user_slots:
                st.info("ℹ️ 您的醫囑設定為「無需固定服藥」，若醫師調整處方請於左側「修改基本資料」更新頻率。")
            else:
                med_today_df = pd.read_sql_query(
                    "SELECT time_slot, logged_at FROM medication_logs WHERE patient_id = ? AND log_date = ?",
                    conn, params=(selected_pid, today_iso)
                )
                taken_map = dict(zip(med_today_df["time_slot"], med_today_df["logged_at"]))

                cols_med = st.columns(len(user_slots))
                for idx, slot_cfg in enumerate(user_slots):
                    slot_name = slot_cfg["key"]
                    start_h = slot_cfg["start_h"]
                    end_h = slot_cfg["end_h"]
                    range_txt = slot_cfg["range_label"]

                    with cols_med[idx]:
                        # 狀態 1：今天該時段已經打過卡
                        if slot_name in taken_map:
                            st.success(f"✅ **{slot_name}**（{range_txt}）\n\n已於台灣時間 **{taken_map[slot_name]}** 完成服藥")
                        # 狀態 2：目前時間正好落在該服藥時段內 -> 開放打卡
                        elif start_h <= eval_hour < end_h:
                            st.info(f"🔔 **現在正是服藥時段**（{range_txt}）")
                            if st.button(f"👉 點擊打卡：{slot_name}", key=f"med_{selected_pid}_{slot_name}", type="primary", use_container_width=True):
                                cur = conn.cursor()
                                cur.execute(
                                    "INSERT OR IGNORE INTO medication_logs (patient_id, log_date, time_slot, logged_at) VALUES (?, ?, ?, ?)",
                                    (selected_pid, today_iso, slot_name, record_stamp)
                                )
                                conn.commit()
                                st.rerun()
                        # 狀態 3：時間已經超過該時段 -> 嚴格鎖定禁止補打
                        elif eval_hour >= end_h:
                            st.error(f"⛔ **{slot_name}**（{range_txt}）\n\n**已逾時錯過（不可補打卡）**\n\n請勿補吃雙倍藥量，按時服用下一餐即可。")
                        # 狀態 4：還沒到該時段 -> 鎖定等待
                        else:
                            st.warning(f"⏳ **{slot_name}**（{range_txt}）\n\n**尚未到服藥時間**\n\n時間到系統將自動開放打卡。")

        # 護理師最新衛教回饋置頂提示
        care_df = pd.read_sql_query(
            """SELECT edu_template_title, nurse_note, reviewed_by, reviewed_at
               FROM health_alerts
               WHERE patient_id = ? AND alert_status = '已審核'
               ORDER BY reviewed_at DESC LIMIT 2""",
            conn, params=(selected_pid,)
        )
        if not care_df.empty:
            for _, crow in care_df.iterrows():
                st.info(f"💬 **護理師專屬關懷（{crow['reviewed_at']}｜{crow['reviewed_by']}）**：【{crow['edu_template_title']}】{crow['nurse_note']}")

        col_left, col_right = st.columns([1.15, 1.85], gap="large")

        with col_left:
            with st.expander("✏️ 修改基本資料、醫囑服藥頻率與緊急聯絡人", expanded=False):
                with st.form("edit_patient_form"):
                    new_age = st.number_input("年齡", min_value=1, max_value=120, value=int(p_info["age"]))
                    cond_list = ["高血壓", "第二型糖尿病", "高血壓＋高血脂", "高血壓＋糖尿病", "一般慢性病追蹤"]
                    d_idx = cond_list.index(p_info["condition_type"]) if p_info["condition_type"] in cond_list else 0
                    new_cond = st.selectbox("主要慢性病追蹤狀況", cond_list, index=d_idx)

                    sched_list = ["早晚兩次", "早中晚三次", "僅早上一次", "僅晚上一次", "無需固定服藥"]
                    s_idx = sched_list.index(p_info["med_schedule"]) if p_info["med_schedule"] in sched_list else 0
                    new_sched = st.selectbox("每日醫囑服藥頻率（調整後上方打卡卡片立即同步）", sched_list, index=s_idx)

                    new_phone = st.text_input("病患電話", value=str(p_info["phone"]))
                    new_ec = st.text_input("緊急聯絡人（異常通知對象）", value=str(p_info["emergency_contact"] or ""))
                    new_birth = st.text_input("登入密碼（8碼出生年月日）", value=str(p_info["birth_date"]))
                    if st.form_submit_button("💾 儲存資料修改", use_container_width=True):
                        if len(new_birth.strip()) != 8 or not new_birth.strip().isdigit():
                            st.error("登入密碼必須為 8 碼數字！")
                        else:
                            cur = conn.cursor()
                            cur.execute(
                                """UPDATE patients SET age=?, condition_type=?, med_schedule=?, phone=?, emergency_contact=?, birth_date=?
                                   WHERE patient_id=?""",
                                (int(new_age), new_cond, new_sched, new_phone.strip(), new_ec.strip(), new_birth.strip(), selected_pid)
                            )
                            conn.commit()
                            st.success("已成功更新基本資料與服藥頻率！")
                            st.rerun()

            st.subheader("📝 登錄今日健康量測（多指標追蹤）")
            st.caption("💡 請依血壓計與血糖機螢幕數字輸入，系統將自動以紅／黃／綠燈把關。")
            with st.form("measurement_form", clear_on_submit=False):
                rec_date = st.date_input("量測日期（台灣日期）", value=get_tw_today())
                c1, c2 = st.columns(2)
                systolic = c1.number_input("收縮壓 (正常 <120)", min_value=50, max_value=260, value=128)
                diastolic = c2.number_input("舒張壓 (正常 <80)", min_value=30, max_value=160, value=82)
                c3, c4 = st.columns(2)
                pulse = c3.number_input("脈搏心跳 (次/分)", min_value=30, max_value=220, value=74)
                weight = c4.number_input("今日體重 (kg)", min_value=20.0, max_value=200.0, value=65.0, step=0.1)
                c5, c6 = st.columns(2)
                blood_sugar = c5.number_input("空腹血糖 (正常 <100)", min_value=30, max_value=500, value=105)
                post_sugar = c6.number_input("飯後2小時血糖 (正常 <140)", min_value=30, max_value=600, value=138)

                med_status = st.selectbox("今日整體服藥狀況", ["已規律服藥", "部分時段逾時未服", "忘記服藥", "自行減藥／停藥"])
                symptoms = st.text_input("身體不適症狀（選填）", placeholder="例如：無不適、微頭暈、口渴、胸悶...")

                if st.form_submit_button("下一步：核對量測數據", type="primary", use_container_width=True):
                    st.session_state.pending_submit = {
                        "patient_id": selected_pid,
                        "patient_name": p_info["name"],
                        "record_date": rec_date.isoformat(),
                        "systolic": int(systolic),
                        "diastolic": int(diastolic),
                        "pulse": int(pulse),
                        "blood_sugar": int(blood_sugar),
                        "postprandial_sugar": int(post_sugar),
                        "weight": float(weight),
                        "medication_taken": med_status,
                        "recorder_role": current_role,
                        "symptoms": symptoms.strip() if symptoms.strip() else "無不適"
                    }

            if st.session_state.pending_submit and st.session_state.pending_submit["patient_id"] == selected_pid:
                data = st.session_state.pending_submit
                with st.container(border=True):
                    st.error("⚠️ **最終確認：請核對數字是否正確，送出後無法修改！**")
                    c_lines = [
                        f"- **登錄身分：** {data['recorder_role']} ｜ **日期：** `{data['record_date']}`",
                        f"- **血壓與脈搏：** **{data['systolic']} / {data['diastolic']}** mmHg（脈搏 {data['pulse']} 次/分）",
                        f"- **空腹／飯後血糖：** **{data['blood_sugar']}** / **{data['postprandial_sugar']}** mg/dL",
                        f"- **體重與服藥：** **{data['weight']} kg**（{data['medication_taken']}）",
                        f"- **自述症狀：** {data['symptoms']}"
                    ]
                    st.markdown(NL.join(c_lines))
                    b_ok, b_cancel = st.columns(2)
                    with b_ok:
                        if st.button("✅ 確認無誤，正式送出", type="primary", use_container_width=True):
                            cur = conn.cursor()
                            cur.execute(
                                """INSERT INTO measurements
                                   (patient_id, record_date, systolic, diastolic, pulse, blood_sugar, postprandial_sugar, weight, medication_taken, recorder_role, symptoms)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (data["patient_id"], data["record_date"], data["systolic"], data["diastolic"],
                                 data["pulse"], data["blood_sugar"], data["postprandial_sugar"], data["weight"],
                                 data["medication_taken"], data["recorder_role"], data["symptoms"])
                            )
                            conn.commit()

                            is_single_danger = (data["systolic"] >= 160) or (data["diastolic"] >= 100) or (data["blood_sugar"] >= 160) or (data["postprandial_sugar"] >= 200)
                            recent_3 = pd.read_sql_query(
                                "SELECT * FROM measurements WHERE patient_id = ? ORDER BY record_date DESC, record_id DESC LIMIT 3",
                                conn, params=(selected_pid,)
                            )
                            is_3_consecutive = (len(recent_3) == 3) and all((r["systolic"] > 140) or (r["blood_sugar"] > 130) for _, r in recent_3.iterrows())

                            if is_single_danger or is_3_consecutive:
                                existing = cur.execute(
                                    "SELECT COUNT(*) FROM health_alerts WHERE patient_id = ? AND alert_status = '待審核'",
                                    (selected_pid,)
                                ).fetchone()[0]
                                if existing == 0:
                                    sev_label = "🚨 單次重度超標緊急通報" if is_single_danger else "🔴 連續 3 次量測超標置頂"
                                    reason_txt = (
                                        f"單次量測重度超標（血壓 {data['systolic']}/{data['diastolic']}、空腹血糖 {data['blood_sugar']}、飯後血糖 {data['postprandial_sugar']}）"
                                        if is_single_danger else
                                        f"連續 3 次量測超標（收縮壓: {' / '.join(str(x) for x in recent_3['systolic'][::-1])}；空腹血糖: {' / '.join(str(x) for x in recent_3['blood_sugar'][::-1])}）"
                                    )
                                    notify_msg = f"系統已於台灣時間 {get_tw_now().strftime('%H:%M')} 主動推播警訊至診所護理師端，並發送關懷提醒至緊急聯絡人（{p_info['emergency_contact']}）"
                                    cur.execute(
                                        """INSERT INTO health_alerts (patient_id, trigger_date, severity, reason, notify_log, alert_status)
                                           VALUES (?, ?, ?, ?, ?, '待審核')""",
                                        (selected_pid, data["record_date"], sev_label, reason_txt, notify_msg)
                                    )
                                    conn.commit()

                            st.session_state.pending_submit = None
                            st.rerun()
                    with b_cancel:
                        if st.button("↩️ 返回修改", use_container_width=True):
                            st.session_state.pending_submit = None
                            st.rerun()

        with col_right:
            st.subheader(f"📈 {p_info['name']} 的清晰健康變化趨勢圖")
            if not m_df.empty:
                if "糖尿病" in p_info["condition_type"] and "高血壓" not in p_info["condition_type"]:
                    default_cols = ["空腹血糖", "飯後血糖"]
                elif "高血壓" in p_info["condition_type"] and "糖尿病" not in p_info["condition_type"]:
                    default_cols = ["收縮壓", "舒張壓"]
                else:
                    default_cols = ["收縮壓", "空腹血糖", "飯後血糖"]

                selected_metrics = st.multiselect(
                    "選擇要檢視的指標曲線（已依您的慢性病別自動預設重點指標）",
                    ["收縮壓", "舒張壓", "空腹血糖", "飯後血糖", "體重", "脈搏"],
                    default=default_cols
                )

                if selected_metrics:
                    fig = px.line(
                        m_df, x="量測日期", y=selected_metrics, markers=True,
                        title=f"{p_info['name']} 近期健康指標走勢（大字清晰版）"
                    )
                    fig.update_traces(line=dict(width=4), marker=dict(size=12))
                    fig.update_layout(
                        font=dict(size=18),
                        title_font=dict(size=22),
                        legend=dict(orientation="h", y=1.15, font=dict(size=18)),
                        height=380
                    )
                    if "收縮壓" in selected_metrics:
                        fig.add_hline(y=140, line_dash="dash", line_color="#DC2626", annotation_text="收縮壓警戒 140")
                    if "空腹血糖" in selected_metrics:
                        fig.add_hline(y=130, line_dash="dot", line_color="#D97706", annotation_text="空腹血糖警戒 130")
                    st.plotly_chart(fig, use_container_width=True)

                st.markdown("#### 📋 個人歷史量測明細（已送出鎖定唯讀）")
                st.dataframe(m_df.iloc[::-1].drop(columns=["record_id"]), use_container_width=True, hide_index=True)
            else:
                st.info("目前尚無量測紀錄，請從左側表單新增第一筆數據。")

            with st.expander("🎨 衛教標準色塊對照與 722 口訣小卡（點擊展開參考）", expanded=False):
                e1, e2 = st.columns(2)
                with e1:
                    st.markdown(
                        "**🫀 血壓顏色標準 (mmHg)**\n"
                        "- 🟢 **正常**：收縮壓 `<120` 且 舒張壓 `<80`\n"
                        "- 🟡 **偏高注意**：收縮壓 `120~139` 或 舒張壓 `80~89`\n"
                        "- 🔴 **紅色警戒**：收縮壓 `>140` 或 舒張壓 `>90`"
                    )
                with e2:
                    st.markdown(
                        "**🩸 血糖顏色標準 (mg/dL)**\n"
                        "- 🟢 **理想**：空腹 `<100` 且 飯後2小時 `<140`\n"
                        "- 🟡 **偏高注意**：空腹 `100~129` 或 飯後 `140~179`\n"
                        "- 🔴 **紅色警戒**：空腹 `>130` 或 飯後 `>180`"
                    )

    st.divider()

    # 使用者試用完成後的「修改建議與滿意度回饋箱」
    st.subheader("💡 系統使用體驗回饋與修改建議箱（試用完成後歡迎留下您的寶貴建議！）")
    st.caption("您的回饋將即時同步至開發團隊與診所後台，協助我們持續優化 CareFlow 系統。")
    with st.form("user_feedback_form", clear_on_submit=True):
        fb1, fb2, fb3 = st.columns([1.2, 1.2, 1.4])
        fb_role = fb1.selectbox("您的身分", ["病患長輩本人", "病患家屬／居服員", "交叉測試同學／評審", "醫療護理人員"])
        fb_name = fb2.text_input("您的稱呼／組別 *", placeholder="例如：第 3 組同學 / 王小姐")
        fb_cat = fb3.selectbox("建議類別", ["服藥時段與防呆", "介面字體與排版", "語音與無3C輔助", "隱私與通知機制", "其他創新建議"])

        fb_rating = st.slider("整體使用滿意度評分（1 顆星＝待改進，5 顆星＝非常滿意）", min_value=1, max_value=5, value=5)
        fb_text = st.text_area("請寫下您的具體修改建議或使用心得 *", placeholder="例如：時段過期自動鎖定很貼心，不會讓長輩重複吃藥！建議可以再增加...", height=85)

        if st.form_submit_button("📨 送出修改建議給開發團隊", type="primary", use_container_width=True):
            if not fb_name.strip() or not fb_text.strip():
                st.error("❌ 請填寫您的稱呼與具體建議內容後再送出！")
            else:
                cur = conn.cursor()
                cur.execute(
                    """INSERT INTO user_feedbacks (submitter_role, submitter_name, rating, category, suggestion, status, created_at)
                       VALUES (?, ?, ?, ?, ?, '待評估', ?)""",
                    (fb_role, fb_name.strip(), int(fb_rating), fb_cat, fb_text.strip(), get_tw_now().strftime("%Y-%m-%d %H:%M"))
                )
                conn.commit()
                st.success("🎉 感謝您的回饋！您的修改建議已成功寫入資料庫，並同步顯示於後台優化看板中！")
                st.rerun()

    conn.close()

# ==========================================
# 2. 診所醫護端
# ==========================================
with tab_nurse:
    if not st.session_state.nurse_auth:
        st.warning("🔒 **醫療個資與病案隱私保護**：診所醫護後台受權限控管，請輸入醫護人員驗證密碼。")
        col_n1, _ = st.columns([1.2, 1])
        with col_n1:
            with st.form("nurse_login_form"):
                st.markdown("**Demo 測試密碼提示：** `care2026`（輸入後可直接按 Enter 鍵登入）")
                nurse_pwd = st.text_input("請輸入醫護後台密碼", type="password")
                if st.form_submit_button("登入醫護工作台", type="primary", use_container_width=True):
                    if nurse_pwd.strip() == "care2026":
                        st.session_state.nurse_auth = True
                        st.rerun()
                    else:
                        st.error("❌ 醫護密碼錯誤，請重新輸入！")
    else:
        conn = get_connection()
        n_c1, n_c2, n_c3 = st.columns([2.8, 1.4, 0.8])
        with n_c1:
            st.success("👩‍⚕️ 診所醫護人員工作台（值班人員：李衛教護理師 / 陳主治醫師）")
        with n_c2:
            unmask_toggle = st.toggle(
                "🔓 解除病案姓名遮罩（稽核記錄）",
                value=st.session_state.unmask_privacy,
                help="預設開啟姓名與電話去識別化遮罩以保護病患隱私，解除遮罩將自動寫入查閱稽核日誌"
            )
            if unmask_toggle != st.session_state.unmask_privacy:
                st.session_state.unmask_privacy = unmask_toggle
                if unmask_toggle:
                    cur = conn.cursor()
                    cur.execute(
                        "INSERT INTO privacy_audit_logs (staff_name, action_desc, target_patient_id, created_at) VALUES (?, ?, ?, ?)",
                        ("李衛教護理師", "解除全病患個資遮罩檢視完整姓名與聯絡電話", "ALL", get_tw_now().strftime("%Y-%m-%d %H:%M:%S"))
                    )
                    conn.commit()
                st.rerun()
        with n_c3:
            if st.button("🚪 登出", key="nurse_logout", use_container_width=True):
                st.session_state.nurse_auth = False
                st.session_state.unmask_privacy = False
                st.rerun()

        unmask = st.session_state.unmask_privacy
        all_p_df = pd.read_sql_query("SELECT * FROM patients ORDER BY patient_id", conn)
        today_str = get_tw_today().isoformat()

        # 一、異常主動通知與高風險警訊審核
        col_al, col_ov = st.columns([2.2, 1], gap="large")
        with col_al:
            st.subheader("🚨 一、主動異常通報與高風險警訊審核（BR-01 / BR-03）")
            alerts_df = pd.read_sql_query(
                """SELECT a.alert_id, a.patient_id, p.name AS patient_name, p.age, p.condition_type,
                          p.emergency_contact, a.trigger_date, a.severity, a.reason, a.notify_log, a.alert_status
                   FROM health_alerts a
                   JOIN patients p ON a.patient_id = p.patient_id
                   WHERE a.alert_status = '待審核'
                   ORDER BY a.alert_id DESC""",
                conn
            )
            templates_df = pd.read_sql_query("SELECT * FROM edu_templates", conn)
            template_map = {f"[{r['category']}] {r['title']}": r['content'] for _, r in templates_df.iterrows()}

            if alerts_df.empty:
                st.info("🎉 目前所有異常通報警訊皆已審核處置完畢！")
            else:
                for _, arow in alerts_df.iterrows():
                    disp_name = mask_name(arow["patient_name"], unmask)
                    with st.expander(f"{arow['severity']}｜{disp_name}（{arow['age']}歲｜{arow['condition_type']}）— {arow['reason']}", expanded=True):
                        if arow["notify_log"]:
                            st.warning(f"📲 **主動通知紀錄**：{arow['notify_log']}")
                        c_hist, c_act = st.columns([1.25, 1])
                        with c_hist:
                            sub_m = pd.read_sql_query(
                                """SELECT record_date AS 日期, systolic AS 收縮壓, diastolic AS 舒張壓,
                                          blood_sugar AS 空腹血糖, postprandial_sugar AS 飯後血糖,
                                          medication_taken AS 服藥, recorder_role AS 登錄者, symptoms AS 症狀
                                   FROM measurements WHERE patient_id = ? ORDER BY record_date DESC, record_id DESC LIMIT 5""",
                                conn, params=(arow["patient_id"],)
                            )
                            st.dataframe(sub_m, use_container_width=True, hide_index=True)
                        with c_act:
                            chosen_tpl = st.selectbox(
                                "快速套用標準衛教範本",
                                ["（自行輸入衛教建議）"] + list(template_map.keys()),
                                key=f"tpl_{arow['alert_id']}"
                            )
                            nurse_note = st.text_area(
                                "處置紀錄與衛教建議（必填防呆 BR-03）*",
                                value=template_map.get(chosen_tpl, ""),
                                height=95,
                                key=f"note_{arow['alert_id']}"
                            )
                            if st.button("✅ 完成審核並同步至病患端", key=f"btn_{arow['alert_id']}", type="primary"):
                                if not nurse_note.strip():
                                    st.error("⛔ 違反業務規則 BR-03：請先填寫處置紀錄，不允許直接關閉警訊！")
                                else:
                                    cur = conn.cursor()
                                    curr_st = cur.execute("SELECT alert_status FROM health_alerts WHERE alert_id = ?", (int(arow["alert_id"]),)).fetchone()[0]
                                    if curr_st != "待審核":
                                        st.warning("⚠️ 此警訊已由其他同仁搶先審核結案！")
                                    else:
                                        tpl_t = chosen_tpl if chosen_tpl != "（自行輸入衛教建議）" else "個別化衛教建議"
                                        cur.execute(
                                            """UPDATE health_alerts
                                               SET alert_status='已審核', edu_template_title=?, nurse_note=?, reviewed_by='李衛教護理師', reviewed_at=?
                                               WHERE alert_id=?""",
                                            (tpl_t, nurse_note.strip(), get_tw_now().strftime("%Y-%m-%d %H:%M"), int(arow["alert_id"]))
                                        )
                                        conn.commit()
                                        st.success("已結案並同步顯示於病患端！")
                                        st.rerun()

        with col_ov:
            st.subheader("⏰ 今日未上傳名單 (BR-02)")
            uploaded_today = pd.read_sql_query(
                "SELECT DISTINCT patient_id FROM measurements WHERE record_date = ?",
                conn, params=(today_str,)
            )["patient_id"].tolist()
            overdue_df = all_p_df[~all_p_df["patient_id"].isin(uploaded_today)]
            st.metric(f"今日 ({today_str}) 尚未上傳", f"{len(overdue_df)} / {len(all_p_df)} 人")
            if overdue_df.empty:
                st.success("✅ 今日全數病患皆已完成量測！")
            else:
                for _, orow in overdue_df.iterrows():
                    d_name = mask_name(orow["name"], unmask)
                    d_phone = mask_phone(orow["phone"], unmask)
                    st.warning(f"⚠️ **{orow['patient_id']} {d_name}**（{orow['condition_type']}｜醫囑：{orow['med_schedule']}）\n\n電話：{d_phone}")

        st.divider()

        # 二、醫師診療專用臨床評估摘要
        st.subheader("🩺 二、醫師診療專用臨床評估摘要與全病患追蹤（支援門診看診參考）")
        obs_options = {
            f"{r['patient_id']} - {mask_name(r['name'], unmask)}（{r['age']}歲｜{r['condition_type']}｜服藥：{r['med_schedule']}）": r['patient_id']
            for _, r in all_p_df.iterrows()
        }
        obs_label = st.selectbox("請選擇要調閱臨床摘要的病患", list(obs_options.keys()), key="nurse_obs_select")
        obs_pid = obs_options[obs_label]
        obs_info = all_p_df[all_p_df["patient_id"] == obs_pid].iloc[0]

        obs_m_df = pd.read_sql_query(
            """SELECT record_date AS 量測日期, systolic AS 收縮壓, diastolic AS 舒張壓,
                      pulse AS 脈搏, blood_sugar AS 空腹血糖, postprandial_sugar AS 飯後血糖,
                      weight AS 體重, medication_taken AS 服藥狀態, recorder_role AS 登錄來源, symptoms AS 症狀
               FROM measurements WHERE patient_id = ? ORDER BY record_date ASC, record_id ASC""",
            conn, params=(obs_pid,)
        )

        if not obs_m_df.empty:
            avg_sys = round(obs_m_df["收縮壓"].mean(), 1)
            max_sys = int(obs_m_df["收縮壓"].max())
            avg_fbs = round(obs_m_df["空腹血糖"].mean(), 1)
            avg_pbs = round(obs_m_df[obs_m_df["飯後血糖"] > 0]["飯後血糖"].mean(), 1) if (obs_m_df["飯後血糖"] > 0).any() else 0
            med_rate = round((obs_m_df["服藥狀態"] == "已規律服藥").mean() * 100, 0)
            symptom_cnt = int((obs_m_df["症狀"] != "無不適").sum())

            dm1, dm2, dm3, dm4 = st.columns(4)
            dm1.metric("平均 / 最高收縮壓", f"{avg_sys} / {max_sys}", "門診調藥參考", delta_color="off")
            dm2.metric("平均空腹 / 飯後血糖", f"{avg_fbs} / {avg_pbs}", "單位：mg/dL", delta_color="off")
            dm3.metric("規律服藥順從率", f"{int(med_rate)}%", f"醫囑：{obs_info['med_schedule']}", delta_color="off")
            dm4.metric("不適症狀通報次數", f"{symptom_cnt} 次", f"最新體重 {obs_m_df.iloc[-1]['體重']} kg", delta_color="off")

            col_c1, col_c2 = st.columns([1.2, 1])
            with col_c1:
                fig_obs = px.line(
                    obs_m_df, x="量測日期", y=["收縮壓", "舒張壓", "空腹血糖", "飯後血糖"],
                    markers=True, title=f"{mask_name(obs_info['name'], unmask)} 臨床指標趨勢圖"
                )
                fig_obs.update_traces(line=dict(width=3.5), marker=dict(size=10))
                fig_obs.update_layout(font=dict(size=16), legend=dict(orientation="h", y=1.18))
                fig_obs.add_hline(y=140, line_dash="dash", line_color="red")
                fig_obs.add_hline(y=130, line_dash="dot", line_color="orange")
                st.plotly_chart(fig_obs, use_container_width=True)

            with col_c2:
                st.markdown("**📋 完整量測與服藥明細表：**")
                st.dataframe(obs_m_df.iloc[::-1], use_container_width=True, hide_index=True)

                csv_bytes = obs_m_df.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    label="📥 下載醫師門診評估摘要表 (CSV)",
                    data=csv_bytes,
                    file_name=f"CareFlow_臨床摘要_{obs_pid}_{today_str}.csv",
                    mime="text/csv",
                    use_container_width=True
                )

        with st.form("proactive_care_form"):
            p_note = st.text_area("主動發送醫護關懷或門診追蹤提醒至病患端：", placeholder="例如：本週血壓平均 136 mmHg，建議下週回診時與陳醫師討論是否微調降壓藥劑量。", height=75)
            if st.form_submit_button("📤 發送關懷建議至病患端", use_container_width=True):
                if p_note.strip():
                    cur = conn.cursor()
                    cur.execute(
                        """INSERT INTO health_alerts (patient_id, trigger_date, severity, reason, alert_status, edu_template_title, nurse_note, reviewed_by, reviewed_at)
                           VALUES (?, ?, '🟢 定期關懷', '醫護人員主動關懷', '已審核', '門診與居家追蹤建議', ?, '李衛教護理師', ?)""",
                        (obs_pid, today_str, p_note.strip(), get_tw_now().strftime("%Y-%m-%d %H:%M"))
                    )
                    conn.commit()
                    st.success("已發送醫護建議至病患端！")
                    st.rerun()

        st.divider()

        # 三、使用者回饋與系統修改建議管理看板
        st.subheader("📬 三、使用者試用回饋與修改建議管理看板（收集評審與使用者意見）")
        fb_df = pd.read_sql_query(
            """SELECT feedback_id, created_at AS 填寫時間, submitter_role AS 身分,
                      submitter_name AS 稱呼, rating AS 滿意度星等, category AS 建議類別,
                      suggestion AS 具體修改建議, status AS 處理進度
               FROM user_feedbacks ORDER BY feedback_id DESC""",
            conn
        )
        if not fb_df.empty:
            avg_star = round(fb_df["滿意度星等"].mean(), 1)
            f_m1, f_m2 = st.columns(2)
            f_m1.metric("累計收到使用者建議", f"{len(fb_df)} 則")
            f_m2.metric("平均操作滿意度", f"⭐ {avg_star} / 5.0 分")
            st.dataframe(fb_df.drop(columns=["feedback_id"]), use_container_width=True, hide_index=True)

            pending_fbs = fb_df[fb_df["處理進度"] == "待評估"]
            if not pending_fbs.empty:
                with st.form("adopt_feedback_form"):
                    sel_fb_id = st.selectbox(
                        "選擇要標記為「已採納優化」的建議：",
                        pending_fbs["feedback_id"].tolist(),
                        format_func=lambda x: f"#{x} - {pending_fbs[pending_fbs['feedback_id']==x]['稱呼'].values[0]}：{pending_fbs[pending_fbs['feedback_id']==x]['具體修改建議'].values[0][:25]}..."
                    )
                    if st.form_submit_button("✅ 標記為「已採納優化」"):
                        cur = conn.cursor()
                        cur.execute("UPDATE user_feedbacks SET status = '已採納優化' WHERE feedback_id = ?", (int(sel_fb_id),))
                        conn.commit()
                        st.rerun()
        else:
            st.info("目前尚無新的使用者建議。")

        with st.expander("🔐 查看病案隱私保護與個資查閱稽核日誌 (Audit Log)", expanded=False):
            audit_df = pd.read_sql_query("SELECT created_at AS 查閱時間, staff_name AS 操作人員, action_desc AS 稽核行為, target_patient_id AS 對象 FROM privacy_audit_logs ORDER BY log_id DESC", conn)
            if audit_df.empty:
                st.info("目前所有病案皆處於「去識別化遮罩保護狀態」，尚無解除遮罩紀錄。")
            else:
                st.dataframe(audit_df, use_container_width=True, hide_index=True)

        conn.close()
