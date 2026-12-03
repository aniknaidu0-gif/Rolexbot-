import os, re, io, json, time, base64, threading
from datetime import datetime, timezone, timedelta
from flask import Flask
import requests
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, ChatPermissions
from fpdf import FPDF
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

TOKEN = os.environ.get("TOKEN")
GH_TOKEN = os.environ.get("GH_TOKEN")
GH_REPO = os.environ.get("GH_REPO")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)
BD_TZ = timezone(timedelta(hours=6))

ADMIN_ID = None
SELLER_GROUP_ID = None
GP_GROUP_ID = None
ROBI_GROUP_ID = None
BL_GROUP_ID = None
BOT_ACTIVE = True

jobs = {}
msg_to_job = {}
hourly_logs = []
verified_users = {}
pending_join = {}
user_roles = {}
anon_aliases = {}
seller_areas = ["Al arafa", "Bandorbon", "Tejgao", "Dhaka Main"]
submit_sessions = {}
waiting_new_area = set()
waiting_proof = {}
waiting_otp_input = {}
waiting_admin_bridge = {}
clip_data = {"items": [], "idx": 0, "small_used": 0, "big_used": 0, "total_done": 0}
custom_timer_wait = {}
job_counter = 1041
last_report_date = ""

seller_rates = {"GP": 0.0, "ROBI": 0.0, "BL": 0.0}
sprinter_rates = {"GP": 0.0, "ROBI": 0.0, "BL": 0.0}
seller_payments = {}
sprinter_payments = {}
backup_lock = threading.Lock()
last_backup_ts = 0

def get_anon_name(uid, role="User"):
    uid_s = str(uid)
    if uid_s not in anon_aliases:
        prefix = "S" if role == "Seller" else ("P" if role == "Sprinter" else "U")
        anon_aliases[uid_s] = f"{role} #{prefix}{len(anon_aliases)+1:02d}"
    return anon_aliases[uid_s]

def save_backup_to_github():
    global last_backup_ts
    if not GH_TOKEN or not GH_REPO:
        return
    with backup_lock:
        try:
            state = {
                "ADMIN_ID": ADMIN_ID, "SELLER_GROUP_ID": SELLER_GROUP_ID,
                "GP_GROUP_ID": GP_GROUP_ID, "ROBI_GROUP_ID": ROBI_GROUP_ID, "BL_GROUP_ID": BL_GROUP_ID,
                "job_counter": job_counter, "jobs": {str(k): v for k, v in jobs.items()},
                "hourly_logs": hourly_logs, "seller_rates": seller_rates, "sprinter_rates": sprinter_rates,
                "seller_payments": seller_payments, "sprinter_payments": sprinter_payments,
                "verified_users": {str(k): v for k, v in verified_users.items()},
                "user_roles": {str(k): v for k, v in user_roles.items()},
                "anon_aliases": anon_aliases, "seller_areas": seller_areas
            }
            content_b64 = base64.b64encode(json.dumps(state, ensure_ascii=False).encode("utf-8")).decode("utf-8")
            api_url = f"https://api.github.com/repos/{GH_REPO}/contents/backup_data.json"
            headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
            r = requests.get(api_url, headers=headers, timeout=10)
            payload = {"message": "Auto-backup work & payment data", "content": content_b64}
            if r.status_code == 200 and r.json().get("sha"):
                payload["sha"] = r.json().get("sha")
            requests.put(api_url, json=payload, headers=headers, timeout=15)
            last_backup_ts = time.time()
        except Exception:
            pass

def trigger_async_backup(force=False):
    if not force and (time.time() - last_backup_ts < 12):
        return
    threading.Thread(target=save_backup_to_github, daemon=True).start()

def load_backup_from_github():
    global ADMIN_ID, SELLER_GROUP_ID, GP_GROUP_ID, ROBI_GROUP_ID, BL_GROUP_ID, job_counter, jobs, hourly_logs, seller_rates, sprinter_rates, seller_payments, sprinter_payments, verified_users, user_roles, anon_aliases, seller_areas
    if not GH_TOKEN or not GH_REPO:
        return
    try:
        api_url = f"https://api.github.com/repos/{GH_REPO}/contents/backup_data.json"
        headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
        r = requests.get(api_url, headers=headers, timeout=15)
        if r.status_code == 200:
            raw = base64.b64decode(r.json()["content"]).decode("utf-8")
            state = json.loads(raw)
            ADMIN_ID = state.get("ADMIN_ID", ADMIN_ID)
            SELLER_GROUP_ID = state.get("SELLER_GROUP_ID", SELLER_GROUP_ID)
            GP_GROUP_ID = state.get("GP_GROUP_ID", GP_GROUP_ID)
            ROBI_GROUP_ID = state.get("ROBI_GROUP_ID", ROBI_GROUP_ID)
            BL_GROUP_ID = state.get("BL_GROUP_ID", BL_GROUP_ID)
            job_counter = state.get("job_counter", job_counter)
            jobs = {int(k): v for k, v in state.get("jobs", {}).items()}
            for jid, j in jobs.items():
                if j.get("msg_id"):
                    msg_to_job[j["msg_id"]] = jid
            hourly_logs = state.get("hourly_logs", [])
            seller_rates.update(state.get("seller_rates", {}))
            sprinter_rates.update(state.get("sprinter_rates", {}))
            seller_payments = state.get("seller_payments", {})
            sprinter_payments = state.get("sprinter_payments", {})
            verified_users = {int(k): v for k, v in state.get("verified_users", {}).items()}
            user_roles = {int(k): v for k, v in state.get("user_roles", {}).items()}
            anon_aliases = state.get("anon_aliases", {})
            seller_areas = state.get("seller_areas", seller_areas)
    except Exception:
        pass

@app.route('/')
def home():
    return "Rolexbot All-in-One Master System is Running!"

def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

def get_bd_now():
    return datetime.now(BD_TZ)

def is_admin(uid):
    return ADMIN_ID is not None and uid == ADMIN_ID

# ==================== HOME KEYBOARDS ====================
def get_admin_home_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("📊 Live Dashboard"), KeyboardButton("🕯️ Hourly Candle"))
    kb.add(KeyboardButton("📑 Today Report"), KeyboardButton("⏮️ Yesterday Report"))
    kb.add(KeyboardButton("📆 Monthly Report"), KeyboardButton("📄 Work PDF"))
    kb.add(KeyboardButton("💰 Payment Ledger"), KeyboardButton("🧾 Payment PDF"))
    kb.add(KeyboardButton("💾 Backup Now"), KeyboardButton("🟢 Bot ON"), KeyboardButton("🔴 Bot OFF"))
    return kb

def get_seller_home_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("📤 Submit Work"), KeyboardButton("📊 My Report"))
    kb.add(KeyboardButton("📦 My Active Jobs"))
    kb.add(KeyboardButton("📈 Live Report"), KeyboardButton("📌 My Status"))
    kb.add(KeyboardButton("🧮 Daily Calculate"), KeyboardButton("🆘 Support"))
    kb.add(KeyboardButton("💬 Chat Admin"), KeyboardButton("⚠️ My Problems"))
    kb.add(KeyboardButton("💳 My Wallet"))
    return kb

def get_sprinter_home_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("⚡ My Active Jobs"), KeyboardButton("📊 My Report"))
    kb.add(KeyboardButton("📋 Clipboard Tool"), KeyboardButton("📂 Dataset Info"))
    kb.add(KeyboardButton("💬 Chat Admin"), KeyboardButton("⚠️ My Problems"))
    kb.add(KeyboardButton("💳 My Wallet"))
    return kb

# ==================== JOB CARD & BUTTONS ====================
def get_keyboard(job_id):
    j = jobs.get(job_id, {})
    serial_btn_text = "🙈 Hide" if j.get("show_list", False) else "🔢 Serial"
    kb = InlineKeyboardMarkup(row_width=4)
    kb.add(
        InlineKeyboardButton("📁 Origin", callback_data=f"orig_{job_id}"),
        InlineKeyboardButton("🔔 OTP", callback_data=f"otp_{job_id}"),
        InlineKeyboardButton("⚠️ Probl", callback_data=f"prob_{job_id}"),
        InlineKeyboardButton("💬 Chat", callback_data=f"chat_{job_id}")
    )
    kb.add(
        InlineKeyboardButton("📝 Entry", callback_data=f"noe_{job_id}"),
        InlineKeyboardButton("🔴 Serve", callback_data=f"serv_{job_id}"),
        InlineKeyboardButton("🟢 Done", callback_data=f"done_{job_id}"),
        InlineKeyboardButton(serial_btn_text, callback_data=f"shov_{job_id}")
    )
    kb.add(
        InlineKeyboardButton("👤 Owner", callback_data=f"owner_{job_id}"),
        InlineKeyboardButton("⏳ Time", callback_data=f"tim_{job_id}"),
        InlineKeyboardButton("🗑️ Delet", callback_data=f"dele_{job_id}"),
        InlineKeyboardButton("📋 Clip", callback_data=f"clip_{job_id}")
    )
    kb.add(InlineKeyboardButton("📂 Dataset", callback_data=f"dataset_{job_id}"))
    return kb

def format_post(job_id):
    j = jobs[job_id]
    total = len(j["numbers"])
    idx = j["current_idx"]
    lock_banner = "🔒 <b>[REACT TO UNLOCK]</b> মেসেজে রিঅ্যাক্ট দিন\n" if not j.get("reacted", False) else ""

    if j.get("waiting", False) and idx < total:
        current_num = f"⏳ Waiting ({j['timer_label']})..."
        current_pos = f"{idx + 1:02d}"
    elif idx < total:
        current_num = f"<code>{j['numbers'][idx]}</code>"
        current_pos = f"{idx + 1:02d}"
    else:
        current_num = "ALL COMPLETED ✅"
        current_pos = f"{total:02d}"
    
    done_c, noe_c, serv_c = j["done"], j["noe"], j["serv"]
    rem_c = max(0, total - (done_c + noe_c + serv_c))
    timer_text = f"🟢 ON ({j['timer_label']})" if j["timer_sec"] > 0 else "🔴 OFF"
    status_header = "⚡ UPDATED" if (done_c + noe_c + serv_c) > 0 else "🆕 NEW WORK"
    op_map = {"GP": "🟢 GP", "ROBI": "🔴 ROBI", "BL": "🟠 BL"}
    op_badge = op_map.get(j["operator"], j["operator"])
    area_line = f"📍 Area: <b>{j['area']}</b>\n" if j.get("area") else ""
    otp_status_line = f"🔑 OTP: <b>{j['otp_note']}</b>\n" if j.get("otp_note") else ""
    receiver_anon = j.get("receiver_anon", "Waiting...")

    text = (
        f"{lock_banner}"
        f"🔵 <b>SPEED WORK #{job_id}</b> [{op_badge}]\n"
        f"{status_header}\n"
        f"Retail: <code>{j['code']}</code>\n"
        f"Pass: <code>{j['password']}</code>\n\n"
        f"{area_line}"
        f"🗓️ Date: {j['date']}\n"
        f"🏃 Claimed: <b>{receiver_anon}</b>\n"
        f"{otp_status_line}"
        f"⏳ Timer: {timer_text}\n"
        f"📦 Total : {total}\n"
        f"🎯 Current 🔵 {current_pos} ➔\n"
        f"{current_num}\n"
        f"📊 🟢 {done_c} | 📝 {noe_c} | 🔴 {serv_c} | 🟣 {rem_c}"
    )

    if j.get("show_list", False):
        lines = [f"{i+1:02d}. <code>{num}</code> {j['statuses'][i]}" for i, num in enumerate(j["numbers"])]
        text += "\n\n🔢 <b>Serial Numbers:</b>\n" + "\n".join(lines)
    return text

def update_main_message(jid, chat_id, msg_id):
    try:
        bot.edit_message_text(format_post(jid), chat_id=chat_id, message_id=msg_id, reply_markup=get_keyboard(jid))
    except Exception:
        pass

def unlock_next_number(jid, chat_id, msg_id):
    if jid in jobs:
        jobs[jid]["waiting"] = False
        update_main_message(jid, chat_id, msg_id)

def cleanup_otp_temp_msgs(jid):
    if jid not in jobs:
        return
    temp_list = jobs[jid].get("temp_otp_msgs", [])
    for c_id, m_id in temp_list:
        try:
            bot.delete_message(c_id, m_id)
        except Exception:
            pass
    jobs[jid]["temp_otp_msgs"] = []

def track_temp_msg(jid, chat_id, msg_id):
    if jid in jobs:
        jobs[jid].setdefault("temp_otp_msgs", []).append((chat_id, msg_id))

# ==================== SMART PARSER (ROBI 019 TOP CODE + UNLABELED NAME/PASS) ====================
def normalize_bd_phone(raw_num):
    if len(raw_num) == 10 and raw_num.startswith("1"):
        return "0" + raw_num
    elif len(raw_num) == 11 and raw_num.startswith("01"):
        return raw_num
    elif len(raw_num) == 13 and raw_num.startswith("8801"):
        return raw_num[2:]
    elif len(raw_num) == 14 and raw_num.startswith("08801"):
        return raw_num[3:]
    elif len(raw_num) == 15 and raw_num.startswith("888801"):
        return raw_num[4:]
    return None

def extract_smart_password(text, lines=None, code_line_idx=None):
    # ১. আগে Pass / Password / Pin / P লেবেল থাকলে খুঁজবে
    m = re.search(r"(?:password|pass|pin|\bp)\s*[:=\-]?\s*([A-Za-z0-9_@#\.\-]{3,30})", text, re.IGNORECASE)
    if m:
        val = m.group(1).strip()
        if not normalize_bd_phone(val):
            return val

    # ২. লেবেল না থাকলে Retail কোডের ঠিক নিচের লাইনগুলো চেক করবে (যেমন শুধু নাম বা নাম+সংখ্যা বা ১২৩৪)
    if lines is not None and code_line_idx is not None:
        for offset in range(1, 4):
            if code_line_idx + offset < len(lines):
                cand = lines[code_line_idx + offset].strip()
                if not cand:
                    continue
                # ওই লাইনে যদি কোনো ফোন নম্বর না থাকে, তবে সেটিই পাসওয়ার্ড
                nums_here = re.findall(r"\d+", cand)
                if any(normalize_bd_phone(n) for n in nums_here):
                    break
                clean_cand = re.sub(r"^(?:pass|password|pin)\s*[:=\-]?\s*", "", cand, flags=re.IGNORECASE).strip()
                if 2 <= len(clean_cand) <= 30:
                    return clean_cand
    return None

def parse_work_message(text):
    lines = text.splitlines()
    all_tokens = re.findall(r"\d+", text)

    gp_nums, robi_nums, bl_nums = [], [], []
    line_phones = []
    ordered_phones = []
    for idx, line in enumerate(lines):
        nums_in_line = re.findall(r"\d+", line)
        phones_here = []
        for n in nums_in_line:
            p = normalize_bd_phone(n)
            if p:
                phones_here.append((p, line.strip()))
                ordered_phones.append((p, idx, line.strip()))
        line_phones.append(phones_here)

    for p, _, _ in ordered_phones:
        if p.startswith(("017", "013")):
            gp_nums.append(p)
        elif p.startswith(("018", "016")):
            robi_nums.append(p)
        elif p.startswith(("019", "014")):
            bl_nums.append(p)

    # বিশেষ রবি চেক: নিচে যদি ম্যাক্সিমাম 018/016 নাম্বার থাকে, আর উপরে OTP যাওয়ার জন্য ১টি 019/014 বা 018/016 থাকে
    is_robi_dominant = len(robi_nums) >= 1 and len(robi_nums) >= len(bl_nums)
    if is_robi_dominant and ordered_phones:
        first_p, first_idx, first_raw = ordered_phones[0]
        # উপরের প্রথম নাম্বারটি যদি 019/014 হয় এবং নিচে 018/016 থাকে, তবে ওই 019/014 BL গ্রুপে যাবে না—রবির Retail Code হবে!
        if first_p.startswith(("019", "014")) and len(bl_nums) == 1:
            bl_nums.remove(first_p)
            robi_code = first_p
            robi_pass = extract_smart_password(text, lines, first_idx)
            if not robi_pass:
                for tok in all_tokens:
                    if len(tok) in [4, 6, 8] and not normalize_bd_phone(tok):
                        robi_pass = tok
                        break
            return (None, None, gp_nums), (robi_code, robi_pass or "N/A", robi_nums), (None, None, [])

    smart_pass = extract_smart_password(text)
    gp_code, gp_pass = None, smart_pass
    robi_code, robi_pass = None, smart_pass
    bl_code, bl_pass = None, smart_pass

    for tok in all_tokens:
        if len(tok) == 8 and not gp_code:
            gp_code = tok
        elif len(tok) == 6 and not gp_pass:
            gp_pass = tok

    if robi_nums:
        candidate_code = None
        candidate_line_idx = 0
        for idx, phones_here in enumerate(line_phones):
            if len(phones_here) == 1:
                p, raw_l = phones_here[0]
                if p.startswith(("018", "016")):
                    has_label = bool(re.search(r"[a-zA-Z]", raw_l))
                    prev_empty = (idx == 0) or (lines[idx - 1].strip() == "")
                    next_empty = (idx == len(lines) - 1) or (lines[idx + 1].strip() == "")
                    if has_label or (prev_empty and next_empty):
                        candidate_code = p
                        candidate_line_idx = idx
                        break
        if candidate_code and len(robi_nums) > 1:
            robi_code = candidate_code
            robi_nums.remove(candidate_code)
        else:
            robi_code = robi_nums[0]
            for p, l_idx, _ in ordered_phones:
                if p == robi_code:
                    candidate_line_idx = l_idx
                    break

        if not robi_pass:
            robi_pass = extract_smart_password(text, lines, candidate_line_idx)
        if not robi_pass:
            for tok in all_tokens:
                if len(tok) in [4, 6, 8] and not normalize_bd_phone(tok):
                    robi_pass = tok
                    break
        if not robi_pass:
            robi_pass = "N/A"

    if bl_nums:
        six_digits = [tok for tok in all_tokens if len(tok) == 6]
        if len(six_digits) >= 2:
            bl_code = six_digits[0]
            if not bl_pass:
                bl_pass = six_digits[1]
        elif len(six_digits) == 1:
            bl_code = six_digits[0]
            if not bl_pass:
                bl_pass = six_digits[0]

    return (gp_code, gp_pass, gp_nums), (robi_code, robi_pass, robi_nums), (bl_code, bl_pass, bl_nums)

# ==================== CLIPBOARD PARSER ====================
def parse_clip_blocks(text):
    items = []
    pattern = re.compile(r'(?:[A-Z]\-?\d+\s*)?(\d{10})\s*(?:Pin\s*)?(\d{17})\s*(\d{4}-\d{2}-\d{2})', re.IGNORECASE)
    for m in pattern.finditer(text):
        items.append({"small": m.group(1), "big": m.group(2), "dob": m.group(3)})
    return items

def format_clip_card():
    total = len(clip_data["items"])
    idx = clip_data["idx"]
    if idx >= total:
        return (
            f"📋 <b>CLIPBOARD COMPLETED ✅</b>\n"
            f"📊 ছোট কপি: <b>{clip_data['small_used']}</b> | বড় কপি: <b>{clip_data['big_used']}</b> | মোট শেষ: <b>{clip_data['total_done']}</b>"
        )
    item = clip_data["items"][idx]
    return (
        f"📋 <b>CLIPBOARD ({idx+1}/{total})</b> | বাকি: <b>{total - idx}</b>\n"
        f"📊 ছোট: <b>{clip_data['small_used']}</b> | বড়: <b>{clip_data['big_used']}</b> | শেষ: <b>{clip_data['total_done']}</b>\n\n"
        f"🔹 <b>Small (১০ ডিজিট):</b> <code>{item['small']}</code>\n"
        f"🔸 <b>Big (১৭ ডিজিট):</b> <code>{item['big']}</code>\n"
        f"🎂 <b>DOB:</b> <code>{item['dob']}</code>"
    )

def get_clip_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)
    if clip_data["idx"] < len(clip_data["items"]):
        kb.add(
            InlineKeyboardButton("✅ Small কপি শেষ ➔ Next", callback_data="clipdone_small"),
            InlineKeyboardButton("✅ Big কপি শেষ ➔ Next", callback_data="clipdone_big")
        )
    kb.add(InlineKeyboardButton("❌ Close", callback_data="clipclose_0"))
    return kb

# ==================== REPORTS & LEDGER ====================
def generate_structured_reports(filter_prefix, is_monthly=False):
    matched_jobs = [j for j in jobs.values() if j["work_date"].startswith(filter_prefix)]
    title_header = "📊 <b>SPRINTER MONTHLY REPORT</b>" if is_monthly else "📊 <b>SPRINTER DAILY REPORT</b>"
    date_label = f"🗓️ Month: <b>{filter_prefix}</b>" if is_monthly else f"🗓️ Done Date: <b>{filter_prefix}</b>"

    admin_lines = [title_header, date_label, "━━━━━━━━━━━━━━━━━━━━━━"]
    if not matched_jobs:
        admin_lines.append("\nএই সময়ে কোনো কাজের রেকর্ড পাওয়া যায়নি।")
    else:
        operators = sorted(list(set(j["operator"] for j in matched_jobs)))
        grand_total = 0
        for op in operators:
            op_jobs = [j for j in matched_jobs if j["operator"] == op]
            admin_lines.append(f"\n⚙️ <b>Group: {op} CODE</b>")
            group_total = 0
            sprinters = sorted(list(set(j["receiver_clean"] for j in op_jobs)))
            for sp in sprinters:
                sp_jobs = [j for j in op_jobs if j["receiver_clean"] == sp]
                admin_lines.append(f"\n👤 <b>{sp}</b>")
                sp_total = 0
                sellers = sorted(list(set(j["seller_name"] for j in sp_jobs)))
                for sel in sellers:
                    sel_jobs = [j for j in sp_jobs if j["seller_name"] == sel]
                    admin_lines.append(f"📍 <b>{sel}</b>")
                    sub_total = 0
                    for j in sel_jobs:
                        done_cnt = j["done"]
                        sub_total += done_cnt
                        d_tag = f" ({j['work_date'][5:]})" if is_monthly else ""
                        admin_lines.append(f"<code>{j['code']}</code>{d_tag} — <b>{done_cnt}</b> পিস")
                    admin_lines.append(f"Sub-total: <b>{sub_total}</b> পিস")
                    sp_total += sub_total
                admin_lines.append(f"<b>Sprinter Total: {sp_total} পিস</b>")
                group_total += sp_total
            admin_lines.append(f"━━━━━━━━━━━━━━━━━━━━━━\n<b>Group Total ({op}): {group_total} পিস</b>")
            grand_total += group_total
        admin_lines.append(f"\n🏆 <b>ALL GROUP GRAND TOTAL: {grand_total} পিস</b>")

    admin_text = "\n".join(admin_lines)

    seller_reports = {}
    seller_ids = set(j["seller_id"] for j in matched_jobs if j.get("seller_id"))
    for sid in seller_ids:
        s_jobs = [j for j in matched_jobs if j.get("seller_id") == sid]
        s_anon = get_anon_name(sid, "Seller")
        s_lines = [
            "📊 <b>MY WORK REPORT</b>",
            date_label,
            f"🆔 ID: <b>{s_anon}</b>",
            "━━━━━━━━━━━━━━━━━━━━━━"
        ]
        s_tot = 0
        for j in s_jobs:
            s_tot += j["done"]
            s_lines.append(f"🔹 [{j['operator']}] <code>{j['code']}</code> — <b>{j['done']}</b> পিস (মোট: {len(j['numbers'])})")
        s_lines.append(f"━━━━━━━━━━━━━━━━━━━━━━\n✅ <b>আপনার সর্বমোট Done: {s_tot} পিস</b>")
        seller_reports[sid] = "\n".join(s_lines)

    sprinter_reports = {}
    sprinter_ids = set(j["sprinter_id"] for j in matched_jobs if j.get("sprinter_id"))
    for spid in sprinter_ids:
        sp_jobs = [j for j in matched_jobs if j.get("sprinter_id") == spid]
        sp_anon = get_anon_name(spid, "Sprinter")
        sp_lines = [
            "📊 <b>MY SPRINTER REPORT</b>",
            date_label,
            f"🆔 ID: <b>{sp_anon}</b>",
            "━━━━━━━━━━━━━━━━━━━━━━"
        ]
        sp_tot = 0
        for j in sp_jobs:
            sp_tot += j["done"]
            sp_lines.append(f"🔹 [{j['operator']}] <code>{j['code']}</code> — <b>{j['done']}</b> পিস")
        sp_lines.append(f"━━━━━━━━━━━━━━━━━━━━━━\n🏆 <b>Total Done: {sp_tot} পিস</b>")
        sprinter_reports[spid] = "\n".join(sp_lines)

    return admin_text, seller_reports, sprinter_reports

def build_payment_ledger_text():
    lines = [
        "💰 <b>ADMIN PRIVATE PAYMENT LEDGER</b>",
        f"🗓️ আপডেট: <b>{get_bd_now().strftime('%Y-%m-%d %I:%M %p')}</b>",
        f"⚙️ সেলার রেট: GP=<b>{seller_rates['GP']}</b> | ROBI=<b>{seller_rates['ROBI']}</b> | BL=<b>{seller_rates['BL']}</b>",
        f"⚙️ স্প্রিন্টার রেট: GP=<b>{sprinter_rates['GP']}</b> | ROBI=<b>{sprinter_rates['ROBI']}</b> | BL=<b>{sprinter_rates['BL']}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━",
        "\n💼 <b>১. সেলার-ওয়াইজ হিসাব:</b>"
    ]
    all_sellers = sorted(list(set([j["seller_name"] for j in jobs.values()] + list(seller_payments.keys()))))
    tot_sel_bill = tot_sel_paid = 0.0
    for sel in all_sellers:
        s_jobs = [j for j in jobs.values() if j["seller_name"] == sel]
        gp_d = sum(j["done"] for j in s_jobs if j["operator"] == "GP")
        rb_d = sum(j["done"] for j in s_jobs if j["operator"] == "ROBI")
        bl_d = sum(j["done"] for j in s_jobs if j["operator"] == "BL")
        bill = (gp_d * seller_rates["GP"]) + (rb_d * seller_rates["ROBI"]) + (bl_d * seller_rates["BL"])
        paid = sum(p["amount"] for p in seller_payments.get(sel, []))
        due = bill - paid
        tot_sel_bill += bill; tot_sel_paid += paid
        lines.append(f"📍 <b>{sel}</b> (GP={gp_d}, ROBI={rb_d}, BL={bl_d})\n   💵 বিল: <b>{bill:,.2f}</b> | জমা: <b>{paid:,.2f}</b> | বাকি: <b>{due:,.2f}</b>")

    lines.append("\n🏃 <b>২. স্প্রিন্টার-ওয়াইজ হিসাব:</b>")
    all_sprinters = sorted(list(set([j["receiver_clean"] for j in jobs.values() if j["receiver_clean"] != "Unassigned"] + list(sprinter_payments.keys()))))
    tot_sp_bill = tot_sp_paid = 0.0
    for sp in all_sprinters:
        sp_jobs = [j for j in jobs.values() if j["receiver_clean"] == sp]
        gp_d = sum(j["done"] for j in sp_jobs if j["operator"] == "GP")
        rb_d = sum(j["done"] for j in sp_jobs if j["operator"] == "ROBI")
        bl_d = sum(j["done"] for j in sp_jobs if j["operator"] == "BL")
        bill = (gp_d * sprinter_rates["GP"]) + (rb_d * sprinter_rates["ROBI"]) + (bl_d * sprinter_rates["BL"])
        paid = sum(p["amount"] for p in sprinter_payments.get(sp, []))
        due = bill - paid
        tot_sp_bill += bill; tot_sp_paid += paid
        lines.append(f"👤 <b>{sp}</b> (GP={gp_d}, ROBI={rb_d}, BL={bl_d})\n   💵 প্রাপ্য: <b>{bill:,.2f}</b> | পরিশোধ: <b>{paid:,.2f}</b> | বাকি: <b>{due:,.2f}</b>")

    lines.append(f"\n━━━━━━━━━━━━━━━━━━━━━━\n🏦 <b>সেলার বাকি: {(tot_sel_bill - tot_sel_paid):,.2f} | স্প্রিন্টার বাকি: {(tot_sp_bill - tot_sp_paid):,.2f}</b>")
    return "\n".join(lines)

def create_payment_pdf():
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "ADMIN CONFIDENTIAL PAYMENT LEDGER", ln=True, align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 7, f"Generated: {get_bd_now().strftime('%Y-%m-%d %I:%M %p')}", ln=True, align="C")
    pdf.ln(5)
    all_sellers = sorted(list(set([j["seller_name"] for j in jobs.values()] + list(seller_payments.keys()))))
    for sel in all_sellers:
        s_jobs = [j for j in jobs.values() if j["seller_name"] == sel]
        gp_d = sum(j["done"] for j in s_jobs if j["operator"] == "GP")
        rb_d = sum(j["done"] for j in s_jobs if j["operator"] == "ROBI")
        bl_d = sum(j["done"] for j in s_jobs if j["operator"] == "BL")
        bill = (gp_d * seller_rates["GP"]) + (rb_d * seller_rates["ROBI"]) + (bl_d * seller_rates["BL"])
        paid = sum(p["amount"] for p in seller_payments.get(sel, []))
        safe_sel = sel.encode('latin-1', 'replace').decode('latin-1')
        pdf.cell(0, 7, f"Seller: {safe_sel} | Bill: {bill:.2f} | Paid: {paid:.2f} | Due: {bill-paid:.2f}", ln=True)
    buf = io.BytesIO()
    buf.write(pdf.output())
    buf.seek(0)
    return buf

def create_pdf_report(filter_prefix, is_monthly=False):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "SPRINTER MONTHLY REPORT" if is_monthly else "SPRINTER DAILY REPORT", ln=True, align="C")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Period: {filter_prefix}", ln=True, align="C")
    pdf.ln(5)
    matched_jobs = [j for j in jobs.values() if j["work_date"].startswith(filter_prefix)]
    grand_total = 0
    for j in matched_jobs:
        grand_total += j["done"]
        safe_sp = j["receiver_clean"].encode('latin-1', 'replace').decode('latin-1')
        pdf.cell(0, 6, f"[{j['operator']}] {j['code']} | Sprinter: {safe_sp} | Done: {j['done']} pcs", ln=True)
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 10, f"GRAND TOTAL: {grand_total} pcs", ln=True)
    buf = io.BytesIO()
    buf.write(pdf.output())
    buf.seek(0)
    return buf

def create_hourly_candle_chart():
    now = get_bd_now()
    today_str = now.strftime("%Y-%m-%d")
    hours = list(range(8, 24))
    counts = [0] * len(hours)
    for d_str, hr, sp, cnt in hourly_logs:
        if d_str == today_str and 8 <= hr <= 23:
            counts[hr - 8] += cnt
    fig, ax = plt.subplots(figsize=(9, 4.5), dpi=130)
    fig.patch.set_facecolor('#12161f')
    ax.set_facecolor('#181d27')
    cum = 0
    for i, h in enumerate(hours):
        c = counts[i]
        color = '#00e676' if c > 0 else '#546e7a'
        ax.plot([i, i], [cum, cum + c + (1 if c > 0 else 0)], color=color, linewidth=1.5)
        ax.bar(i, max(0.4, float(c)), bottom=cum, width=0.55, color=color, edgecolor=color)
        cum += c
    ax.set_xticks(range(len(hours)))
    ax.set_xticklabels([f"{h:02d}:00" for h in hours], rotation=45, color='#cfd8dc', fontsize=8)
    ax.tick_params(axis='y', colors='#cfd8dc')
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    plt.close(fig)
    buf.seek(0)
    return buf, f"🕯️ <b>HOURLY WORK CANDLE ({today_str})</b>"

def midnight_report_scheduler():
    global last_report_date
    while True:
        try:
            now = get_bd_now()
            today_str = now.strftime("%Y-%m-%d")
            if now.hour == 0 and now.minute == 0 and last_report_date != today_str:
                last_report_date = today_str
                yesterday_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")
                admin_rep, seller_reps, sprinter_reps = generate_structured_reports(yesterday_str)
                if ADMIN_ID: bot.send_message(ADMIN_ID, admin_rep)
                for sid, s_txt in seller_reps.items():
                    try: bot.send_message(sid, s_txt)
                    except Exception: pass
                for spid, sp_txt in sprinter_reps.items():
                    try: bot.send_message(spid, sp_txt)
                    except Exception: pass
                save_backup_to_github()
        except Exception:
            pass
        time.sleep(20)

# ==================== START & ROLE SETUP ====================
@bot.message_handler(commands=['start'])
def start_cmd(message):
    global ADMIN_ID
    uid = message.from_user.id
    if message.chat.type == 'private':
        if uid in pending_join:
            kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
            kb.add(KeyboardButton("📱 Share My Contact (নম্বর ভেরিফাই করুন)", request_contact=True))
            bot.send_message(uid, "🔒 <b>বাধ্যতামূলক ভেরিফিকেশন!</b>\nনিচের বাটনে চাপ দিয়ে আপনার নম্বর শেয়ার করুন:", reply_markup=kb)
            return

        if not ADMIN_ID or uid == ADMIN_ID:
            ADMIN_ID = uid
            trigger_async_backup()
            bot.send_message(
                uid,
                "✅ <b>Rolexbot Master Admin Panel (100% Privacy & Auto-Vanish Active)</b>\n\n"
                "📌 <b>গ্রুপ সেটআপ:</b> <code>/setseller</code> | <code>/setgp</code> | <code>/setrobi</code> | <code>/setbl</code>\n"
                "🔐 <b>রোল সেট (Admin):</b> <code>/makeseller USER_ID</code> বা <code>/makesprinter USER_ID</code>",
                reply_markup=get_admin_home_kb()
            )
            return

        role = user_roles.get(uid)
        if role == "seller":
            bot.send_message(uid, f"👋 স্বাগতম <b>{get_anon_name(uid, 'Seller')}</b>!\nকাজ পাঠাতে নিচের <b>📤 Submit Work</b> বাটনে চাপ দিন:", reply_markup=get_seller_home_kb())
        elif role == "sprinter":
            bot.send_message(uid, f"👋 স্বাগতম <b>{get_anon_name(uid, 'Sprinter')}</b>!\nআপনার কাজের ড্যাশবোর্ড নিচে দেওয়া হলো:", reply_markup=get_sprinter_home_kb())
        else:
            kb = InlineKeyboardMarkup(row_width=2)
            kb.add(
                InlineKeyboardButton("💼 আমি Seller (কাজ দেব)", callback_data=f"setrole_seller_{uid}"),
                InlineKeyboardButton("🏃 আমি Sprinter (কাজ করব)", callback_data=f"setrole_sprinter_{uid}")
            )
            bot.send_message(uid, "👋 স্বাগতম! আপনার অ্যাকাউন্টের ধরন বেছে নিন (সবার পরিচয় ১০০% গোপন থাকবে):", reply_markup=kb)

# ==================== SELLER SUBMIT WORK WIZARD ====================
def show_area_selection(chat_id, uid):
    kb = InlineKeyboardMarkup(row_width=2)
    btns = [InlineKeyboardButton(f"📍 {a}", callback_data=f"swarea_{a}") for a in seller_areas]
    kb.add(*btns)
    kb.add(InlineKeyboardButton("➕ New Area", callback_data="swarea_NEW"), InlineKeyboardButton("❌ Cancel Submit", callback_data="swcancel_0"))
    bot.send_message(chat_id, "📍 <b>ধাপ ১: Area / Location নির্বাচন করুন:</b>", reply_markup=kb)

@bot.message_handler(func=lambda m: m.chat.type == 'private' and m.text == "📤 Submit Work")
def start_submit_work_wizard(message):
    uid = message.from_user.id
    user_roles[uid] = "seller"
    submit_sessions[uid] = {"step": "area"}
    show_area_selection(message.chat.id, uid)

# ==================== PRIVATE HOME BUTTON HANDLERS ====================
@bot.message_handler(func=lambda m: m.chat.type == 'private' and m.text in ["📊 My Report", "📦 My Active Jobs", "⚡ My Active Jobs", "📈 Live Report", "📌 My Status", "🧮 Daily Calculate", "🆘 Support", "💬 Chat Admin", "⚠️ My Problems", "💳 My Wallet", "📋 Clipboard Tool", "📂 Dataset Info"])
def user_private_buttons(message):
    uid = message.from_user.id
    txt = message.text
    today_str = get_bd_now().strftime("%Y-%m-%d")

    if txt in ["📊 My Report", "📈 Live Report"]:
        _, seller_reps, sprinter_reps = generate_structured_reports(today_str)
        rep = seller_reps.get(uid) or sprinter_reps.get(uid) or "📊 আজ এখনো কোনো কাজের রিপোর্ট জমা হয়নি।"
        bot.send_message(uid, rep)
    elif txt in ["📦 My Active Jobs", "⚡ My Active Jobs"]:
        my_j = [j for j in jobs.values() if (j.get("seller_id") == uid or j.get("sprinter_id") == uid) and j["current_idx"] < len(j["numbers"])]
        if not my_j:
            bot.send_message(uid, "📦 বর্তমানে আপনার কোনো রানিং জব নেই।")
        else:
            lines = ["⚡ <b>আপনার রানিং জবসমূহ:</b>\n"]
            for jid, j in jobs.items():
                if (j.get("seller_id") == uid or j.get("sprinter_id") == uid) and j["current_idx"] < len(j["numbers"]):
                    lines.append(f"🔹 <b>#{jid}</b> [{j['operator']}] Code: <code>{j['code']}</code> — Done: {j['done']}/{len(j['numbers'])}")
            bot.send_message(uid, "\n".join(lines))
    elif txt == "📌 My Status":
        anon_id = get_anon_name(uid, "Seller" if user_roles.get(uid) == "seller" else "Sprinter")
        bot.send_message(uid, f"📌 <b>আপনার গোপন আইডি:</b> <code>{anon_id}</code>\n🔒 স্ট্যাটাস: <b>Active & 100% Anonymous</b>")
    elif txt == "💳 My Wallet":
        s_jobs = [j for j in jobs.values() if j.get("seller_id") == uid]
        sp_jobs = [j for j in jobs.values() if j.get("sprinter_id") == uid]
        if user_roles.get(uid) == "sprinter" or sp_jobs:
            tot = sum(j["done"] * sprinter_rates.get(j["operator"], 0) for j in sp_jobs)
            bot.send_message(uid, f"💳 <b>MY WALLET ({get_anon_name(uid, 'Sprinter')})</b>\n💵 সর্বমোট প্রাপ্য আয়: <b>{tot:,.2f}</b> টাকা")
        else:
            tot = sum(j["done"] * seller_rates.get(j["operator"], 0) for j in s_jobs)
            bot.send_message(uid, f"💳 <b>MY WALLET ({get_anon_name(uid, 'Seller')})</b>\n💵 সর্বমোট কাজের বিল: <b>{tot:,.2f}</b> টাকা")
    elif txt in ["💬 Chat Admin", "🆘 Support", "⚠️ My Problems"]:
        waiting_admin_bridge[uid] = True
        bot.send_message(uid, "🔒 <b>সরাসরি Admin সাপোর্ট চালু হয়েছে!</b>\nআপনার মেসেজ বা সমস্যার কথা লিখুন—এটি শুধু Admin দেখতে পাবেন:")
    elif txt == "📋 Clipboard Tool":
        if not clip_data["items"]:
            bot.send_message(uid, "📋 ক্লিপবোর্ড বর্তমানে খালি।")
        else:
            bot.send_message(uid, format_clip_card(), reply_markup=get_clip_keyboard())
    elif txt == "📂 Dataset Info":
        bot.send_message(uid, "📂 <b>Dataset / Smartfill System:</b>\nগ্রুপের জব কার্ড থেকে সরাসরি <b>📂 Dataset</b> বাটনে চাপ দিয়ে ডাটা ব্যবহার করতে পারবেন।")
    elif txt == "🧮 Daily Calculate":
        bot.send_message(uid, "🧮 আজকের হিসাব দেখতে <b>📊 My Report</b> বা <b>💳 My Wallet</b> বাটনে চাপ দিন।")

# ==================== ADMIN COMMANDS & HOME BUTTONS ====================
@bot.message_handler(commands=['setrate', 'setsprate', 'addpay', 'addsppay', 'makeseller', 'makesprinter'])
def admin_commands(message):
    if message.chat.type != 'private' or not is_admin(message.from_user.id):
        return
    parts = message.text.strip().split()
    cmd = parts[0].lower()

    if cmd in ['/makeseller', '/makesprinter'] and len(parts) >= 2:
        t_uid = int(parts[1])
        user_roles[t_uid] = "seller" if cmd == '/makeseller' else "sprinter"
        trigger_async_backup(force=True)
        bot.reply_to(message, f"✅ ইউজার <code>{t_uid}</code> কে <b>{user_roles[t_uid]}</b> হিসেবে সেট করা হয়েছে।")
        return

    if cmd in ['/setrate', '/setsprate']:
        if len(parts) < 3 or parts[1].upper() not in ["GP", "ROBI", "BL"]:
            bot.reply_to(message, f"⚠️ সঠিক নিয়ম: <code>{cmd} GP 50</code>")
            return
        op, rate = parts[1].upper(), float(parts[2])
        if cmd == '/setrate': seller_rates[op] = rate
        else: sprinter_rates[op] = rate
        trigger_async_backup(force=True)
        bot.reply_to(message, f"✅ <b>{op}</b> রেট সেট হয়েছে: <b>{rate}</b> টাকা/পিস")
        return

    if cmd in ['/addpay', '/addsppay'] and len(parts) >= 3:
        amt = float(parts[-1])
        person_name = " ".join(parts[1:-1])
        entry = {"date": get_bd_now().strftime("%Y-%m-%d"), "amount": amt}
        if cmd == '/addpay': seller_payments.setdefault(person_name, []).append(entry)
        else: sprinter_payments.setdefault(person_name, []).append(entry)
        trigger_async_backup(force=True)
        bot.reply_to(message, f"💰 <b>{person_name}</b>-এর <b>{amt:,.2f}</b> টাকা রেকর্ড হয়েছে।")

@bot.message_handler(commands=['setseller', 'setgp', 'setrobi', 'setbl'])
def set_groups_cmd(message):
    global SELLER_GROUP_ID, GP_GROUP_ID, ROBI_GROUP_ID, BL_GROUP_ID, ADMIN_ID
    if message.chat.type not in ['group', 'supergroup']:
        return
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    ADMIN_ID = message.from_user.id
    cmd = message.text.split()[0].lower()
    if cmd == '/setseller': SELLER_GROUP_ID = message.chat.id
    elif cmd == '/setgp': GP_GROUP_ID = message.chat.id
    elif cmd == '/setrobi': ROBI_GROUP_ID = message.chat.id
    elif cmd == '/setbl': BL_GROUP_ID = message.chat.id
    try:
        bot.set_chat_permissions(message.chat.id, ChatPermissions(can_send_messages=True))
    except Exception:
        pass
    trigger_async_backup(force=True)
    bot.reply_to(message, f"✅ গ্রুপ সেট ও অ্যান্টি-চ্যাট ফিল্টার চালু হয়েছে! (ID: <code>{message.chat.id}</code>)")

@bot.message_handler(commands=['clip'])
def set_clip(message):
    if not is_admin(message.from_user.id): return
    raw_text = message.reply_to_message.text if (message.reply_to_message and message.reply_to_message.text) else message.text.replace('/clip', '', 1).strip()
    items = parse_clip_blocks(raw_text)
    if not items:
        bot.reply_to(message, "⚠️ সঠিক NID/Pin/DOB লিস্ট পাওয়া যায়নি!")
        return
    clip_data.update({"items": items, "idx": 0, "small_used": 0, "big_used": 0, "total_done": 0})
    bot.reply_to(message, f"📋 মোট <b>{len(items)}</b> টি সেট Clip-এ সেভ হয়েছে!")

@bot.message_handler(func=lambda m: m.chat.type == 'private' and m.text in ["📊 Live Dashboard", "🕯️ Hourly Candle", "📑 Today Report", "⏮️ Yesterday Report", "📆 Monthly Report", "📄 Work PDF", "💰 Payment Ledger", "🧾 Payment PDF", "💾 Backup Now", "🟢 Bot ON", "🔴 Bot OFF"])
def admin_home_buttons(message):
    global BOT_ACTIVE
    if not is_admin(message.from_user.id): return
    now = get_bd_now()
    today_str = now.strftime("%Y-%m-%d")
    yesterday_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    this_month_str = now.strftime("%Y-%m")
    last_month_str = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")

    if message.text in ["📊 Live Dashboard", "📑 Today Report"]:
        admin_rep, _, _ = generate_structured_reports(today_str)
        bot.send_message(message.chat.id, admin_rep, reply_markup=get_admin_home_kb())
    elif message.text == "⏮️ Yesterday Report":
        admin_rep, _, _ = generate_structured_reports(yesterday_str)
        bot.send_message(message.chat.id, admin_rep, reply_markup=get_admin_home_kb())
    elif message.text == "📆 Monthly Report":
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton(f"📆 চলতি মাস ({this_month_str})", callback_data=f"getmrep_{this_month_str}"),
            InlineKeyboardButton(f"⏮️ গত মাস ({last_month_str})", callback_data=f"getmrep_{last_month_str}"),
            InlineKeyboardButton("📄 চলতি মাস PDF", callback_data=f"getmpdf_{this_month_str}"),
            InlineKeyboardButton("📄 গত মাস PDF", callback_data=f"getmpdf_{last_month_str}")
        )
        bot.send_message(message.chat.id, "📆 <b>কোন মাসের রিপোর্ট বা PDF দেখতে চান?</b>", reply_markup=kb)
    elif message.text == "🕯️ Hourly Candle":
        img_buf, caption_txt = create_hourly_candle_chart()
        bot.send_photo(message.chat.id, img_buf, caption=caption_txt, reply_markup=get_admin_home_kb())
    elif message.text == "📄 Work PDF":
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton(f"📄 আজকের PDF ({today_str})", callback_data=f"getpdf_{today_str}"),
            InlineKeyboardButton(f"⏮️ গতকালের PDF ({yesterday_str})", callback_data=f"getpdf_{yesterday_str}")
        )
        bot.send_message(message.chat.id, "📄 <b>কোন দিনের কাজের PDF ডাউনলোড করবেন?</b>", reply_markup=kb)
    elif message.text == "💰 Payment Ledger":
        bot.send_message(message.chat.id, build_payment_ledger_text(), reply_markup=get_admin_home_kb())
    elif message.text == "🧾 Payment PDF":
        pay_buf = create_payment_pdf()
        bot.send_document(message.chat.id, pay_buf, visible_file_name=f"Private_Payment_Ledger_{today_str}.pdf", reply_markup=get_admin_home_kb())
    elif message.text == "💾 Backup Now":
        save_backup_to_github()
        bot.send_message(message.chat.id, "💾 <b>সব ডাটা নিরাপদে GitHub-এ ব্যাকআপ সেভ হয়েছে!</b>", reply_markup=get_admin_home_kb())
    elif message.text == "🟢 Bot ON":
        BOT_ACTIVE = True
        bot.send_message(message.chat.id, "🟢 <b>বট চালু (ON) করা হয়েছে!</b>", reply_markup=get_admin_home_kb())
    elif message.text == "🔴 Bot OFF":
        BOT_ACTIVE = False
        bot.send_message(message.chat.id, "🔴 <b>বট বন্ধ (OFF) করা হয়েছে!</b>", reply_markup=get_admin_home_kb())

# ==================== DISPATCH JOB TO GROUP ====================
def create_and_dispatch_job(seller_uid, sender_real_name, retail_code, password, numbers, operator, area=""):
    global job_counter
    group_map = {"GP": GP_GROUP_ID, "ROBI": ROBI_GROUP_ID, "BL": BL_GROUP_ID}
    target_chat = group_map.get(operator)
    if not target_chat:
        bot.send_message(seller_uid, f"⚠️ <b>{operator} Group</b> এখনো সেট করা হয়নি! অ্যাডমিনকে গ্রুপে <code>/set{operator.lower()}</code> দিতে বলুন।")
        return None

    job_counter += 1
    jid = job_counter
    now = get_bd_now()
    seller_anon = get_anon_name(seller_uid, "Seller")

    jobs[jid] = {
        "code": retail_code or "N/A", "password": password or "N/A", "operator": operator,
        "area": area,
        "date": now.strftime("%Y-%m-%d %I:%M %p"),
        "work_date": now.strftime("%Y-%m-%d"),
        "seller_name": sender_real_name, "seller_anon": seller_anon, "seller_id": seller_uid,
        "receiver": "Waiting...", "receiver_anon": "Waiting...", "receiver_clean": "Unassigned", "sprinter_id": None,
        "reacted": False, "timer_sec": 0, "timer_label": "OFF", "waiting": False,
        "chat_open": False, "show_list": False, "numbers": numbers,
        "statuses": ["🟣"] * len(numbers), "current_idx": 0,
        "done": 0, "noe": 0, "serv": 0,
        "seller_chat_id": seller_uid, "target_chat_id": target_chat,
        "otp_note": "", "temp_otp_msgs": []
    }

    sent = bot.send_message(target_chat, format_post(jid), reply_markup=get_keyboard(jid))
    jobs[jid]["msg_id"] = sent.message_id
    msg_to_job[sent.message_id] = jid
    trigger_async_backup()
    return jid

# ==================== MESSAGE ROUTER ====================
@bot.message_handler(content_types=['text', 'photo', 'document', 'video', 'voice', 'sticker'])
def handle_all_messages(message):
    global ADMIN_ID
    uid = message.from_user.id
    chat_id = message.chat.id

    if message.chat.type in ['group', 'supergroup']:
        if uid in waiting_proof and message.content_type == 'photo':
            jid = waiting_proof.pop(uid)
            try: bot.delete_message(chat_id, message.message_id)
            except Exception: pass
            if jid in jobs:
                j = jobs[jid]
                photo_id = message.photo[-1].file_id
                waiting_otp_input[j["seller_id"]] = jid
                kb = InlineKeyboardMarkup(row_width=2)
                kb.add(
                    InlineKeyboardButton("📥 Submit OTP", callback_data=f"selsubotp_{jid}"),
                    InlineKeyboardButton("⏭️ Next Code", callback_data=f"selnextcode_{jid}")
                )
                m1 = bot.send_photo(
                    j["seller_id"], photo_id,
                    caption=f"📸 <b>OTP Request (With Proof) — #{jid} [{j['operator']}]</b>\n🔹 Retail: <code>{j['code']}</code>\n\n👇 সরাসরি ৬-ডিজিটের OTP কোডটি এখানে লিখে পাঠান:",
                    reply_markup=kb
                )
                track_temp_msg(jid, j["seller_id"], m1.message_id)
            return

        if not is_admin(uid):
            try: bot.delete_message(chat_id, message.message_id)
            except Exception: pass
            return

    if message.chat.type == 'private':
        if uid in waiting_admin_bridge and message.text:
            waiting_admin_bridge.pop(uid)
            role_label = "Seller" if user_roles.get(uid) == "seller" else "Sprinter"
            anon_id = get_anon_name(uid, role_label)
            if ADMIN_ID:
                bot.send_message(ADMIN_ID, f"📩 <b>নতুন মেসেজ ({anon_id} | Real: {message.from_user.first_name} | ID: <code>{uid}</code>):</b>\n\n{message.text}\n\n<i>(রিপ্লাই দিতে লিখুন: <code>/reply {uid} আপনার_মেসেজ</code>)</i>")
            bot.send_message(uid, "✅ আপনার মেসেজ গোপনীয়তার সাথে Admin-এর কাছে পাঠানো হয়েছে!")
            return

        if uid in waiting_new_area and message.text:
            waiting_new_area.remove(uid)
            new_a = message.text.strip()[:30]
            if new_a not in seller_areas:
                seller_areas.append(new_a)
                trigger_async_backup(force=True)
            submit_sessions[uid] = {"step": "operator", "area": new_a}
            kb = InlineKeyboardMarkup(row_width=3)
            kb.add(
                InlineKeyboardButton("🟢 GP", callback_data="swop_GP"),
                InlineKeyboardButton("🔴 ROBI / Airtel", callback_data="swop_ROBI"),
                InlineKeyboardButton("🟠 BL", callback_data="swop_BL")
            )
            bot.send_message(uid, f"✅ নতুন এরিয়া <b>{new_a}</b> সেভ হয়েছে!\n\n⚙️ <b>ধাপ ২: অপারেটর নির্বাচন করুন:</b>", reply_markup=kb)
            return

        if uid in waiting_otp_input and message.text:
            otp_match = re.fullmatch(r"\d{6}", message.text.strip())
            if otp_match:
                jid = waiting_otp_input.pop(uid)
                try: bot.delete_message(uid, message.message_id)
                except Exception: pass
                if jid in jobs:
                    j = jobs[jid]
                    otp_code = otp_match.group(0)
                    kb = InlineKeyboardMarkup(row_width=2)
                    kb.add(
                        InlineKeyboardButton("📋 OTP COPY", callback_data=f"otpcopy_{jid}_{otp_code}"),
                        InlineKeyboardButton("✅ Done", callback_data=f"otpres_done_{jid}"),
                        InlineKeyboardButton("❌ Wrong", callback_data=f"otpres_nomatch_{jid}"),
                        InlineKeyboardButton("⏳ Expire", callback_data=f"otpres_exp_{jid}")
                    )
                    m_sp = bot.send_message(
                        j["target_chat_id"],
                        f"🔑 <b>OTP RECEIVED (#{jid})</b>\n🔹 Retail: <code>{j['code']}</code>\n🔢 <b>OTP:</b> <code>{otp_code}</code>\n\n👇 কাজ শেষ হলে <b>✅ Done</b> চাপুন (সব মেসেজ অটো ভ্যানিশ হয়ে যাবে):",
                        reply_markup=kb
                    )
                    track_temp_msg(jid, j["target_chat_id"], m_sp.message_id)
                    m_sel = bot.send_message(uid, f"✅ OTP (<code>{otp_code}</code>) পাঠানো হয়েছে (#{jid})!")
                    track_temp_msg(jid, uid, m_sel.message_id)
                return

        if uid in submit_sessions and submit_sessions[uid].get("step") == "paste" and message.text:
            if not BOT_ACTIVE:
                bot.send_message(uid, "🔴 বট বর্তমানে বন্ধ আছে।")
                return
            sess = submit_sessions[uid]
            (gp_code, gp_pass, gp_nums), (robi_code, robi_pass, robi_nums), (bl_code, bl_pass, bl_nums) = parse_work_message(message.text)

            op = sess.get("operator")
            parsed_list = []
            if op == "GP" and gp_nums and gp_code:
                parsed_list.append(("GP", gp_code, gp_pass or "N/A", gp_nums))
            elif op == "ROBI" and robi_nums and robi_code:
                parsed_list.append(("ROBI", robi_code, robi_pass or "N/A", robi_nums))
            elif op == "BL" and bl_nums and bl_code:
                parsed_list.append(("BL", bl_code, bl_pass or "N/A", bl_nums))
            else:
                if gp_nums and gp_code: parsed_list.append(("GP", gp_code, gp_pass or "N/A", gp_nums))
                if robi_nums and robi_code: parsed_list.append(("ROBI", robi_code, robi_pass or "N/A", robi_nums))
                if bl_nums and bl_code: parsed_list.append(("BL", bl_code, bl_pass or "N/A", bl_nums))

            if not parsed_list:
                bot.send_message(uid, "⚠️ সঠিক কোড, পাসওয়ার্ড বা ফোন নম্বর পাওয়া যায়নি! আবার চেক করে পেস্ট করুন।")
                return

            sess["parsed_list"] = parsed_list
            sess["step"] = "preview"

            dup_notes = []
            for p_op, p_code, _, _ in parsed_list:
                old_j = [oid for oid, oj in jobs.items() if oj["code"] == p_code]
                if old_j:
                    dup_notes.append(f"⚠️ ডুপ্লিকেট সতর্কতা: কোড <code>{p_code}</code> আগেও <b>#{old_j[-1]}</b> নম্বরে সাবমিট হয়েছিল!")

            preview_lines = [
                "🔍 <b>WORK VERIFICATION PREVIEW</b>",
                f"📍 Area: <b>{sess.get('area', 'General')}</b>",
                "━━━━━━━━━━━━━━━━━━━━━━"
            ]
            for p_op, p_code, p_pass, p_nums in parsed_list:
                preview_lines.append(
                    f"⚙️ Operator: <b>{p_op}</b>\n"
                    f"🔹 Retail Code: <code>{p_code}</code>\n"
                    f"🔑 Password: <code>{p_pass}</code>\n"
                    f"📦 Numbers: <b>{len(p_nums)} ✅</b>\n"
                )
            if dup_notes:
                preview_lines.append("\n".join(dup_notes))

            kb = InlineKeyboardMarkup(row_width=2)
            kb.add(
                InlineKeyboardButton("✅ Submit Code", callback_data="swconfirm_0"),
                InlineKeyboardButton("✏️ Edit", callback_data="swedit_0")
            )
            kb.add(InlineKeyboardButton("❌ Cancel", callback_data="swcancel_0"))
            bot.send_message(uid, "\n".join(preview_lines), reply_markup=kb)
            return

        if message.text and (is_admin(uid) or chat_id == SELLER_GROUP_ID):
            if not BOT_ACTIVE: return
            (gp_code, gp_pass, gp_nums), (robi_code, robi_pass, robi_nums), (bl_code, bl_pass, bl_nums) = parse_work_message(message.text)
            if gp_nums and gp_code: create_and_dispatch_job(uid, message.from_user.first_name, gp_code, gp_pass, gp_nums, "GP")
            if robi_nums and robi_code: create_and_dispatch_job(uid, message.from_user.first_name, robi_code, robi_pass, robi_nums, "ROBI")
            if bl_nums and bl_code: create_and_dispatch_job(uid, message.from_user.first_name, bl_code, bl_pass, bl_nums, "BL")
        elif message.text and not message.text.startswith("/"):
            bot.send_message(uid, "ℹ️ কাজ পাঠাতে নিচের <b>📤 Submit Work</b> বাটনে চাপ দিন!", reply_markup=get_seller_home_kb())

@bot.message_handler(commands=['reply'])
def admin_reply_bridge(message):
    if message.chat.type != 'private' or not is_admin(message.from_user.id):
        return
    parts = message.text.split(maxsplit=2)
    if len(parts) < 3:
        bot.reply_to(message, "⚠️ নিয়ম: <code>/reply USER_ID মেসেজ</code>")
        return
    t_uid, reply_txt = int(parts[1]), parts[2]
    try:
        bot.send_message(t_uid, f"📩 <b>Admin Reply:</b>\n{reply_txt}")
        bot.reply_to(message, "✅ রিপ্লাই পাঠানো হয়েছে!")
    except Exception as e:
        bot.reply_to(message, f"⚠️ পাঠানো যায়নি: {e}")

# ==================== REACTION CLAIM ====================
@bot.message_reaction_handler()
def handle_reaction(reaction):
    if not BOT_ACTIVE: return
    msg_id, chat_id = reaction.message_id, reaction.chat.id
    if msg_id in msg_to_job and reaction.new_reaction:
        jid = msg_to_job[msg_id]
        if jid in jobs and not jobs[jid].get("reacted", False):
            jobs[jid]["reacted"] = True
            if reaction.user:
                sp_uid = reaction.user.id
                user_roles[sp_uid] = "sprinter"
                jobs[jid]["receiver"] = f"Sprinter {reaction.user.first_name}"
                jobs[jid]["receiver_clean"] = reaction.user.first_name
                jobs[jid]["receiver_anon"] = get_anon_name(sp_uid, "Sprinter")
                jobs[jid]["sprinter_id"] = sp_uid
            update_main_message(jid, chat_id, msg_id)
            trigger_async_backup()

# ==================== CALLBACK BUTTON HANDLER ====================
@bot.callback_query_handler(func=lambda call: True)
def handle_buttons(call):
    if not BOT_ACTIVE:
        bot.answer_callback_query(call.id, "🔴 বট অফ রাখা হয়েছে!", show_alert=True); return
    parts = call.data.split('_')
    action = parts[0]
    uid = call.from_user.id

    if action == "setrole":
        role, t_uid = parts[1], int(parts[2])
        user_roles[t_uid] = role
        trigger_async_backup(force=True)
        try: bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception: pass
        if role == "seller":
            bot.send_message(t_uid, f"✅ আপনার অ্যাকাউন্ট <b>{get_anon_name(t_uid, 'Seller')}</b> হিসেবে সেট হয়েছে!", reply_markup=get_seller_home_kb())
        else:
            bot.send_message(t_uid, f"✅ আপনার অ্যাকাউন্ট <b>{get_anon_name(t_uid, 'Sprinter')}</b> হিসেবে সেট হয়েছে!", reply_markup=get_sprinter_home_kb())
        return

    if action == "swarea":
        val = "_".join(parts[1:])
        if val == "NEW":
            waiting_new_area.add(uid)
            bot.edit_message_text("✏️ নতুন এরিয়ার নাম লিখে পাঠান:", call.message.chat.id, call.message.message_id)
            return
        submit_sessions[uid] = {"step": "operator", "area": val}
        kb = InlineKeyboardMarkup(row_width=3)
        kb.add(
            InlineKeyboardButton("🟢 GP", callback_data="swop_GP"),
            InlineKeyboardButton("🔴 ROBI / Airtel", callback_data="swop_ROBI"),
            InlineKeyboardButton("🟠 BL", callback_data="swop_BL")
        )
        kb.add(InlineKeyboardButton("🔄 Change Area", callback_data="swbackarea_0"), InlineKeyboardButton("❌ Cancel", callback_data="swcancel_0"))
        bot.edit_message_text(f"📍 Area: <b>{val}</b>\n\n⚙️ <b>ধাপ ২: অপারেটর নির্বাচন করুন:</b>", call.message.chat.id, call.message.message_id, reply_markup=kb)
        return

    if action == "swbackarea":
        try: bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception: pass
        show_area_selection(call.message.chat.id, uid)
        return

    if action == "swop":
        op = parts[1]
        sess = submit_sessions.setdefault(uid, {})
        sess["operator"] = op
        sess["step"] = "paste"
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("❌ Cancel Submit", callback_data="swcancel_0"))
        bot.edit_message_text(
            f"📍 Area: <b>{sess.get('area', 'General')}</b> | ⚙️ Operator: <b>{op}</b>\n\n"
            f"📥 <b>ধাপ ৩: এখন আপনার কাজের মেসেজটি পেস্ট করে পাঠান:</b>\n"
            f"<code>Retail Code:\nPass:\nNumbers:</code>",
            call.message.chat.id, call.message.message_id, reply_markup=kb
        )
        return

    if action == "swedit":
        if uid in submit_sessions:
            submit_sessions[uid]["step"] = "paste"
        bot.edit_message_text("✏️ সংশোধিত মেসেজটি আবার পেস্ট করে পাঠান:", call.message.chat.id, call.message.message_id)
        return

    if action == "swcancel":
        submit_sessions.pop(uid, None)
        bot.edit_message_text("❌ কাজ সাবমিট বাতিল করা হয়েছে।", call.message.chat.id, call.message.message_id)
        return

    if action == "swconfirm":
        sess = submit_sessions.pop(uid, None)
        if not sess or not sess.get("parsed_list"):
            bot.answer_callback_query(call.id, "⚠️ সেশন শেষ হয়ে গেছে, আবার Submit Work দিন।", show_alert=True); return
        created_ids = []
        for p_op, p_code, p_pass, p_nums in sess["parsed_list"]:
            jid = create_and_dispatch_job(uid, call.from_user.first_name, p_code, p_pass, p_nums, p_op, area=sess.get("area", ""))
            if jid: created_ids.append(f"#{jid} ({p_code})")
        bot.edit_message_text(f"✅ <b>কাজ সফলভাবে পাঠানো হয়েছে!</b>\n🆔 Job ID: <b>{', '.join(created_ids)}</b>\n🔒 আপনার পরিচয় সম্পূর্ণ গোপন রাখা হয়েছে।", call.message.chat.id, call.message.message_id)
        return

    if action in ["getpdf", "getmrep", "getmpdf"]:
        target = parts[1]
        if action == "getpdf":
            bot.send_document(call.message.chat.id, create_pdf_report(target, False), visible_file_name=f"Report_{target}.pdf")
        elif action == "getmrep":
            rep, _, _ = generate_structured_reports(target, True)
            bot.send_message(call.message.chat.id, rep)
        elif action == "getmpdf":
            bot.send_document(call.message.chat.id, create_pdf_report(target, True), visible_file_name=f"Monthly_{target}.pdf")
        bot.answer_callback_query(call.id); return

    if action in ["app", "dec"]:
        c_id, t_uid = int(parts[1]), int(parts[2])
        try:
            if action == "app":
                bot.approve_chat_join_request(c_id, t_uid)
                bot.edit_message_text(f"✅ ইউজার (<code>{t_uid}</code>) অ্যাপ্রুভ করা হয়েছে!", call.message.chat.id, call.message.message_id)
            else:
                bot.decline_chat_join_request(c_id, t_uid)
                bot.edit_message_text(f"❌ ইউজার (<code>{t_uid}</code>) ডিক্লাইন করা হয়েছে।", call.message.chat.id, call.message.message_id)
        except Exception as e:
            bot.answer_callback_query(call.id, f"⚠️ {e}", show_alert=True)
        return

    if action in ["clipdone", "clipclose"]:
        if action == "clipclose":
            try: bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception: pass
            return
        if clip_data["idx"] < len(clip_data["items"]):
            if parts[1] == "small": clip_data["small_used"] += 1
            elif parts[1] == "big": clip_data["big_used"] += 1
            clip_data["total_done"] += 1
            clip_data["idx"] += 1
        bot.edit_message_text(format_clip_card(), call.message.chat.id, call.message.message_id, reply_markup=get_clip_keyboard())
        bot.answer_callback_query(call.id, "✅ পরবর্তী ডাটা দেওয়া হলো!"); return

    # ==================== OTP FLOW ====================
    if action == "otp":
        jid = int(parts[1])
        if jid not in jobs: return
        j = jobs[jid]
        if not j.get("reacted", False):
            bot.answer_callback_query(call.id, "🔒 আগে এই Job Card-এ reaction দিয়ে claim করুন!", show_alert=True); return
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton("🔔 OTP Reminder", callback_data=f"otprem_{jid}"),
            InlineKeyboardButton("✅ OTP আছে", callback_data=f"otphave_{jid}")
        )
        m = bot.send_message(call.message.chat.id, f"🔔 <b>OTP অপশন নির্বাচন করুন (#{jid} | Retail: <code>{j['code']}</code>):</b>", reply_markup=kb)
        track_temp_msg(jid, call.message.chat.id, m.message_id)
        bot.answer_callback_query(call.id); return

    if action == "otphave":
        jid = int(parts[1])
        if jid not in jobs: return
        j = jobs[jid]
        j["otp_note"] = "OTP আছে (Ready)"
        try: bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception: pass
        update_main_message(jid, j["target_chat_id"], j["msg_id"])
        bot.send_message(j["seller_id"], f"✅ <b>OTP আছে (#{jid} | Retail: <code>{j['code']}</code>)</b>\nস্প্রিন্টারের কাছে OTP লগইন করা আছে—আপনার আর OTP দিতে হবে না।")
        bot.answer_callback_query(call.id, "✅ সেলারকে জানানো হয়েছে!"); return

    if action == "otprem":
        jid = int(parts[1])
        if jid not in jobs: return
        j = jobs[jid]
        bot.edit_message_text(f"🔔 <b>OTP Reminder পাঠানো হয়েছে (#{jid})!</b> সেলারের কনফার্মেশনের জন্য অপেক্ষা করুন...", call.message.chat.id, call.message.message_id)
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton("✅ OTP Ready", callback_data=f"selready_{jid}"),
            InlineKeyboardButton("❌ OTP Not Ready", callback_data=f"selnotready_{jid}")
        )
        m_sel = bot.send_message(j["seller_id"], f"🔔 <b>OTP REMINDER (#{jid} [{j['operator']}])</b>\n🔹 Retail: <code>{j['code']}</code>\n📍 Area: <b>{j.get('area', 'N/A')}</b>\n\n👇 আপনি কি এখন OTP দিতে প্রস্তুত?", reply_markup=kb)
        track_temp_msg(jid, j["seller_id"], m_sel.message_id)
        bot.answer_callback_query(call.id, "✅ Reminder পাঠানো হয়েছে!"); return

    if action == "selnotready":
        jid = int(parts[1])
        if jid not in jobs: return
        j = jobs[jid]
        bot.edit_message_text(f"❌ <b>OTP Not Ready (#{jid})</b> মার্ক করা হয়েছে।", call.message.chat.id, call.message.message_id)
        m_sp = bot.send_message(j["target_chat_id"], f"⚠️ <b>সেলার এখন OTP দিতে প্রস্তুত নন (#{jid} | Retail: <code>{j['code']}</code>)</b>")
        track_temp_msg(jid, j["target_chat_id"], m_sp.message_id)
        bot.answer_callback_query(call.id); return

    if action == "selready":
        jid = int(parts[1])
        if jid not in jobs: return
        j = jobs[jid]
        bot.edit_message_text(f"✅ <b>OTP Ready Confirm (#{jid} | Retail: <code>{j['code']}</code>)</b>\n⏳ স্প্রিন্টারের OTP Request-এর জন্য অপেক্ষা করা হচ্ছে...", call.message.chat.id, call.message.message_id)
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("📲 OTP Request", callback_data=f"spreq_{jid}"))
        m_sp = bot.send_message(j["target_chat_id"], f"🟢 <b>Sender OTP Ready Confirm করেছে (#{jid} | Retail: <code>{j['code']}</code>)</b>\n👇 এখন নিচের বাটনে চাপ দিয়ে OTP Request পাঠান:", reply_markup=kb)
        track_temp_msg(jid, j["target_chat_id"], m_sp.message_id)
        bot.answer_callback_query(call.id, "✅ স্প্রিন্টারকে জানানো হয়েছে!"); return

    if action == "spreq":
        jid = int(parts[1])
        if jid not in jobs: return
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton("📸 Add Proof", callback_data=f"otpproof_yes_{jid}"),
            InlineKeyboardButton("📨 Send Without Proof", callback_data=f"otpproof_no_{jid}")
        )
        bot.edit_message_text(f"📲 <b>OTP Request (#{jid})</b> — স্ক্রিনশট/ক্যামেরা প্রুফ দেবেন নাকি সরাসরি পাঠাবেন?", call.message.chat.id, call.message.message_id, reply_markup=kb)
        bot.answer_callback_query(call.id); return

    if action == "otpproof":
        mode, jid = parts[1], int(parts[2])
        if jid not in jobs: return
        j = jobs[jid]
        if mode == "yes":
            waiting_proof[uid] = jid
            bot.edit_message_text(f"📸 ক্যামেরা বা গ্যালারি থেকে প্রুফ ছবিটি এখন এই গ্রুপে পাঠান (#{jid}):", call.message.chat.id, call.message.message_id)
            bot.answer_callback_query(call.id, "📸 ছবি পাঠান!"); return
        else:
            waiting_otp_input[j["seller_id"]] = jid
            bot.edit_message_text(f"📨 <b>OTP Request পাঠানো হয়েছে (#{jid})!</b> সেলারের ৬-ডিজিট OTP-এর জন্য অপেক্ষা করুন...", call.message.chat.id, call.message.message_id)
            kb = InlineKeyboardMarkup(row_width=2)
            kb.add(
                InlineKeyboardButton("📥 Submit OTP", callback_data=f"selsubotp_{jid}"),
                InlineKeyboardButton("⏭️ Next Code", callback_data=f"selnextcode_{jid}")
            )
            m_sel = bot.send_message(j["seller_id"], f"📨 <b>OTP Request এসেছে (#{jid} [{j['operator']}])</b>\n🔹 Retail: <code>{j['code']}</code>\n\n👇 সরাসরি ৬-ডিজিটের OTP কোডটি লিখে পাঠান:", reply_markup=kb)
            track_temp_msg(jid, j["seller_id"], m_sel.message_id)
            bot.answer_callback_query(call.id, "✅ Request পাঠানো হয়েছে!"); return

    if action == "selsubotp":
        jid = int(parts[1])
        waiting_otp_input[uid] = jid
        bot.answer_callback_query(call.id, f"🔢 #{jid}-এর ৬ ডিজিটের OTP কোডটি লিখে পাঠান!", show_alert=True); return

    if action == "selnextcode":
        jid = int(parts[1])
        other_jobs = [oid for oid, oj in jobs.items() if oj.get("seller_id") == uid and oid != jid and oj["current_idx"] < len(oj["numbers"])]
        if other_jobs:
            next_jid = other_jobs[0]
            waiting_otp_input[uid] = next_jid
            bot.answer_callback_query(call.id, f"⏭️ পরবর্তী কোড #{next_jid} ({jobs[next_jid]['code']}) সিলেক্ট হয়েছে!", show_alert=True)
        else:
            bot.answer_callback_query(call.id, "ℹ️ আর কোনো পেন্ডিং কোড নেই।", show_alert=True)
        return

    if action == "otpcopy":
        jid, otp_code = int(parts[1]), parts[2]
        m_cp = bot.send_message(call.message.chat.id, f"<code>{otp_code}</code>")
        track_temp_msg(jid, call.message.chat.id, m_cp.message_id)
        bot.answer_callback_query(call.id, f"📋 {otp_code} নিচে দেওয়া হলো—এক চাপে কপি করুন!"); return

    if action == "otpres":
        res_type, jid = parts[1], int(parts[2])
        if jid not in jobs: return
        j = jobs[jid]
        if res_type == "done":
            sp_anon = j.get("receiver_anon", "Sprinter")
            j["otp_note"] = f"OTP Done By: {sp_anon} ({get_bd_now().strftime('%I:%M %p')})"
            cleanup_otp_temp_msgs(jid)
            update_main_message(jid, j["target_chat_id"], j["msg_id"])
            bot.send_message(j["seller_id"], f"✅ <b>OTP Done (#{jid} | Retail: <code>{j['code']}</code>)</b> — কাজ সফলভাবে রানিং হয়েছে!")
            bot.answer_callback_query(call.id, "✅ OTP Done! সব অস্থায়ী মেসেজ ভ্যানিশ হয়েছে।"); return
        elif res_type == "nomatch":
            waiting_otp_input[j["seller_id"]] = jid
            kb_sp = InlineKeyboardMarkup()
            kb_sp.add(InlineKeyboardButton("🔄 আবার OTP Request পাঠান", callback_data=f"spreq_{jid}"))
            bot.edit_message_text(f"❌ <b>OTP Not Match (#{jid})!</b> আবার চেষ্টা করতে নিচের বাটনে চাপুন:", call.message.chat.id, call.message.message_id, reply_markup=kb_sp)
            kb_sel = InlineKeyboardMarkup()
            kb_sel.add(InlineKeyboardButton("🟢 আমি আবার OTP দিতে প্রস্তুত", callback_data=f"selready_{jid}"))
            m_sel = bot.send_message(j["seller_id"], f"❌ <b>OTP Not Match! (#{jid} | Retail: <code>{j['code']}</code>)</b>\nঅনুগ্রহ করে আবার সঠিক ৬-ডিজিট OTP দিন অথবা নিচের বাটনে চাপুন:", reply_markup=kb_sel)
            track_temp_msg(jid, j["seller_id"], m_sel.message_id)
            bot.answer_callback_query(call.id, "❌ Not Match জানানো হয়েছে!"); return
        elif res_type == "exp":
            kb_sp = InlineKeyboardMarkup()
            kb_sp.add(InlineKeyboardButton("🔄 আবার OTP Request পাঠান", callback_data=f"spreq_{jid}"))
            bot.edit_message_text(f"⏳ <b>OTP Expired (#{jid})!</b> আবার রিকোয়েস্ট পাঠাতে নিচে চাপুন:", call.message.chat.id, call.message.message_id, reply_markup=kb_sp)
            m_sel = bot.send_message(j["seller_id"], f"⏳ <b>OTP Expired! (#{jid} | Retail: <code>{j['code']}</code>)</b>\nস্প্রিন্টার পুনরায় রিকোয়েস্ট পাঠাচ্ছেন।")
            track_temp_msg(jid, j["seller_id"], m_sel.message_id)
            bot.answer_callback_query(call.id); return

    # ==================== JOB CARD BUTTONS ====================
    jid = int(parts[1])
    if jid not in jobs: return
    j = jobs[jid]

    if action not in ["chat", "dele", "owner", "dataset", "shov"] and not j.get("reacted", False):
        bot.answer_callback_query(call.id, "🔒 কাজ শুরু করতে আগে মেসেজে একটি রিঅ্যাক্ট দিন!", show_alert=True); return

    if action == "prob":
        kb = InlineKeyboardMarkup(row_width=3)
        probs = ["Assist Code", "Code", "Pass", "Entry", "System", "Retail", "Server", "Max", "Image Change"]
        kb.add(*[InlineKeyboardButton(p, callback_data=f"setprob_{jid}_{p}") for p in probs])
        kb.add(InlineKeyboardButton("❌ Close Problem", callback_data=f"setprob_{jid}_CLOSE"))
        bot.send_message(call.message.chat.id, f"⚠️ <b>সমস্যার ধরন নির্বাচন করুন (#{jid}):</b>", reply_markup=kb)
        bot.answer_callback_query(call.id); return

    if action == "setprob":
        p_name = parts[2]
        try: bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception: pass
        if p_name != "CLOSE":
            bot.send_message(j["seller_id"], f"⚠️ <b>PROBLEM ALERT (#{jid} [{j['operator']}])</b>\n🔹 Retail: <code>{j['code']}</code>\n❗ সমস্যা: <b>{p_name}</b>")
            bot.answer_callback_query(call.id, f"⚠️ {p_name} রিপোর্ট পাঠানো হয়েছে!", show_alert=True)
        return

    if action == "chat":
        waiting_admin_bridge[uid] = True
        try:
            bot.send_message(uid, f"🔒 <b>Admin Support (#{jid}):</b>\nআপনার কথা লিখুন—এটি সরাসরি Admin-এর কাছে যাবে (অন্য কেউ দেখতে পাবে না)।")
            bot.answer_callback_query(call.id, "📩 আপনার ইনবক্স চেক করুন!")
        except Exception:
            bot.answer_callback_query(call.id, "⚠️ আগে বটের ইনবক্সে /start দিন!", show_alert=True)
        return

    if action == "owner":
        bot.answer_callback_query(call.id, f"👤 Owner: {j.get('seller_anon', 'Seller')} | Claimed: {j.get('receiver_anon', 'Waiting')}", show_alert=True); return

    if action == "dataset":
        bot.answer_callback_query(call.id, "📂 Dataset / Smartfill সিস্টেম সক্রিয় আছে!", show_alert=True); return

    if action == "tim":
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(InlineKeyboardButton("⏱️ 2:30", callback_data=f"settim150_{jid}"), InlineKeyboardButton("⏱️ 5:00", callback_data=f"settim300_{jid}"), InlineKeyboardButton("🔴 OFF", callback_data=f"settim0_{jid}"))
        bot.send_message(call.message.chat.id, f"⏳ <b>Timer সেট করুন (#{jid}):</b>", reply_markup=kb)
        bot.answer_callback_query(call.id); return

    if action.startswith("settim"):
        val = action.replace("settim", "")
        try: bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception: pass
        if val == "150": j["timer_sec"], j["timer_label"] = 150, "2:30"
        elif val == "300": j["timer_sec"], j["timer_label"] = 300, "5:00"
        elif val == "0": j["timer_sec"], j["timer_label"], j["waiting"] = 0, "OFF", False
        update_main_message(jid, call.message.chat.id, j["msg_id"])
        bot.answer_callback_query(call.id, "✅ টাইমার আপডেট হয়েছে!"); return

    if action in ["done", "noe", "serv"]:
        if j.get("waiting", False):
            bot.answer_callback_query(call.id, f"⏳ {j['timer_label']} পূর্ণ হলে পরের নম্বর আসবে!", show_alert=True); return
        if j["current_idx"] < len(j["numbers"]):
            if action == "done":
                j["statuses"][j["current_idx"]] = "🟢"; j["done"] += 1
                now_bd = get_bd_now()
                hourly_logs.append((now_bd.strftime("%Y-%m-%d"), now_bd.hour, call.from_user.first_name, 1))
            elif action == "noe":
                j["statuses"][j["current_idx"]] = "📝"; j["noe"] += 1
            elif action == "serv":
                j["statuses"][j["current_idx"]] = "🔴"; j["serv"] += 1
            j["current_idx"] += 1
            j["receiver"] = f"Sprinter {call.from_user.first_name}"
            j["receiver_clean"] = call.from_user.first_name
            j["receiver_anon"] = get_anon_name(uid, "Sprinter")
            j["sprinter_id"] = uid
            trigger_async_backup()
            if j["timer_sec"] > 0 and j["current_idx"] < len(j["numbers"]):
                j["waiting"] = True
                t = threading.Timer(j["timer_sec"], unlock_next_number, args=(jid, call.message.chat.id, call.message.message_id))
                t.daemon = True; t.start()
                bot.answer_callback_query(call.id, f"⏳ {j['timer_label']} পর পরের নম্বর আসবে!")
            else:
                bot.answer_callback_query(call.id, "✅ আপডেট হয়েছে!")
        else:
            bot.answer_callback_query(call.id, "✅ সব নম্বর শেষ!", show_alert=True); return
    elif action == "shov":
        j["show_list"] = not j.get("show_list", False)
        bot.answer_callback_query(call.id, "🙈 লিস্ট ভ্যানিশ করা হয়েছে!" if not j["show_list"] else "🔢 সব নম্বর দেখানো হচ্ছে!")
    elif action == "clip":
        if not clip_data["items"]:
            bot.answer_callback_query(call.id, "⚠️ Clip খালি!", show_alert=True); return
        bot.send_message(call.message.chat.id, format_clip_card(), reply_markup=get_clip_keyboard())
        bot.answer_callback_query(call.id); return
    elif action == "dele":
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ শুধু Admin পারবেন!", show_alert=True); return
        bot.delete_message(call.message.chat.id, call.message.message_id); return
    elif action == "orig":
        bot.send_message(call.message.chat.id, f"📁 <b>Origin List (#{jid}):</b>\n<code>" + "\n".join(j["numbers"]) + "</code>"); return

    update_main_message(jid, call.message.chat.id, j["msg_id"])

if __name__ == "__main__":
    load_backup_from_github()
    threading.Thread(target=run_flask, daemon=True).start()
    threading.Thread(target=midnight_report_scheduler, daemon=True).start()
    while True:
        try:
            bot.infinity_polling(timeout=30, long_polling_timeout=25, allowed_updates=["message", "callback_query", "chat_join_request", "message_reaction"])
        except Exception:
            time.sleep(3)

