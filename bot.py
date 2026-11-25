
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
sprinter_stats = {}
seller_stats = {}
hourly_logs = []
verified_users = {}
pending_join = {}
waiting_proof = {}
waiting_otp_input = {}
clip_data = {"items": [], "idx": 0, "small_used": 0, "big_used": 0, "total_done": 0}
custom_timer_wait = {}
job_counter = 1041
last_report_date = ""

seller_rates = {"GP": 0.0, "ROBI": 0.0, "BL": 0.0}
sprinter_rates = {"GP": 0.0, "ROBI": 0.0, "BL": 0.0}
seller_payments = {}
sprinter_payments = {}
backup_lock = threading.Lock()

# GitHub-এ স্থায়ী ডাটা ব্যাকআপ সেভ ও লোড ফাংশন
def save_backup_to_github():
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
                "verified_users": {str(k): v for k, v in verified_users.items()}
            }
            content_b64 = base64.b64encode(json.dumps(state, ensure_ascii=False).encode("utf-8")).decode("utf-8")
            api_url = f"https://api.github.com/repos/{GH_REPO}/contents/backup_data.json"
            headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
            r = requests.get(api_url, headers=headers, timeout=10)
            payload = {"message": "Auto-backup work & payment data", "content": content_b64}
            if r.status_code == 200 and r.json().get("sha"):
                payload["sha"] = r.json().get("sha")
            requests.put(api_url, json=payload, headers=headers, timeout=15)
        except Exception:
            pass

def trigger_async_backup():
    threading.Thread(target=save_backup_to_github, daemon=True).start()

def load_backup_from_github():
    global ADMIN_ID, SELLER_GROUP_ID, GP_GROUP_ID, ROBI_GROUP_ID, BL_GROUP_ID, job_counter, jobs, hourly_logs, seller_rates, sprinter_rates, seller_payments, sprinter_payments, verified_users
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
    except Exception:
        pass

@app.route('/')
def home():
    return "Rolexbot All-in-One Master System (Persistent Backup + Monthly Report) is Running!"

def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

def get_bd_now():
    return datetime.now(BD_TZ)

def is_admin(uid):
    return ADMIN_ID is not None and uid == ADMIN_ID

def get_admin_home_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("📊 Live Dashboard"), KeyboardButton("🕯️ Hourly Candle"))
    kb.add(KeyboardButton("📑 Today Report"), KeyboardButton("⏮️ Yesterday Report"))
    kb.add(KeyboardButton("📆 Monthly Report"), KeyboardButton("📄 Work PDF"))
    kb.add(KeyboardButton("💰 Payment Ledger"), KeyboardButton("🧾 Payment PDF"))
    kb.add(KeyboardButton("💾 Backup Now"), KeyboardButton("🟢 Bot ON"), KeyboardButton("🔴 Bot OFF"))
    return kb

def get_keyboard(job_id):
    kb = InlineKeyboardMarkup(row_width=4)
    kb.add(
        InlineKeyboardButton("🟢 Done", callback_data=f"done_{job_id}"),
        InlineKeyboardButton("🔵 No E", callback_data=f"noe_{job_id}"),
        InlineKeyboardButton("🔴 Serv", callback_data=f"serv_{job_id}"),
        InlineKeyboardButton("🔔 OTP", callback_data=f"otp_{job_id}")
    )
    kb.add(
        InlineKeyboardButton("🚀 Start", callback_data=f"start_{job_id}"),
        InlineKeyboardButton("⏳ Tim", callback_data=f"tim_{job_id}"),
        InlineKeyboardButton("⚡ Prob", callback_data=f"prob_{job_id}"),
        InlineKeyboardButton("💬 Chat", callback_data=f"chat_{job_id}")
    )
    kb.add(
        InlineKeyboardButton("📁 Orig", callback_data=f"orig_{job_id}"),
        InlineKeyboardButton("👁️ Shov", callback_data=f"shov_{job_id}"),
        InlineKeyboardButton("📋 Clip", callback_data=f"clip_{job_id}"),
        InlineKeyboardButton("🗑️ Dele", callback_data=f"dele_{job_id}")
    )
    kb.add(InlineKeyboardButton("📊 Graph", callback_data=f"graph_{job_id}"))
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

    text = (
        f"{lock_banner}"
        f"🔵 <b>SPEED WORK #{job_id}</b> [{op_badge}]\n"
        f"{status_header}\n"
        f"Retail: <code>{j['code']}</code>\n"
        f"Pass: <code>{j['password']}</code>\n\n"
        f"🗓️ Date: {j['date']}\n"
        f"🏃 Received by: {j['receiver']}\n"
        f"⏳ Timer: {timer_text}\n"
        f"📦 Total : {total}\n"
        f"🎯 Current 🔵 {current_pos} ➔\n"
        f"{current_num}\n"
        f"📊 🟢 {done_c} | 🔵 {noe_c} | 🔴 {serv_c} | 🟣 {rem_c}"
    )

    if j.get("show_list", False):
        lines = [f"{i+1:02d}. <code>{num}</code> {j['statuses'][i]}" for i, num in enumerate(j["numbers"])]
        text += "\n\n👁️ <b>All Numbers:</b>\n" + "\n".join(lines)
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

def parse_work_message(text):
    lines = text.splitlines()
    all_tokens = re.findall(r"\d+", text)

    gp_nums, robi_nums, bl_nums = [], [], []
    line_phones = []
    for line in lines:
        nums_in_line = re.findall(r"\d+", line)
        phones_here = []
        for n in nums_in_line:
            p = normalize_bd_phone(n)
            if p:
                phones_here.append((p, line.strip()))
        line_phones.append(phones_here)

    for phones_here in line_phones:
        for p, _ in phones_here:
            if p.startswith(("017", "013")):
                gp_nums.append(p)
            elif p.startswith(("018", "016")):
                robi_nums.append(p)
            elif p.startswith(("019", "014")):
                bl_nums.append(p)

    gp_code, gp_pass = None, None
    robi_code, robi_pass = None, None
    bl_code, bl_pass = None, None

    for tok in all_tokens:
        if len(tok) == 8 and not gp_code:
            gp_code = tok
        elif len(tok) == 6 and not gp_pass:
            gp_pass = tok

    if robi_nums:
        pass_m = re.search(r"(?:pass|password|pin)\s*[:=\-]?\s*(\d{4,8})", text, re.IGNORECASE)
        if pass_m:
            robi_pass = pass_m.group(1)
        else:
            for tok in all_tokens:
                if len(tok) == 6 and not normalize_bd_phone(tok):
                    robi_pass = tok
                    break
        if not robi_pass:
            robi_pass = "N/A"

        candidate_code = None
        for idx, phones_here in enumerate(line_phones):
            if len(phones_here) == 1:
                p, raw_l = phones_here[0]
                if p.startswith(("018", "016")):
                    has_label = bool(re.search(r"[a-zA-Z]", raw_l))
                    prev_empty = (idx == 0) or (lines[idx - 1].strip() == "")
                    next_empty = (idx == len(lines) - 1) or (lines[idx + 1].strip() == "")
                    if has_label or (prev_empty and next_empty):
                        candidate_code = p
                        break
        if candidate_code and len(robi_nums) > 1:
            robi_code = candidate_code
            robi_nums.remove(candidate_code)
        else:
            robi_code = robi_nums[0]

    if bl_nums:
        six_digits = [tok for tok in all_tokens if len(tok) == 6]
        if len(six_digits) >= 2:
            bl_code, bl_pass = six_digits[0], six_digits[1]
        elif len(six_digits) == 1:
            bl_code, bl_pass = six_digits[0], six_digits[0]

    return (gp_code, gp_pass, gp_nums), (robi_code, robi_pass, robi_nums), (bl_code, bl_pass, bl_nums)

def parse_clip_blocks(text):
    items = []
    pattern = re.compile(r'(?:H\d+\s*)?(\d{10})\s*(?:Pin\s*)?(\d{17})\s*(\d{4}-\d{2}-\d{2})', re.IGNORECASE)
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

# তারিখ (YYYY-MM-DD) অথবা মাস (YYYY-MM) উভয়ের জন্য রিপোর্ট জেনারেটর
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
        s_name = s_jobs[0]["seller_name"]
        s_lines = [
            "📊 <b>SELLER DAILY WORK REPORT</b>",
            date_label,
            f"👤 Seller: <b>{s_name}</b>",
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
        sp_name = sp_jobs[0]["receiver_clean"]
        sp_lines = [
            "📊 <b>SPRINTER DAILY REPORT</b>",
            date_label,
            f"👤 <b>{sp_name}</b>",
            "━━━━━━━━━━━━━━━━━━━━━━"
        ]
        sp_tot = 0
        for j in sp_jobs:
            sp_tot += j["done"]
            sp_lines.append(f"🔹 [{j['operator']}] <code>{j['code']}</code> — <b>{j['done']}</b> পিস")
        sp_lines.append(f"━━━━━━━━━━━━━━━━━━━━━━\n🏆 <b>Sprinter Total: {sp_tot} পিস</b>")
        sprinter_reports[spid] = "\n".join(sp_lines)

    return admin_text, seller_reports, sprinter_reports

def build_payment_ledger_text():
    lines = [
        "💰 <b>ADMIN PRIVATE PAYMENT LEDGER</b>",
        f"🗓️ আপডেট: <b>{get_bd_now().strftime('%Y-%m-%d %I:%M %p')}</b>",
        f"⚙️ সেলার রেট: GP=<b>{seller_rates['GP']}</b> | ROBI=<b>{seller_rates['ROBI']}</b> | BL=<b>{seller_rates['BL']}</b>",
        f"⚙️ স্প্রিন্টার রেট: GP=<b>{sprinter_rates['GP']}</b> | ROBI=<b>{sprinter_rates['ROBI']}</b> | BL=<b>{sprinter_rates['BL']}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━",
        "\n💼 <b>১. সেলার-ওয়াইজ হিসাব (Seller Exact Account):</b>"
    ]

    all_sellers = sorted(list(set([j["seller_name"] for j in jobs.values()] + list(seller_payments.keys()))))
    tot_sel_bill = tot_sel_paid = 0.0
    if not all_sellers:
        lines.append("• এখনো কোনো সেলারের হিসাব নেই।")
    else:
        for sel in all_sellers:
            s_jobs = [j for j in jobs.values() if j["seller_name"] == sel]
            gp_d = sum(j["done"] for j in s_jobs if j["operator"] == "GP")
            rb_d = sum(j["done"] for j in s_jobs if j["operator"] == "ROBI")
            bl_d = sum(j["done"] for j in s_jobs if j["operator"] == "BL")
            bill = (gp_d * seller_rates["GP"]) + (rb_d * seller_rates["ROBI"]) + (bl_d * seller_rates["BL"])
            paid = sum(p["amount"] for p in seller_payments.get(sel, []))
            due = bill - paid
            tot_sel_bill += bill; tot_sel_paid += paid
            lines.append(
                f"📍 <b>{sel}</b> (Done: GP={gp_d}, ROBI={rb_d}, BL={bl_d})\n"
                f"   💵 মোট বিল: <b>{bill:,.2f}</b> | জমা/পরিশোধ: <b>{paid:,.2f}</b> | বাকি (Due): <b>{due:,.2f}</b>"
            )

    lines.append("\n🏃 <b>২. স্প্রিন্টার-ওয়াইজ হিসাব (Sprinter Account):</b>")
    all_sprinters = sorted(list(set([j["receiver_clean"] for j in jobs.values() if j["receiver_clean"] != "Unassigned"] + list(sprinter_payments.keys()))))
    tot_sp_bill = tot_sp_paid = 0.0
    if not all_sprinters:
        lines.append("• এখনো কোনো স্প্রিন্টারের হিসাব নেই।")
    else:
        for sp in all_sprinters:
            sp_jobs = [j for j in jobs.values() if j["receiver_clean"] == sp]
            gp_d = sum(j["done"] for j in sp_jobs if j["operator"] == "GP")
            rb_d = sum(j["done"] for j in sp_jobs if j["operator"] == "ROBI")
            bl_d = sum(j["done"] for j in sp_jobs if j["operator"] == "BL")
            bill = (gp_d * sprinter_rates["GP"]) + (rb_d * sprinter_rates["ROBI"]) + (bl_d * sprinter_rates["BL"])
            paid = sum(p["amount"] for p in sprinter_payments.get(sp, []))
            due = bill - paid
            tot_sp_bill += bill; tot_sp_paid += paid
            lines.append(
                f"👤 <b>{sp}</b> (Done: GP={gp_d}, ROBI={rb_d}, BL={bl_d})\n"
                f"   💵 মোট প্রাপ্য: <b>{bill:,.2f}</b> | পরিশোধ: <b>{paid:,.2f}</b> | বাকি: <b>{due:,.2f}</b>"
            )

    lines.append(
        f"\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏦 <b>সেলার মোট বিল: {tot_sel_bill:,.2f} | জমা: {tot_sel_paid:,.2f} | বাকি: {(tot_sel_bill - tot_sel_paid):,.2f}</b>\n"
        f"🏦 <b>স্প্রিন্টার মোট বিল: {tot_sp_bill:,.2f} | পরিশোধ: {tot_sp_paid:,.2f} | বাকি: {(tot_sp_bill - tot_sp_paid):,.2f}</b>"
    )
    return "\n".join(lines)

def create_payment_pdf():
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "ADMIN CONFIDENTIAL PAYMENT LEDGER", ln=True, align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 7, f"Generated: {get_bd_now().strftime('%Y-%m-%d %I:%M %p')}", ln=True, align="C")
    pdf.ln(5)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "1. SELLER-WISE EXACT PAYMENT SUMMARY", ln=True)
    pdf.set_font("Helvetica", "", 10)

    all_sellers = sorted(list(set([j["seller_name"] for j in jobs.values()] + list(seller_payments.keys()))))
    tot_sb = tot_sp = 0.0
    for sel in all_sellers:
        s_jobs = [j for j in jobs.values() if j["seller_name"] == sel]
        gp_d = sum(j["done"] for j in s_jobs if j["operator"] == "GP")
        rb_d = sum(j["done"] for j in s_jobs if j["operator"] == "ROBI")
        bl_d = sum(j["done"] for j in s_jobs if j["operator"] == "BL")
        bill = (gp_d * seller_rates["GP"]) + (rb_d * seller_rates["ROBI"]) + (bl_d * seller_rates["BL"])
        paid = sum(p["amount"] for p in seller_payments.get(sel, []))
        due = bill - paid
        tot_sb += bill; tot_sp += paid
        safe_sel = sel.encode('latin-1', 'replace').decode('latin-1')
        pdf.cell(0, 7, f"Seller: {safe_sel} | Done (GP:{gp_d}, ROBI:{rb_d}, BL:{bl_d}) | Bill: {bill:.2f} | Paid: {paid:.2f} | Due: {due:.2f}", ln=True)

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, f"TOTAL SELLER -> Bill: {tot_sb:.2f} | Paid: {tot_sp:.2f} | Due: {(tot_sb - tot_sp):.2f}", ln=True)
    pdf.ln(5)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "2. SPRINTER-WISE PAYMENT SUMMARY", ln=True)
    pdf.set_font("Helvetica", "", 10)

    all_sprinters = sorted(list(set([j["receiver_clean"] for j in jobs.values() if j["receiver_clean"] != "Unassigned"] + list(sprinter_payments.keys()))))
    tot_spb = tot_spp = 0.0
    for sp in all_sprinters:
        sp_jobs = [j for j in jobs.values() if j["receiver_clean"] == sp]
        gp_d = sum(j["done"] for j in sp_jobs if j["operator"] == "GP")
        rb_d = sum(j["done"] for j in sp_jobs if j["operator"] == "ROBI")
        bl_d = sum(j["done"] for j in sp_jobs if j["operator"] == "BL")
        bill = (gp_d * sprinter_rates["GP"]) + (rb_d * sprinter_rates["ROBI"]) + (bl_d * sprinter_rates["BL"])
        paid = sum(p["amount"] for p in sprinter_payments.get(sp, []))
        due = bill - paid
        tot_spb += bill; tot_spp += paid
        safe_sp = sp.encode('latin-1', 'replace').decode('latin-1')
        pdf.cell(0, 7, f"Sprinter: {safe_sp} | Done (GP:{gp_d}, ROBI:{rb_d}, BL:{bl_d}) | Bill: {bill:.2f} | Paid: {paid:.2f} | Due: {due:.2f}", ln=True)

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, f"TOTAL SPRINTER -> Bill: {tot_spb:.2f} | Paid: {tot_spp:.2f} | Due: {(tot_spb - tot_spp):.2f}", ln=True)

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
    pdf.cell(0, 8, f"{'Month' if is_monthly else 'Done Date'}: {filter_prefix}", ln=True, align="C")
    pdf.ln(5)

    matched_jobs = [j for j in jobs.values() if j["work_date"].startswith(filter_prefix)]
    if not matched_jobs:
        pdf.cell(0, 10, "No work data recorded for this period.", ln=True)
    else:
        operators = sorted(list(set(j["operator"] for j in matched_jobs)))
        grand_total = 0
        for op in operators:
            op_jobs = [j for j in matched_jobs if j["operator"] == op]
            pdf.set_font("Helvetica", "B", 13)
            pdf.cell(0, 9, f"Group: {op} CODE", ln=True)
            group_total = 0
            sprinters = sorted(list(set(j["receiver_clean"] for j in op_jobs)))
            for sp in sprinters:
                sp_jobs = [j for j in op_jobs if j["receiver_clean"] == sp]
                pdf.set_font("Helvetica", "B", 11)
                safe_sp = sp.encode('latin-1', 'replace').decode('latin-1')
                pdf.cell(0, 7, f"  Sprinter: {safe_sp}", ln=True)
                sp_total = 0
                sellers = sorted(list(set(j["seller_name"] for j in sp_jobs)))
                for sel in sellers:
                    sel_jobs = [j for j in sp_jobs if j["seller_name"] == sel]
                    safe_sel = sel.encode('latin-1', 'replace').decode('latin-1')
                    pdf.set_font("Helvetica", "I", 10)
                    pdf.cell(0, 6, f"    Seller: {safe_sel}", ln=True)
                    sub_total = 0
                    pdf.set_font("Helvetica", "", 10)
                    for j in sel_jobs:
                        done_cnt = j["done"]
                        sub_total += done_cnt
                        d_str = f" [{j['work_date']}]" if is_monthly else ""
                        pdf.cell(0, 6, f"      Code {j['code']}{d_str}  ---  {done_cnt} pcs (Done: {j['done']}, NoE: {j['noe']}, Serv: {j['serv']})", ln=True)
                    pdf.set_font("Helvetica", "B", 10)
                    pdf.cell(0, 6, f"    Sub-total: {sub_total} pcs", ln=True)
                    sp_total += sub_total
                pdf.cell(0, 7, f"  Sprinter Total: {sp_total} pcs", ln=True)
                group_total += sp_total
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(0, 8, f"Group Total ({op}): {group_total} pcs", ln=True)
            pdf.ln(3)
            grand_total += group_total
        pdf.set_font("Helvetica", "B", 14)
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
        low = cum
        high = cum + c + (1 if c > 0 else 0)
        color = '#00e676' if c > 0 else '#546e7a'
        ax.plot([i, i], [low, high], color=color, linewidth=1.5)
        body_h = max(0.4, float(c))
        ax.bar(i, body_h, bottom=cum, width=0.55, color=color, edgecolor=color)
        if c > 0:
            ax.text(i, cum + body_h + 0.5, str(c), color='white', ha='center', va='bottom', fontsize=8, fontweight='bold')
        cum += c

    labels = [f"{h:02d}:00" for h in hours]
    ax.set_xticks(range(len(hours)))
    ax.set_xticklabels(labels, rotation=45, color='#cfd8dc', fontsize=8)
    ax.tick_params(axis='y', colors='#cfd8dc')
    ax.grid(True, linestyle='--', alpha=0.2, color='#90a4ae')

    active_jobs = sum(1 for j in jobs.values() if j["current_idx"] < len(j["numbers"]))
    status_str = f"RUNNING ({active_jobs} Active)" if active_jobs > 0 else "IDLE (No Active Job)"
    ax.set_title(f"HOURLY LIVE CANDLE CHART ({today_str}) | Status: {status_str}", color='white', fontsize=11, fontweight='bold', pad=12)
    ax.set_ylabel("Cumulative & Hourly Done (pcs)", color='#cfd8dc', fontsize=9)

    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    plt.close(fig)
    buf.seek(0)

    summary_lines = [
        f"🕯️ <b>HOURLY WORK CANDLE SUMMARY ({today_str})</b>",
        f"⚡ বর্তমান অবস্থা: <b>{status_str}</b>\n"
    ]
    for i, h in enumerate(hours):
        if counts[i] > 0 or h == now.hour:
            next_h = (h + 1) % 24
            bar = "🟩" * min(10, max(1, counts[i])) if counts[i] > 0 else "▫️"
            summary_lines.append(f"🕒 <code>{h:02d}:00 - {next_h:02d}:00</code> ➔ <b>{counts[i]} পিস</b> {bar}")

    return buf, "\n".join(summary_lines)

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
                if ADMIN_ID:
                    bot.send_message(ADMIN_ID, admin_rep)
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

@bot.message_handler(commands=['start'])
def start_cmd(message):
    global ADMIN_ID
    uid = message.from_user.id
    if message.chat.type == 'private':
        if uid in pending_join:
            kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
            kb.add(KeyboardButton("📱 Share My Contact (নম্বর ভেরিফাই করুন)", request_contact=True))
            bot.send_message(uid, "🔒 <b>বাধ্যতামূলক ভেরিফিকেশন!</b>\nগ্রুপে যুক্ত হতে নিচের বাটনে চাপ দিয়ে আপনার ভেরিফায়েড ফোন নম্বর শেয়ার করুন:", reply_markup=kb)
            return

        if not ADMIN_ID or uid == ADMIN_ID:
            ADMIN_ID = uid
            trigger_async_backup()
            bot.send_message(
                uid,
                "✅ <b>Rolexbot Master Admin Panel (Persistent Backup Active)</b>\n\n"
                "📌 <b>গ্রুপ সেটআপ:</b>\n"
                "• Seller: <code>/setseller</code> | GP: <code>/setgp</code> | Robi: <code>/setrobi</code> | BL: <code>/setbl</code>\n\n"
                "📅 <b>যেকোনো দিন বা মাসের রিপোর্ট:</b>\n"
                "• নির্দিষ্ট দিন: <code>/report 2026-11-25</code> বা <code>/pdf 2026-11-25</code>\n"
                "• পুরো মাস: <code>/month 2026-11</code> বা <code>/monthpdf 2026-11</code>\n\n"
                "💰 <b>গোপন পেমেন্ট কমান্ড:</b>\n"
                "• রেট: <code>/setrate GP 50</code> | <code>/setsprate GP 30</code>\n"
                "• জমা: <code>/addpay নাম টাকা</code> | <code>/addsppay নাম টাকা</code>",
                reply_markup=get_admin_home_kb()
            )
        else:
            kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
            kb.add(KeyboardButton("📱 Share My Contact", request_contact=True))
            bot.send_message(uid, "👋 স্বাগতম! ভেরিফিকেশনের জন্য নিচের বাটনে চাপ দিয়ে আপনার নম্বর শেয়ার করুন:", reply_markup=kb)

@bot.message_handler(commands=['autoupdate'])
def auto_github_update(message):
    if message.chat.type != 'private' or not is_admin(message.from_user.id):
        return
    if not GH_TOKEN or not GH_REPO:
        bot.reply_to(message, "⚠️ Render-এর Environment Variables-এ <code>GH_TOKEN</code> এবং <code>GH_REPO</code> সেট করা নেই!")
        return

    new_code = ""
    if message.reply_to_message and message.reply_to_message.document:
        f_info = bot.get_file(message.reply_to_message.document.file_id)
        new_code = bot.download_file(f_info.file_path).decode("utf-8", errors="ignore")
    elif message.reply_to_message and message.reply_to_message.text:
        new_code = message.reply_to_message.text
    else:
        new_code = message.text.replace('/autoupdate', '', 1).strip()

    if len(new_code) < 50:
        bot.reply_to(message, "⚠️ আপডেট কোডটি `/autoupdate` এর সাথে দিন অথবা কোড ফাইল/মেসেজে রিপ্লাই দিয়ে `/autoupdate` লিখুন।")
        return

    try:
        save_backup_to_github()
        api_url = f"https://api.github.com/repos/{GH_REPO}/contents/bot.py"
        headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
        r = requests.get(api_url, headers=headers, timeout=15)
        sha = r.json().get("sha")
        payload = {
            "message": "Auto-update via Telegram Bot",
            "content": base64.b64encode(new_code.encode("utf-8")).decode("utf-8"),
            "sha": sha
        }
        put_r = requests.put(api_url, json=payload, headers=headers, timeout=20)
        if put_r.status_code in [200, 201]:
            bot.reply_to(message, "✅ <b>ডাটা ব্যাকআপ নিয়ে GitHub-এ নতুন কোড পুশ হয়েছে!</b> Render ২ মিনিটের মধ্যে আপডেট হয়ে যাবে।")
        else:
            bot.reply_to(message, f"⚠️ GitHub Error: {put_r.text}")
    except Exception as e:
        bot.reply_to(message, f"⚠️ আপডেট ব্যর্থ: {e}")

@bot.message_handler(commands=['setrate', 'setsprate', 'addpay', 'addsppay'])
def admin_payment_commands(message):
    if message.chat.type != 'private' or not is_admin(message.from_user.id):
        return
    parts = message.text.strip().split()
    cmd = parts[0].lower()

    if cmd in ['/setrate', '/setsprate']:
        if len(parts) < 3 or parts[1].upper() not in ["GP", "ROBI", "BL"]:
            bot.reply_to(message, f"⚠️ সঠিক নিয়ম: <code>{cmd} GP 50</code> (GP, ROBI বা BL)")
            return
        op = parts[1].upper()
        try:
            rate = float(parts[2])
            if cmd == '/setrate':
                seller_rates[op] = rate
                bot.reply_to(message, f"✅ সেলার <b>{op}</b> রেট সেট হয়েছে: <b>{rate}</b> টাকা/পিস")
            else:
                sprinter_rates[op] = rate
                bot.reply_to(message, f"✅ স্প্রিন্টার <b>{op}</b> রেট সেট হয়েছে: <b>{rate}</b> টাকা/পিস")
            trigger_async_backup()
        except Exception:
            bot.reply_to(message, "⚠️ সঠিক সংখ্যা দিন!")
        return

    if cmd in ['/addpay', '/addsppay']:
        if len(parts) < 3:
            bot.reply_to(message, f"⚠️ সঠিক নিয়ম: <code>{cmd} সেলারের_নাম 5000</code>")
            return
        try:
            amt = float(parts[-1])
            person_name = " ".join(parts[1:-1])
            entry = {"date": get_bd_now().strftime("%Y-%m-%d"), "amount": amt}
            if cmd == '/addpay':
                seller_payments.setdefault(person_name, []).append(entry)
                bot.reply_to(message, f"💰 সেলার <b>{person_name}</b>-এর <b>{amt:,.2f}</b> টাকা পেমেন্ট রেকর্ড হয়েছে।")
            else:
                sprinter_payments.setdefault(person_name, []).append(entry)
                bot.reply_to(message, f"💰 স্প্রিন্টার <b>{person_name}</b>-কে <b>{amt:,.2f}</b> টাকা পেমেন্ট রেকর্ড হয়েছে।")
            trigger_async_backup()
        except Exception:
            bot.reply_to(message, "⚠️ শেষে সঠিক টাকার পরিমাণ দিন!")

@bot.message_handler(commands=['report', 'pdf', 'month', 'monthpdf'])
def date_and_month_report_cmd(message):
    if message.chat.type != 'private' or not is_admin(message.from_user.id):
        return
    parts = message.text.strip().split()
    cmd = parts[0].lower()
    now = get_bd_now()

    if cmd in ['/month', '/monthpdf']:
        target_m = parts[1] if len(parts) > 1 else now.strftime("%Y-%m")
        if cmd == '/monthpdf':
            pdf_buf = create_pdf_report(target_m, is_monthly=True)
            bot.send_document(message.chat.id, pdf_buf, visible_file_name=f"Monthly_Report_{target_m}.pdf", caption=f"📄 <b>SPRINTER MONTHLY REPORT ({target_m})</b>")
        else:
            admin_rep, _, _ = generate_structured_reports(target_m, is_monthly=True)
            bot.send_message(message.chat.id, admin_rep)
    else:
        target_date = parts[1] if len(parts) > 1 else (now - timedelta(days=1)).strftime("%Y-%m-%d")
        if cmd == '/pdf':
            pdf_buf = create_pdf_report(target_date, is_monthly=False)
            bot.send_document(message.chat.id, pdf_buf, visible_file_name=f"Sprinter_Report_{target_date}.pdf", caption=f"📄 <b>SPRINTER DAILY REPORT ({target_date})</b>")
        else:
            admin_rep, _, _ = generate_structured_reports(target_date, is_monthly=False)
            bot.send_message(message.chat.id, admin_rep)

@bot.message_handler(content_types=['contact'])
def handle_contact_verification(message):
    uid = message.from_user.id
    contact = message.contact
    if contact.user_id != uid:
        bot.reply_to(message, "⚠️ অনুগ্রহ করে নিজের টেলিগ্রাম অ্যাকাউন্টের নম্বর শেয়ার করুন!")
        return
    phone = contact.phone_number
    name = message.from_user.first_name
    username = f"@{message.from_user.username}" if message.from_user.username else "নেই"
    verified_users[uid] = {"name": name, "phone": phone, "username": username}
    trigger_async_backup()
    bot.send_message(uid, "✅ আপনার নম্বর ভেরিফাই সম্পন্ন হয়েছে! অ্যাডমিনের অনুমতির জন্য অপেক্ষা করুন।", reply_markup=ReplyKeyboardRemove())

    if uid in pending_join:
        chat_id, group_title = pending_join.pop(uid)
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("✅ Approve", callback_data=f"app_{chat_id}_{uid}"), InlineKeyboardButton("❌ Decline", callback_data=f"dec_{chat_id}_{uid}"))
        if ADMIN_ID:
            bot.send_message(ADMIN_ID, f"🔔 <b>ভেরিফায়েড জয়েন রিকোয়েস্ট!</b>\n📌 গ্রুপ: <b>{group_title}</b>\n👤 নাম: <b>{name}</b> ({username})\n📱 নম্বর: <code>{phone}</code>\n🆔 ID: <code>{uid}</code>", reply_markup=kb)

@bot.chat_join_request_handler()
def handle_join_req(req):
    uid, chat_id, group_title = req.from_user.id, req.chat.id, req.chat.title or "Group"
    pending_join[uid] = (chat_id, group_title)
    if uid in verified_users:
        info = verified_users[uid]
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("✅ Approve", callback_data=f"app_{chat_id}_{uid}"), InlineKeyboardButton("❌ Decline", callback_data=f"dec_{chat_id}_{uid}"))
        if ADMIN_ID:
            bot.send_message(ADMIN_ID, f"🔔 <b>জয়েন রিকোয়েস্ট ({group_title})</b>\n👤 {info['name']} ({info['username']})\n📱 নম্বর: <code>{info['phone']}</code>\n🆔 <code>{uid}</code>", reply_markup=kb)
    else:
        try:
            kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
            kb.add(KeyboardButton("📱 Share My Contact (নম্বর শেয়ার করুন)", request_contact=True))
            bot.send_message(uid, f"🔒 <b>{group_title}</b>-এ প্রবেশ করতে হলে আগে আপনার আসল ফোন নম্বর ভেরিফাই করা বাধ্যতামূলক।\nনিচের বাটনে চাপ দিন:", reply_markup=kb)
        except Exception:
            if ADMIN_ID:
                kb = InlineKeyboardMarkup()
                kb.add(InlineKeyboardButton("❌ Decline", callback_data=f"dec_{chat_id}_{uid}"))
                bot.send_message(ADMIN_ID, f"⚠️ <b>{req.from_user.first_name}</b> (<code>{uid}</code>) <b>{group_title}</b>-এ ঢুকতে চেয়েছেন কিন্তু বটকে Start করেননি।", reply_markup=kb)

@bot.message_handler(commands=['setseller', 'setgp', 'setrobi', 'setbl'])
def set_groups_cmd(message):
    global SELLER_GROUP_ID, GP_GROUP_ID, ROBI_GROUP_ID, BL_GROUP_ID, ADMIN_ID
    if message.chat.type not in ['group', 'supergroup']:
        bot.reply_to(message, "⚠️ কমান্ডটি নির্দিষ্ট গ্রুপের ভেতরে গিয়ে লিখুন!")
        return
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    ADMIN_ID = message.from_user.id
    cmd = message.text.split()[0].lower()
    if cmd == '/setseller':
        SELLER_GROUP_ID = message.chat.id
        bot.reply_to(message, f"✅ <b>Seller Group</b> সেট হয়েছে! (ID: <code>{SELLER_GROUP_ID}</code>)")
    elif cmd == '/setgp':
        GP_GROUP_ID = message.chat.id
        bot.reply_to(message, f"✅ <b>GP Group (017/013)</b> সেট হয়েছে! (ID: <code>{GP_GROUP_ID}</code>)")
    elif cmd == '/setrobi':
        ROBI_GROUP_ID = message.chat.id
        bot.reply_to(message, f"✅ <b>Robi Group (018/016)</b> সেট হয়েছে! (ID: <code>{ROBI_GROUP_ID}</code>)")
    elif cmd == '/setbl':
        BL_GROUP_ID = message.chat.id
        bot.reply_to(message, f"✅ <b>BL Group (019/014)</b> সেট হয়েছে! (ID: <code>{BL_GROUP_ID}</code>)")
    trigger_async_backup()

@bot.message_handler(commands=['clip'])
def set_clip(message):
    global ADMIN_ID
    if message.chat.type != 'private': return
    ADMIN_ID = message.from_user.id
    raw_text = ""
    if message.reply_to_message and message.reply_to_message.document:
        f_info = bot.get_file(message.reply_to_message.document.file_id)
        raw_text = bot.download_file(f_info.file_path).decode("utf-8", errors="ignore")
    elif message.reply_to_message and message.reply_to_message.text:
        raw_text = message.reply_to_message.text
    else:
        raw_text = message.text.replace('/clip', '', 1).strip()
    items = parse_clip_blocks(raw_text)
    if not items:
        bot.reply_to(message, "⚠️ সঠিক H1/NID/Pin/DOB লিস্ট পাওয়া যায়নি!")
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
        admin_rep, _, _ = generate_structured_reports(today_str, is_monthly=False)
        bot.send_message(message.chat.id, admin_rep, reply_markup=get_admin_home_kb())
    elif message.text == "⏮️ Yesterday Report":
        admin_rep, _, _ = generate_structured_reports(yesterday_str, is_monthly=False)
        bot.send_message(message.chat.id, admin_rep, reply_markup=get_admin_home_kb())
    elif message.text == "📆 Monthly Report":
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton(f"📆 চলতি মাস ({this_month_str})", callback_data=f"getmrep_{this_month_str}"),
            InlineKeyboardButton(f"⏮️ গত মাস ({last_month_str})", callback_data=f"getmrep_{last_month_str}"),
            InlineKeyboardButton(f"📄 চলতি মাস PDF", callback_data=f"getmpdf_{this_month_str}"),
            InlineKeyboardButton(f"📄 গত মাস PDF", callback_data=f"getmpdf_{last_month_str}")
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
        bot.send_message(message.chat.id, "📄 <b>কোন দিনের কাজের PDF রিপোর্ট ডাউনলোড করবেন?</b>", reply_markup=kb)
    elif message.text == "💰 Payment Ledger":
        bot.send_message(message.chat.id, build_payment_ledger_text(), reply_markup=get_admin_home_kb())
    elif message.text == "🧾 Payment PDF":
        pay_buf = create_payment_pdf()
        bot.send_document(message.chat.id, pay_buf, visible_file_name=f"Private_Payment_Ledger_{today_str}.pdf", caption=f"🧾 <b>ADMIN PRIVATE PAYMENT LEDGER ({today_str})</b>", reply_markup=get_admin_home_kb())
    elif message.text == "💾 Backup Now":
        save_backup_to_github()
        bot.send_message(message.chat.id, "💾 <b>সব ডাটা নিরাপদে GitHub-এ ব্যাকআপ সেভ হয়েছে!</b>", reply_markup=get_admin_home_kb())
    elif message.text == "🟢 Bot ON":
        BOT_ACTIVE = True
        bot.send_message(message.chat.id, "🟢 <b>বট চালু (ON) করা হয়েছে!</b>", reply_markup=get_admin_home_kb())
    elif message.text == "🔴 Bot OFF":
        BOT_ACTIVE = False
        bot.send_message(message.chat.id, "🔴 <b>বট বন্ধ (OFF) করা হয়েছে!</b>", reply_markup=get_admin_home_kb())

def create_and_dispatch_job(source_chat_id, sender_user, retail_code, password, numbers, operator, reply_msg_id):
    global job_counter
    group_map = {"GP": GP_GROUP_ID, "ROBI": ROBI_GROUP_ID, "BL": BL_GROUP_ID}
    target_chat = group_map.get(operator)
    if not target_chat:
        bot.send_message(source_chat_id, f"⚠️ <b>{operator} Group</b> এখনো সেট করা হয়নি! গ্রুপে গিয়ে <code>/set{operator.lower()}</code> লিখুন।", reply_to_message_id=reply_msg_id)
        return

    job_counter += 1
    jid = job_counter
    now = get_bd_now()
    seller_name = sender_user.first_name
    seller_stats[seller_name] = seller_stats.get(seller_name, 0) + 1

    jobs[jid] = {
        "code": retail_code or "N/A", "password": password or "N/A", "operator": operator,
        "date": now.strftime("%Y-%m-%d %I:%M %p"),
        "work_date": now.strftime("%Y-%m-%d"),
        "seller_name": seller_name, "seller_id": sender_user.id,
        "receiver": "Waiting...", "receiver_clean": "Unassigned", "sprinter_id": None,
        "reacted": False, "timer_sec": 0, "timer_label": "OFF", "waiting": False,
        "chat_open": False, "show_list": False, "numbers": numbers,
        "statuses": ["🟣"] * len(numbers), "current_idx": 0,
        "done": 0, "noe": 0, "serv": 0,
        "seller_chat_id": source_chat_id, "target_chat_id": target_chat,
        "otp_ready": False
    }

    sent = bot.send_message(target_chat, format_post(jid), reply_markup=get_keyboard(jid))
    jobs[jid]["msg_id"] = sent.message_id
    msg_to_job[sent.message_id] = jid
    trigger_async_backup()

    skb = InlineKeyboardMarkup()
    skb.add(InlineKeyboardButton("🟢 আমি এখন OTP দিতে প্রস্তুত (Ready)", callback_data=f"selready_{jid}"))
    s_msg = bot.send_message(
        source_chat_id,
        f"✅ কাজটি গ্রহণ করা হয়েছে! (ID: <b>#{jid}</b> | {operator})\n"
        f"🔹 Retail: <code>{jobs[jid]['code']}</code> | মোট নম্বর: <b>{len(numbers)}</b>\n\n"
        f"👇 OTP দেওয়ার জন্য প্রস্তুত হলে নিচের বাটনে চাপ দিন:",
        reply_to_message_id=reply_msg_id,
        reply_markup=skb
    )
    jobs[jid]["seller_card_id"] = s_msg.message_id

@bot.message_handler(content_types=['text', 'photo'])
def handle_all_messages(message):
    global ADMIN_ID
    uid = message.from_user.id
    chat_id = message.chat.id

    if uid in waiting_proof and message.content_type == 'photo':
        jid = waiting_proof.pop(uid)
        if jid in jobs:
            j = jobs[jid]
            photo_id = message.photo[-1].file_id
            waiting_otp_input[j["seller_chat_id"]] = jid
            bot.send_photo(j["seller_chat_id"], photo_id, caption=f"📸 <b>স্প্রিন্টার প্রুফসহ OTP পাঠিয়েছেন! (#{jid} | Retail: {j['code']})</b>\n\n👇 অনুগ্রহ করে এখন ৬ ডিজিটের OTP কোডটি এই গ্রুপে লিখে বা পেস্ট করে পাঠান:")
            bot.reply_to(message, "✅ প্রুফসহ সেলারকে জানানো হয়েছে!")
        return

    if not message.text:
        return

    if uid in custom_timer_wait:
        jid, c_chat_id, msg_id, prompt_msg_id = custom_timer_wait.pop(uid)
        try:
            mins = float(message.text.strip())
            if mins <= 0 or mins > 60: raise ValueError()
            if jid in jobs:
                jobs[jid]["timer_sec"] = int(round(mins * 60))
                jobs[jid]["timer_label"] = f"{mins:g} Min"
                update_main_message(jid, c_chat_id, msg_id)
            bot.delete_message(c_chat_id, message.message_id)
            bot.delete_message(c_chat_id, prompt_msg_id)
        except Exception:
            bot.reply_to(message, "⚠️ সঠিক সংখ্যা দিন (যেমন: 2 বা 2.5)।")
        return

    if chat_id == SELLER_GROUP_ID and chat_id in waiting_otp_input:
        otp_match = re.fullmatch(r"\d{6}", message.text.strip())
        if otp_match:
            jid = waiting_otp_input.pop(chat_id)
            if jid in jobs:
                j = jobs[jid]
                otp_code = otp_match.group(0)
                kb = InlineKeyboardMarkup(row_width=2)
                kb.add(
                    InlineKeyboardButton("✅ OTP Done (সফল)", callback_data=f"otpres_done_{jid}"),
                    InlineKeyboardButton("❌ Not Match (মিলেনি)", callback_data=f"otpres_nomatch_{jid}"),
                    InlineKeyboardButton("⏳ OTP Expired (মেয়াদ শেষ)", callback_data=f"otpres_exp_{jid}"),
                    InlineKeyboardButton("🚫 Max Limit (কোড ফুল)", callback_data=f"otpres_max_{jid}")
                )
                bot.send_message(
                    j["target_chat_id"],
                    f"🔑 <b>OTP CODE RECEIVED (#{jid})</b>\n🏃 স্প্রিন্টার: <b>{j['receiver']}</b>\n🔹 Retail: <code>{j['code']}</code>\n🔢 <b>OTP (এক চাপে কপি):</b> <code>{otp_code}</code>\n\n👇 OTP বসানোর পর নিচের ফলাফল বাটনে চাপ দিন:",
                    reply_markup=kb
                )
                bot.reply_to(message, f"📨 OTP (<code>{otp_code}</code>) স্প্রিন্টারের কাছে পাঠানো হয়েছে!")
                return

    if chat_id == SELLER_GROUP_ID or (message.chat.type == 'private' and (not ADMIN_ID or uid == ADMIN_ID)):
        if not BOT_ACTIVE:
            return
        (gp_code, gp_pass, gp_nums), (robi_code, robi_pass, robi_nums), (bl_code, bl_pass, bl_nums) = parse_work_message(message.text)

        valid_gp = bool(gp_nums and gp_code and gp_pass)
        valid_robi = bool(robi_nums and robi_code)
        valid_bl = bool(bl_nums and bl_code)

        if not (valid_gp or valid_robi or valid_bl):
            return

        if ADMIN_ID and (message.forward_from or message.forward_sender_name):
            if message.forward_from:
                f_name = message.forward_from.first_name
                f_user = f"@{message.forward_from.username}" if message.forward_from.username else "নেই"
                src_text = f"👤 নাম: <b>{f_name}</b> ({f_user}) | ID: <code>{message.forward_from.id}</code>"
            else:
                src_text = f"👤 নাম: <b>{message.forward_sender_name}</b> (প্রাইভেসি লক করা)"
            bot.send_message(ADMIN_ID, f"🕵️‍♂️ <b>গোপন ফরওয়ার্ড সোর্স তথ্য:</b>\n💼 সেলার: <b>{message.from_user.first_name}</b>\n🔗 মূল সোর্স: {src_text}")

        if valid_gp: create_and_dispatch_job(chat_id, message.from_user, gp_code, gp_pass, gp_nums, "GP", message.message_id)
        if valid_robi: create_and_dispatch_job(chat_id, message.from_user, robi_code, robi_pass, robi_nums, "ROBI", message.message_id)
        if valid_bl: create_and_dispatch_job(chat_id, message.from_user, bl_code, bl_pass, bl_nums, "BL", message.message_id)

@bot.message_reaction_handler()
def handle_reaction(reaction):
    if not BOT_ACTIVE: return
    msg_id, chat_id = reaction.message_id, reaction.chat.id
    if msg_id in msg_to_job and reaction.new_reaction:
        jid = msg_to_job[msg_id]
        if jid in jobs and not jobs[jid].get("reacted", False):
            jobs[jid]["reacted"] = True
            if reaction.user:
                jobs[jid]["receiver"] = f"Sprinter {reaction.user.first_name}"
                jobs[jid]["receiver_clean"] = reaction.user.first_name
                jobs[jid]["sprinter_id"] = reaction.user.id
            update_main_message(jid, chat_id, msg_id)
            trigger_async_backup()

@bot.callback_query_handler(func=lambda call: True)
def handle_buttons(call):
    if not BOT_ACTIVE:
        bot.answer_callback_query(call.id, "🔴 বট অফ রাখা হয়েছে!", show_alert=True); return
    parts = call.data.split('_')
    action = parts[0]

    if action == "getpdf":
        target_d = parts[1]
        pdf_buf = create_pdf_report(target_d, is_monthly=False)
        bot.send_document(call.message.chat.id, pdf_buf, visible_file_name=f"Sprinter_Report_{target_d}.pdf", caption=f"📄 <b>SPRINTER DAILY REPORT ({target_d})</b>")
        bot.answer_callback_query(call.id); return

    if action == "getmrep":
        target_m = parts[1]
        admin_rep, _, _ = generate_structured_reports(target_m, is_monthly=True)
        bot.send_message(call.message.chat.id, admin_rep)
        bot.answer_callback_query(call.id); return

    if action == "getmpdf":
        target_m = parts[1]
        pdf_buf = create_pdf_report(target_m, is_monthly=True)
        bot.send_document(call.message.chat.id, pdf_buf, visible_file_name=f"Monthly_Report_{target_m}.pdf", caption=f"📄 <b>SPRINTER MONTHLY REPORT ({target_m})</b>")
        bot.answer_callback_query(call.id); return

    if action in ["app", "dec"]:
        chat_id, uid = int(parts[1]), int(parts[2])
        try:
            if action == "app":
                bot.approve_chat_join_request(chat_id, uid)
                bot.edit_message_text(f"✅ ইউজার (<code>{uid}</code>) গ্রুপে অ্যাপ্রুভ করা হয়েছে!", call.message.chat.id, call.message.message_id)
            else:
                bot.decline_chat_join_request(chat_id, uid)
                bot.edit_message_text(f"❌ ইউজার (<code>{uid}</code>) রিকোয়েস্ট বাতিল করা হয়েছে।", call.message.chat.id, call.message.message_id)
        except Exception as e:
            bot.answer_callback_query(call.id, f"⚠️ {e}", show_alert=True)
        return

    if action in ["clipdone", "clipclose"]:
        if action == "clipclose":
            bot.delete_message(call.message.chat.id, call.message.message_id); return
        if clip_data["idx"] < len(clip_data["items"]):
            if parts[1] == "small": clip_data["small_used"] += 1
            elif parts[1] == "big": clip_data["big_used"] += 1
            clip_data["total_done"] += 1
            clip_data["idx"] += 1
        bot.edit_message_text(format_clip_card(), call.message.chat.id, call.message.message_id, reply_markup=get_clip_keyboard())
        bot.answer_callback_query(call.id, "✅ কাউন্ট হয়েছে এবং পরেরটি দেওয়া হলো!")
        return

    if action == "selready":
        jid = int(parts[1])
        if jid not in jobs: return
        j = jobs[jid]
        j["otp_ready"] = True
        bot.edit_message_text(f"🟢 <b>আপনি OTP দেওয়ার জন্য প্রস্তুত হয়েছেন (#{jid} | Retail: {j['code']})</b>\n⏳ স্প্রিন্টারের সাড়ার জন্য অপেক্ষা করা হচ্ছে...", call.message.chat.id, call.message.message_id)
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("🙋‍♂️ আমিও রেডি (Send OTP)", callback_data=f"spready_{jid}"))
        bot.send_message(j["target_chat_id"], f"🔔 <b>OTP ALERT (#{jid} | Retail: {j['code']})</b>\nসেলার এই কোডে এখন OTP দিতে প্রস্তুত হয়েছেন!\n⚠️ যিনি রিঅ্যাক্ট দিয়েছেন তিনি নিচের বাটনে চাপুন:", reply_markup=kb)
        bot.answer_callback_query(call.id, "✅ স্প্রিন্টার গ্রুপে নোটিফিকেশন পাঠানো হয়েছে!")
        return

    if action == "spready":
        jid = int(parts[1])
        if jid not in jobs: return
        j = jobs[jid]
        if not j.get("reacted", False):
            bot.answer_callback_query(call.id, "🔒 আগে মূল কাজের মেসেজে রিঅ্যাক্ট দিন!", show_alert=True); return
        j["receiver"] = f"Sprinter {call.from_user.first_name}"
        j["receiver_clean"] = call.from_user.first_name
        j["sprinter_id"] = call.from_user.id
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(InlineKeyboardButton("📸 With Proof (স্ক্রিনশটসহ)", callback_data=f"otpproof_yes_{jid}"), InlineKeyboardButton("📨 Without Proof (OTP গেছে)", callback_data=f"otpproof_no_{jid}"))
        bot.edit_message_text(f"🙋‍♂️ <b>{j['receiver']}</b> OTP দেওয়ার জন্য প্রস্তুত (#{jid})!\n👇 নিচের যেকোনো একটি অপশন বেছে নিন:", call.message.chat.id, call.message.message_id, reply_markup=kb)
        bot.answer_callback_query(call.id)
        return

    if action == "otpproof":
        mode, jid = parts[1], int(parts[2])
        if jid not in jobs: return
        j = jobs[jid]
        if mode == "yes":
            waiting_proof[call.from_user.id] = jid
            bot.edit_message_text(f"📸 <b>{call.from_user.first_name}</b>, এখন গ্যালারি থেকে স্ক্রিনশটটি এই গ্রুপে পাঠিয়ে দিন (#{jid}):", call.message.chat.id, call.message.message_id)
            bot.answer_callback_query(call.id, "📸 স্ক্রিনশট পাঠান!")
        else:
            waiting_otp_input[j["seller_chat_id"]] = jid
            bot.edit_message_text(f"📨 সেলারকে জানানো হয়েছে যে OTP পাঠানো হয়েছে (#{jid})! সেলারের ৬-ডিজিট OTP-এর জন্য অপেক্ষা করুন...", call.message.chat.id, call.message.message_id)
            bot.send_message(j["seller_chat_id"], f"📨 <b>স্প্রিন্টার OTP পাঠিয়েছেন! (#{jid} | Retail: {j['code']})</b>\n\n👇 অনুগ্রহ করে ৬ ডিজিটের OTP কোডটি এই গ্রুপে লিখে বা পেস্ট করে পাঠান:")
            bot.answer_callback_query(call.id, "✅ সেলারকে জানানো হয়েছে!")
        return

    if action == "otpres":
        res_type, jid = parts[1], int(parts[2])
        if jid not in jobs: return
        j = jobs[jid]
        if res_type == "done":
            sp_txt = "✅ <b>OTP সফলভাবে ডান হয়েছে!</b> কাজ রানিং চলছে।"
            sel_txt = f"✅ <b>সঠিক হয়েছে! (#{jid} | Retail: {j['code']})</b>\nOTP সফলভাবে ডান হয়েছে এবং কাজ রানিং চলছে।"
        elif res_type == "nomatch":
            waiting_otp_input[j["seller_chat_id"]] = jid
            sp_txt = "❌ <b>OTP Not Match!</b> সেলারকে পুনরায় সঠিক OTP দিতে বলা হয়েছে।"
            sel_txt = f"❌ <b>OTP কোডটি মেলেনি (Not Match)! (#{jid} | Retail: {j['code']})</b>\nঅনুগ্রহ করে সঠিক ৬-ডিজিট OTP কোডটি আবার পাঠান।"
        elif res_type == "exp":
            sp_txt = "⏳ <b>OTP Expired!</b> সেলারকে জানানো হয়েছে।"
            sel_txt = f"⏳ <b>OTP-এর মেয়াদ শেষ (Expired) হয়ে গেছে! (#{jid} | Retail: {j['code']})</b>\nস্প্রিন্টার পুনরায় চেষ্টা করছেন।"
        elif res_type == "max":
            sp_txt = "🚫 <b>Max Limit!</b> সেলারকে কোড খালি করতে বলা হয়েছে।"
            sel_txt = f"🚫 <b>কোডটি অলরেডি ফুল (Max) হয়ে গেছে! (#{jid} | Retail: {j['code']})</b>\nঅনুগ্রহ করে এখান থেকে একটি ডিভাইস রিমুভ করে খালি করুন।"
        bot.edit_message_text(sp_txt, call.message.chat.id, call.message.message_id)
        bot.send_message(j["seller_chat_id"], sel_txt)
        bot.answer_callback_query(call.id, "✅ সেলারকে আপডেট পাঠানো হয়েছে!")
        return

    jid = int(parts[1])
    if jid not in jobs: return
    j = jobs[jid]
    sprinter_name = f"Sprinter {call.from_user.first_name}"

    if action not in ["chat", "dele", "graph"] and not j.get("reacted", False):
        bot.answer_callback_query(call.id, "🔒 কাজ শুরু করতে আগে মেসেজে একটি রিঅ্যাক্ট (❤️ বা 👍) দিন!", show_alert=True); return

    if action == "tim":
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(InlineKeyboardButton("⏱️ 2.5 Min", callback_data=f"settim150_{jid}"), InlineKeyboardButton("⏱️ 3 Min", callback_data=f"settim180_{jid}"), InlineKeyboardButton("✏️ Custom Time", callback_data=f"settimcust_{jid}"), InlineKeyboardButton("🔴 Timer OFF", callback_data=f"settim0_{jid}"))
        bot.send_message(call.message.chat.id, f"⏳ <b>Timer সেট করুন (#{jid}):</b>", reply_markup=kb)
        bot.answer_callback_query(call.id); return

    if action.startswith("settim"):
        val = action.replace("settim", "")
        try: bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception: pass
        if val == "150": j["timer_sec"], j["timer_label"] = 150, "2.5 Min"
        elif val == "180": j["timer_sec"], j["timer_label"] = 180, "3 Min"
        elif val == "0": j["timer_sec"], j["timer_label"], j["waiting"] = 0, "OFF", False
        elif val == "cust":
            prompt = bot.send_message(call.message.chat.id, f"✏️ <b>{call.from_user.first_name}</b>, কত মিনিট টাইমার দেবেন তা লিখুন:")
            custom_timer_wait[call.from_user.id] = (jid, call.message.chat.id, j["msg_id"], prompt.message_id)
            bot.answer_callback_query(call.id); return
        update_main_message(jid, call.message.chat.id, j["msg_id"])
        bot.answer_callback_query(call.id, "✅ টাইমার আপডেট হয়েছে!"); return

    if action == "start":
        j["receiver"] = sprinter_name
        j["receiver_clean"] = call.from_user.first_name
        j["sprinter_id"] = call.from_user.id
        bot.answer_callback_query(call.id, f"🚀 {sprinter_name} শুরু করেছেন!")
    elif action in ["done", "noe", "serv"]:
        if j.get("waiting", False):
            bot.answer_callback_query(call.id, f"⏳ {j['timer_label']} পূর্ণ হলে পরের নম্বর আসবে!", show_alert=True); return
        if j["current_idx"] < len(j["numbers"]):
            if sprinter_name not in sprinter_stats: sprinter_stats[sprinter_name] = {"done": 0, "noe": 0, "serv": 0}
            if action == "done":
                j["statuses"][j["current_idx"]] = "🟢"; j["done"] += 1; sprinter_stats[sprinter_name]["done"] += 1
                now_bd = get_bd_now()
                hourly_logs.append((now_bd.strftime("%Y-%m-%d"), now_bd.hour, call.from_user.first_name, 1))
            elif action == "noe": j["statuses"][j["current_idx"]] = "🔵"; j["noe"] += 1; sprinter_stats[sprinter_name]["noe"] += 1
            elif action == "serv": j["statuses"][j["current_idx"]] = "🔴"; j["serv"] += 1; sprinter_stats[sprinter_name]["serv"] += 1
            j["current_idx"] += 1
            j["receiver"] = sprinter_name
            j["receiver_clean"] = call.from_user.first_name
            j["sprinter_id"] = call.from_user.id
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
        bot.answer_callback_query(call.id, "👁️ লিস্ট পরিবর্তন হয়েছে।")
    elif action == "chat":
        if not is_admin(call.from_user.id):
            bot.answer_callback_query(call.id, "⛔ শুধু Admin পারবেন!", show_alert=True); return
        j["chat_open"] = not j["chat_open"]
        try:
            bot.set_chat_permissions(call.message.chat.id, ChatPermissions(can_send_messages=j["chat_open"]))
            bot.answer_callback_query(call.id, "🔓 চ্যাট খোলা হয়েছে!" if j["chat_open"] else "🔒 চ্যাট বন্ধ করা হয়েছে!", show_alert=True)
        except Exception as e:
            bot.answer_callback_query(call.id, f"⚠️ {e}", show_alert=True)
        return
    elif action == "clip":
        if not clip_data["items"]:
            bot.answer_callback_query(call.id, "⚠️ Clip খালি!", show_alert=True); return
        bot.send_message(call.message.chat.id, format_clip_card(), reply_markup=get_clip_keyboard())
        bot.answer_callback_query(call.id); return
    elif action == "dele":
        if not is_admin(call.from_user.id):
            bot.answer_callback_query(call.id, "⛔ শুধু Admin পারবেন!", show_alert=True); return
        bot.delete_message(call.message.chat.id, call.message.message_id); return
    elif action == "orig":
        bot.send_message(call.message.chat.id, f"📁 <b>Original List (#{jid}):</b>\n<code>" + "\n".join(j["numbers"]) + "</code>"); return
    elif action == "graph":
        bot.answer_callback_query(call.id, f"📊 #{jid}: 🟢 {j['done']} | 🔵 {j['noe']} | 🔴 {j['serv']} | মোট: {len(j['numbers'])}", show_alert=True); return
    elif action == "otp":
        bot.answer_callback_query(call.id, "🔔 সেলার OTP Ready চাপলে এখানে লাইভ OTP আসবে!", show_alert=True); return

    update_main_message(jid, call.message.chat.id, call.message.message_id)

if __name__ == "__main__":
    load_backup_from_github()
    threading.Thread(target=run_flask, daemon=True).start()
    threading.Thread(target=midnight_report_scheduler, daemon=True).start()
    while True:
        try:
            bot.infinity_polling(timeout=30, long_polling_timeout=25, allowed_updates=["message", "callback_query", "chat_join_request", "message_reaction"])
        except Exception:
            time.sleep(3)

D