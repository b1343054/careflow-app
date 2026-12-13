import sqlite3
from datetime import date, datetime, timedelta

DB_PATH = "careflow_v5.db"

def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cur = conn.cursor()

    # 1. 病患資料表（新增緊急聯絡人 emergency_contact 供獨居長輩異常通知使用）
    cur.execute("""
    CREATE TABLE IF NOT EXISTS patients (
        patient_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        birth_date TEXT NOT NULL,
        age INTEGER NOT NULL,
        gender TEXT,
        condition_type TEXT NOT NULL,
        phone TEXT,
        emergency_contact TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 2. 量測紀錄資料表（擴充飯後血糖、體重、服藥紀錄、代填人資訊）
    cur.execute("""
    CREATE TABLE IF NOT EXISTS measurements (
        record_id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id TEXT NOT NULL,
        record_date TEXT NOT NULL,
        systolic INTEGER NOT NULL,
        diastolic INTEGER NOT NULL,
        pulse INTEGER NOT NULL,
        blood_sugar INTEGER NOT NULL,
        postprandial_sugar INTEGER DEFAULT 0,
        weight REAL DEFAULT 0.0,
        medication_taken TEXT DEFAULT '已規律服藥',
        recorder_role TEXT DEFAULT '長輩本人',
        symptoms TEXT,
        FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
    )
    """)

    # 3. 異常警訊與主動通知資料表
    cur.execute("""
    CREATE TABLE IF NOT EXISTS health_alerts (
        alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id TEXT NOT NULL,
        trigger_date TEXT NOT NULL,
        severity TEXT NOT NULL DEFAULT '高風險',
        reason TEXT NOT NULL,
        notify_log TEXT,
        alert_status TEXT NOT NULL DEFAULT '待審核',
        edu_template_title TEXT,
        nurse_note TEXT,
        reviewed_by TEXT,
        reviewed_at TEXT,
        FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
    )
    """)

    # 4. 衛教範本資料表
    cur.execute("""
    CREATE TABLE IF NOT EXISTS edu_templates (
        template_id TEXT PRIMARY KEY,
        category TEXT NOT NULL,
        title TEXT NOT NULL,
        content TEXT NOT NULL
    )
    """)

    # 5. 病案隱私查閱稽核紀錄表（回應第 4 組病案隱私保護）
    cur.execute("""
    CREATE TABLE IF NOT EXISTS privacy_audit_logs (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT,
        staff_name TEXT NOT NULL,
        action_desc TEXT NOT NULL,
        target_patient_id TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """)

    conn.commit()
    seed_initial_data(conn)
    conn.close()

def seed_initial_data(conn):
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM patients")
    if cur.fetchone()[0] > 0:
        return

    patients = [
        ("P001", "陳伯伯", "19580512", 68, "男", "高血壓", "0912-345-678", "陳先生（長子）0988-111-222"),
        ("P002", "林阿姨", "19640823", 62, "女", "第二型糖尿病", "0923-456-789", "林小姐（女兒）0988-333-444"),
        ("P003", "王先生", "19711104", 55, "男", "高血壓＋高血脂", "0934-567-890", "王太太（配偶）0988-555-666"),
        ("P004", "張奶奶", "19520219", 74, "女", "高血壓＋糖尿病", "0945-678-901", "張先生（孫子／居服員聯絡）0988-777-888"),
    ]
    cur.executemany(
        """INSERT INTO patients (patient_id, name, birth_date, age, gender, condition_type, phone, emergency_contact)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        patients
    )

    templates = [
        ("T01", "高血壓飲食", "低鈉得舒飲食衛教", "每日鈉攝取低於 2400mg（約 6 克鹽），少喝湯汁與醃漬物，多吃深綠色蔬菜。"),
        ("T02", "血糖控制", "血糖偏高照護指引", "減少晚餐精緻澱粉，飯後 30 分鐘溫和散步 15 分鐘，留意口渴或頭暈。"),
        ("T03", "用藥提醒", "規律服藥與量測提醒", "切勿自行停藥，每日起床後 1 小時內（服藥前、早餐前）完成血壓與空腹血糖量測。")
    ]
    cur.executemany("INSERT INTO edu_templates (template_id, category, title, content) VALUES (?, ?, ?, ?)", templates)

    today = date.today()
    sample_measurements = [
        ("P001", (today - timedelta(days=4)).isoformat(), 132, 84, 72, 102, 135, 68.5, "已規律服藥", "長輩本人", "無不適"),
        ("P001", (today - timedelta(days=3)).isoformat(), 136, 86, 74, 105, 138, 68.4, "已規律服藥", "長輩本人", "無不適"),
        ("P001", (today - timedelta(days=2)).isoformat(), 145, 91, 78, 108, 142, 68.6, "已規律服藥", "家屬／居服員代填", "偶爾肩頸緊繃"),
        ("P001", (today - timedelta(days=1)).isoformat(), 149, 94, 80, 110, 146, 68.8, "忘記服藥", "家屬／居服員代填", "輕微頭脹"),
        ("P001", today.isoformat(), 152, 95, 79, 112, 148, 68.7, "已規律服藥", "長輩本人", "早上起床微頭暈"),
        ("P002", (today - timedelta(days=2)).isoformat(), 124, 78, 70, 118, 152, 57.2, "已規律服藥", "長輩本人", "無不適"),
        ("P002", (today - timedelta(days=1)).isoformat(), 122, 76, 68, 121, 156, 57.0, "已規律服藥", "長輩本人", "無不適"),
        ("P002", today.isoformat(), 126, 79, 71, 116, 149, 57.1, "已規律服藥", "長輩本人", "精神良好"),
        ("P003", (today - timedelta(days=1)).isoformat(), 138, 88, 75, 114, 140, 76.0, "已規律服藥", "長輩本人", "熬夜加班"),
        ("P004", (today - timedelta(days=2)).isoformat(), 135, 82, 73, 138, 185, 53.5, "忘記服藥", "家屬／居服員代填", "口渴"),
        ("P004", (today - timedelta(days=1)).isoformat(), 139, 85, 74, 142, 192, 53.6, "已規律服藥", "家屬／居服員代填", "疲倦"),
    ]
    cur.executemany(
        """INSERT INTO measurements
           (patient_id, record_date, systolic, diastolic, pulse, blood_sugar, postprandial_sugar, weight, medication_taken, recorder_role, symptoms)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        sample_measurements
    )

    cur.execute(
        """INSERT INTO health_alerts (patient_id, trigger_date, severity, reason, notify_log, alert_status)
           VALUES (?, ?, '🔴 高風險置頂', ?, ?, '待審核')""",
        (
            "P001",
            today.isoformat(),
            "連續 3 天收縮壓 > 140 mmHg（145 / 149 / 152）",
            "已自動發送異常警訊通知至診所護理師工作台，並同步推播提醒緊急聯絡人（陳先生 0988-111-222）"
        )
    )

    conn.commit()
