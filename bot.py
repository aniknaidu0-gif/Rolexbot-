import os, re, io, time, threading
from datetime import datetime, timezone, timedelta
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, ChatPermissions
from fpdf import FPDF
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

TOKEN = os.environ.get("TOKEN")
bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)
BD_TZ = timezone(timedelta(hours=6))

# গ্রুপ ও অ্যাডমিন কনফিগারেশন
ADMIN_ID = None
SELLER_GROUP_ID = None
GP_GROUP_ID = None
ROBI_GROUP_ID = None
BL_GROUP_ID = None
BOT_ACTIVE = True

# ডাটা স্টোরেজ
jobs = {}
msg_to_job = {}
sprinter_stats = {}
seller_stats = {}
hourly_logs = []  # (date_str, hour_int, sprinter_name, count)
verified_users = {}
pending_join = {}
waiting_proof = {}
waiting_otp_input = {}
clip_data = {"items": [], "idx": 0, "small_used": 0, "big_used": 0, "total_done": 0}
custom_timer_wait = {}
job_counter = 1041
last_report_date = ""

@app.route('/')
def home():
    return "Rolexbot Master System (GP/ROBI/BL + PDF + Candle + Live OTP) is Running!"

def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

def get_bd_now():
    return datetime.now(BD_TZ)

def get_admin_home_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("📊 Live Dashboard"), KeyboardButton("🕯️ Hourly Candle"))
    kb.add(KeyboardButton("📑 Sprinter Report"), KeyboardButton("📄 PDF Report"))
    kb.add(KeyboardButton("🟢 Bot ON"), KeyboardButton("🔴 Bot OFF"))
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

def parse_work_message(text):
    tokens = re.findall(r"\d+", text)
    retail_code, password = None, None
    gp_nums, robi_nums, bl_nums = [], [], []
    for num in tokens:
        if len(num) == 8 and not retail_code:
            retail_code = num
        elif len(num) == 6 and not password:
            password = num
        else:
            clean_num = None
            if len(num) == 10 and num.startswith("1"):
                clean_num = "0" + num
            elif len(num) == 11 and num.startswith("01"):
                clean_num = num
            elif len(num) == 13 and num.startswith("8801"):
                clean_num = num[2:]
            elif len(num) == 14 and num.startswith("08801"):
                clean_num = num[3:]
            if clean_num:
                if clean_num.startswith(("017", "013")):
                    gp_nums.append(clean_num)
                elif clean_num.startswith(("018", "016")):
                    robi_nums.append(clean_num)
                elif clean_num.startswith(("019", "014")):
                    bl_nums.append(clean_num)
                else:
                    gp_nums.append(clean_num)
    return retail_code, password, gp_nums, robi_nums, bl_nums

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

# ছবির ফরম্যাট অনুযায়ী SPRINTER DAILY REPORT তৈরি (Admin, Seller ও Sprinter-এর জন্য আলাদা)
def generate_structured_reports(target_date_str):
    # ফিল্টার করা কাজসমূহ
    day_jobs = [j for j in jobs.values() if j["work_date"] == target_date_str]
    if not day_jobs:
        day_jobs = list(jobs.values())

    # 1. Admin Master Report (Group -> Sprinter -> Seller -> Code)
    admin_lines = [
        "📊 <b>SPRINTER DAILY REPORT</b>",
        f"🗓️ Done Date: <b>{target_date_str}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━"
    ]
    if not day_jobs:
        admin_lines.append("\nআজকে কোনো কাজের রেকর্ড পাওয়া যায়নি।")
    else:
        operators = sorted(list(set(j["operator"] for j in day_jobs)))
        grand_total = 0
        for op in operators:
            op_jobs = [j for j in day_jobs if j["operator"] == op]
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
                        admin_lines.append(f"<code>{j['code']}</code> — <b>{done_cnt}</b> পিস")
                    admin_lines.append(f"Sub-total: <b>{sub_total}</b> পিস")
                    sp_total += sub_total
                admin_lines.append(f"<b>Sprinter Total: {sp_total} পিস</b>")
                group_total += sp_total
            admin_lines.append(f"━━━━━━━━━━━━━━━━━━━━━━\n<b>Group Total ({op}): {group_total} পিস</b>")
            grand_total += group_total
        admin_lines.append(f"\n🏆 <b>ALL GROUP GRAND TOTAL: {grand_total} পিস</b>")

    admin_text = "\n".join(admin_lines)

    # 2. Seller-wise Personal Reports (seller_id -> text)
    seller_reports = {}
    seller_ids = set(j["seller_id"] for j in day_jobs if j.get("seller_id"))
    for sid in seller_ids:
        s_jobs = [j for j in day_jobs if j.get("seller_id") == sid]
        s_name = s_jobs[0]["seller_name"]
        s_lines = [
            "📊 <b>SELLER DAILY REPORT</b>",
            f"🗓️ Done Date: <b>{target_date_str}</b>",
            f"👤 Seller: <b>{s_name}</b>",
            "━━━━━━━━━━━━━━━━━━━━━━"
        ]
        s_tot = 0
        for j in s_jobs:
            s_tot += j["done"]
            s_lines.append(f"🔹 [{j['operator']}] <code>{j['code']}</code> — <b>{j['done']}</b> পিস (মোট: {len(j['numbers'])})")
        s_lines.append(f"━━━━━━━━━━━━━━━━━━━━━━\n✅ <b>আপনার সর্বমোট Done: {s_tot} পিস</b>")
        seller_reports[sid] = "\n".join(s_lines)

    # 3. Sprinter-wise Personal Reports (sprinter_id -> text)
    sprinter_reports = {}
    sprinter_ids = set(j["sprinter_id"] for j in day_jobs if j.get("sprinter_id"))
    for spid in sprinter_ids:
        sp_jobs = [j for j in day_jobs if j.get("sprinter_id") == spid]
        sp_name = sp_jobs[0]["receiver_clean"]
        sp_lines = [
            "📊 <b>SPRINTER DAILY REPORT</b>",
            f"🗓️ Done Date: <b>{target_date_str}</b>",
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

# এক ক্লিকে PDF ফাইল তৈরি
def create_pdf_report(target_date_str):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "SPRINTER DAILY REPORT", ln=True, align="C")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Done Date: {target_date_str}", ln=True, align="C")
    pdf.ln(5)

    day_jobs = [j for j in jobs.values() if j["work_date"] == target_date_str]
    if not day_jobs:
        day_jobs = list(jobs.values())

    if not day_jobs:
        pdf.cell(0, 10, "No work data recorded for this date.", ln=True)
    else:
        operators = sorted(list(set(j["operator"] for j in day_jobs)))
        grand_total = 0
        for op in operators:
            op_jobs = [j for j in day_jobs if j["operator"] == op]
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
                        pdf.cell(0, 6, f"      Code {j['code']}  ---  {done_cnt} pcs (Done: {j['done']}, NoE: {j['noe']}, Serv: {j['serv']})", ln=True)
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
    pdf_bytes = pdf.output()
    buf.write(pdf_bytes)
    buf.seek(0)
    return buf

# ঘণ্টা-ওয়াইজ লাইভ ক্যান্ডেল চার্ট তৈরি
def create_hourly_candle_chart():
    now = get_bd_now()
    today_str = now.strftime("%Y-%m-%d")
    hours = list(range(8, 24))  # সকাল ৮টা থেকে রাত ১১টা
    counts = [0] * len(hours)

    for d_str, hr, sp, cnt in hourly_logs:
        if d_str == today_str and 8 <= hr <= 23:
            counts[hr - 8] += cnt

    # ক্যান্ডেলস্টিক স্টাইল বার (Open -> Close ও হাই-লো উইক)
    fig, ax = plt.subplots(figsize=(9, 4.5), dpi=130)
    fig.patch.set_facecolor('#12161f')
    ax.set_facecolor('#181d27')

    cum = 0
    for i, h in enumerate(hours):
        c = counts[i]
        low = cum
        high = cum + c + (1 if c > 0 else 0)
        color = '#00e676' if c > 0 else '#546e7a'
        # উইক (Wick)
        ax.plot([i, i], [low, high], color=color, linewidth=1.5)
        # ক্যান্ডেল বডি (Body)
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

    # টেক্সট সামারি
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
            bot.send_message(
                uid,
                "✅ <b>Rolexbot Master Admin Panel</b>\n\n"
                "📌 <b>গ্রুপ সেটআপ কমান্ডসমূহ:</b>\n"
                "• Seller গ্রুপে লিখুন: <code>/setseller</code>\n"
                "• GP গ্রুপে লিখুন: <code>/setgp</code>\n"
                "• Robi গ্রুপে লিখুন: <code>/setrobi</code>\n"
                "• BL (Banglalink) গ্রুপে লিখুন: <code>/setbl</code>\n"
                "• ক্লিপ লিস্ট সেট: <code>/clip</code> লিখে নিচে লিস্ট দিন",
                reply_markup=get_admin_home_kb()
            )
        else:
            kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
            kb.add(KeyboardButton("📱 Share My Contact", request_contact=True))
            bot.send_message(uid, "👋 স্বাগতম! ভেরিফিকেশনের জন্য নিচের বাটনে চাপ দিয়ে আপনার নম্বর শেয়ার করুন:", reply_markup=kb)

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

@bot.message_handler(func=lambda m: m.chat.type == 'private' and m.text in ["📊 Live Dashboard", "🕯️ Hourly Candle", "📑 Sprinter Report", "📄 PDF Report", "🟢 Bot ON", "🔴 Bot OFF"])
def admin_home_buttons(message):
    global BOT_ACTIVE
    if ADMIN_ID and message.from_user.id != ADMIN_ID: return
    today_str = get_bd_now().strftime("%Y-%m-%d")

    if message.text in ["📊 Live Dashboard", "📑 Sprinter Report"]:
        admin_rep, _, _ = generate_structured_reports(today_str)
        bot.send_message(message.chat.id, admin_rep, reply_markup=get_admin_home_kb())
    elif message.text == "🕯️ Hourly Candle":
        img_buf, caption_txt = create_hourly_candle_chart()
        bot.send_photo(message.chat.id, img_buf, caption=caption_txt, reply_markup=get_admin_home_kb())
    elif message.text == "📄 PDF Report":
        pdf_buf = create_pdf_report(today_str)
        bot.send_document(message.chat.id, pdf_buf, visible_file_name=f"Sprinter_Report_{today_str}.pdf", caption=f"📄 <b>SPRINTER DAILY REPORT ({today_str})</b>", reply_markup=get_admin_home_kb())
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
        "code": retail_code, "password": password, "operator": operator,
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

    skb = InlineKeyboardMarkup()
    skb.add(InlineKeyboardButton("🟢 আমি এখন OTP দিতে প্রস্তুত (Ready)", callback_data=f"selready_{jid}"))
    s_msg = bot.send_message(
        source_chat_id,
        f"✅ কাজটি গ্রহণ করা হয়েছে! (ID: <b>#{jid}</b> | {operator})\n"
        f"🔹 Retail: <code>{retail_code}</code> | মোট নম্বর: <b>{len(numbers)}</b>\n\n"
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
        retail_code, password, gp_nums, robi_nums, bl_nums = parse_work_message(message.text)
        if not retail_code or not password or (not gp_nums and not robi_nums and not bl_nums):
            if message.chat.type == 'private':
                bot.reply_to(message, "⚠️ মেসেজে ৮ ডিজিট কোড, ৬ ডিজিট পাসওয়ার্ড এবং নম্বর ঠিকমতো পাওয়া যায়নি!")
            return

        if ADMIN_ID and (message.forward_from or message.forward_sender_name):
            if message.forward_from:
                f_name = message.forward_from.first_name
                f_user = f"@{message.forward_from.username}" if message.forward_from.username else "নেই"
                src_text = f"👤 নাম: <b>{f_name}</b> ({f_user}) | ID: <code>{message.forward_from.id}</code>"
            else:
                src_text = f"👤 নাম: <b>{message.forward_sender_name}</b> (প্রাইভেসি লক করা)"
            bot.send_message(ADMIN_ID, f"🕵️‍♂️ <b>গোপন ফরওয়ার্ড সোর্স তথ্য:</b>\n💼 সেলার: <b>{message.from_user.first_name}</b>\n🔗 মূল সোর্স: {src_text}\n🔹 Retail কোড: <code>{retail_code}</code>")

        if gp_nums: create_and_dispatch_job(chat_id, message.from_user, retail_code, password, gp_nums, "GP", message.message_id)
        if robi_nums: create_and_dispatch_job(chat_id, message.from_user, retail_code, password, robi_nums, "ROBI", message.message_id)
        if bl_nums: create_and_dispatch_job(chat_id, message.from_user, retail_code, password, bl_nums, "BL", message.message_id)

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

@bot.callback_query_handler(func=lambda call: True)
def handle_buttons(call):
    if not BOT_ACTIVE:
        bot.answer_callback_query(call.id, "🔴 বট অফ রাখা হয়েছে!", show_alert=True); return
    parts = call.data.split('_')
    action = parts[0]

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
        if ADMIN_ID and call.from_user.id != ADMIN_ID:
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
        if ADMIN_ID and call.from_user.id != ADMIN_ID:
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
    threading.Thread(target=run_flask, daemon=True).start()
    threading.Thread(target=midnight_report_scheduler, daemon=True).start()
    while True:
        try:
            bot.infinity_polling(timeout=30, long_polling_timeout=25, allowed_updates=["message", "callback_query", "chat_join_request", "message_reaction"])
        except Exception:
            time.sleep(3)
