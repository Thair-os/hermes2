import base64
from groq import Groq
import os, smtplib, json
from telegram import Update
from telegram.ext import ApplicationBuilder, MessageHandler, CommandHandler, filters, ContextTypes
from dotenv import load_dotenv
from ddgs import DDGS
from datetime import time
from email.mime.text import MIMEText

load_dotenv('/root/.env')
OWNER_ID = 2133959106
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
GMAIL = os.getenv("GMAIL_USER")
GPASS = os.getenv("GMAIL_PASS")
TASKS_FILE = "tasks.json"

history = [{"role":"system","content":"""انت Hermes Agent مساعد شخصي ذكي لثائر.
تتذكر المحادثة وتبني عليها.
تقدر تنفذ المهام التالية:
- حفظ ومتابعة المهام والمشاريع
- ارسال ايميل
- البحث على الانترنت
- تقارير يومية
اجب بالعربية دائما بشكل مفيد ومباشر."""}]

def load_tasks():
    if os.path.exists(TASKS_FILE):
        with open(TASKS_FILE) as f:
            return json.load(f)
    return []

def save_tasks(tasks):
    with open(TASKS_FILE, "w") as f:
        json.dump(tasks, f, ensure_ascii=False)

def search(q):
    try:
        with DDGS() as d:
            r = list(d.text(q, max_results=4))
            return "\n".join([f"- {x['title']}: {x['body']}" for x in r]) if r else ""
    except:
        return ""

def send_email(to, subject, body):
    try:
        msg = MIMEText(body, 'plain', 'utf-8')
        msg['Subject'] = subject
        msg['From'] = GMAIL
        msg['To'] = to
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as s:
            s.login(GMAIL, GPASS)
            s.send_message(msg)
        return True
    except Exception as e:
        return str(e)

async def tasks_cmd(update, context):
    if update.effective_user.id != OWNER_ID: return
    tasks = load_tasks()
    if not tasks:
        await update.message.reply_text("لا توجد مهام حالياً")
        return
    txt = "📋 مهامك:\n\n"
    for i, t in enumerate(tasks, 1):
        status = "✅" if t.get("done") else "⏳"
        txt += f"{i}. {status} {t['task']}\n"
    await update.message.reply_text(txt)

async def done_cmd(update, context):
    if update.effective_user.id != OWNER_ID: return
    if not context.args:
        await update.message.reply_text("مثال: /done 1")
        return
    tasks = load_tasks()
    idx = int(context.args[0]) - 1
    if 0 <= idx < len(tasks):
        tasks[idx]["done"] = True
        save_tasks(tasks)
        await update.message.reply_text(f"✅ تم إنجاز: {tasks[idx]['task']}")

async def clear_cmd(update, context):
    global history
    if update.effective_user.id != OWNER_ID: return
    history = [history[0]]
    await update.message.reply_text("🧹 تم مسح الذاكرة")

async def msg(update, context):
    global history
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("البوت خاص")
        return
    txt = update.message.text
    await update.message.reply_text("⏳ جاري التفكير...")

    # تنفيذ الايميل
    if "ارسل ايميل" in txt or "send email" in txt.lower():
        lines = txt.split("\n")
        to = next((l.split("الى:")[-1].strip() for l in lines if "الى:" in l), "")
        subject = next((l.split("موضوع:")[-1].strip() for l in lines if "موضوع:" in l), "رسالة من Hermes")
        body = next((l.split("رسالة:")[-1].strip() for l in lines if "رسالة:" in l), txt)
        if to:
            result = send_email(to, subject, body)
            if result == True:
                await update.message.reply_text(f"✅ تم ارسال الايميل الى {to}")
            else:
                await update.message.reply_text(f"❌ فشل الارسال: {result}")
            return

    # حفظ مهمة
    if txt.startswith("مهمة:") or txt.startswith("اضف مهمة"):
        task_text = txt.replace("مهمة:","").replace("اضف مهمة","").strip()
        tasks = load_tasks()
        tasks.append({"task": task_text, "done": False})
        save_tasks(tasks)
        await update.message.reply_text(f"✅ تم حفظ المهمة: {task_text}")
        return

    # بحث
    sr = ""
    if any(k in txt for k in ["سعر","اخبار","اليوم","كيف","اين","متى","ابحث"]):
        sr = search(txt)

    content = txt + (f"\n[بحث]:\n{sr}" if sr else "")
    history.append({"role":"user","content":content})
    if len(history) > 21: history[1:] = history[-20:]

    r = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=history,
        max_tokens=800
    )
    reply = r.choices[0].message.content
    history.append({"role":"assistant","content":reply})
    await update.message.reply_text(reply)


async def handle_photo(update, context):
    global history
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text("📸 جاري تحليل الصورة...")
    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        file_path = f"/tmp/{photo.file_id}.jpg"
        await file.download_to_drive(file_path)
        import base64
        with open(file_path, "rb") as f:
            img_data = base64.b64encode(f.read()).decode()
        caption = update.message.caption or "حلل هذه الصورة بالتفصيل بالعربية"
        response = client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            messages=[{"role":"user","content":[{"type":"text","text":caption},{"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{img_data}"}}]}],
            max_tokens=800
        )
        reply = response.choices[0].message.content
        history.append({"role":"user","content":f"[المستخدم ارسل صورة] {caption}"})
        history.append({"role":"assistant","content":reply})
        if len(history) > 21: history[1:] = history[-20:]
        await update.message.reply_text("🔍 " + reply)
        import os as oss
        oss.remove(file_path)
    except Exception as e:
        await update.message.reply_text(f"خطأ: {str(e)}")


import subprocess

async def handle_voice(update, context):
    global history
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text('🎙️ جاري الاستماع...')
    try:
        file = await context.bot.get_file(update.message.voice.file_id)
        audio_path = f'/tmp/{update.message.voice.file_id}.ogg'
        await file.download_to_drive(audio_path)
        with open(audio_path, 'rb') as f:
            transcription = client.audio.transcriptions.create(
                model='whisper-large-v3',
                file=f,
                language='ar'
            )
        text = transcription.text
        await update.message.reply_text(f'🗣️ فهمت: {text}')
        sr = search(text) if any(k in text for k in ['سعر','اخبار','اليوم','كيف','اين','متى']) else ''
        content = text + (('\n[بحث]:\n' + sr) if sr else '')
        history.append({'role':'user','content':content})
        if len(history) > 21: history[1:] = history[-20:]
        r = client.chat.completions.create(model='llama-3.3-70b-versatile', messages=history, max_tokens=500)
        reply = r.choices[0].message.content
        history.append({'role':'assistant','content':reply})
        from gtts import gTTS
        tts = gTTS(text=reply, lang='ar')
        voice_out = f'/tmp/reply_{update.message.voice.file_id}.mp3'
        tts.save(voice_out)
        await update.message.reply_text(reply)
        with open(voice_out, 'rb') as v:
            await context.bot.send_voice(chat_id=update.effective_chat.id, voice=v)
        import os as oss
        oss.remove(audio_path)
        oss.remove(voice_out)
    except Exception as e:
        await update.message.reply_text(f'خطأ: {str(e)}')


async def handle_voice(update, context):
    global history
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text("🎙️ جاري الاستماع...")
    try:
        file = await context.bot.get_file(update.message.voice.file_id)
        audio_path = f"/tmp/{update.message.voice.file_id}.ogg"
        await file.download_to_drive(audio_path)
        with open(audio_path, "rb") as f:
            transcription = client.audio.transcriptions.create(
                model="whisper-large-v3",
                file=f,
                language="ar"
            )
        text = transcription.text
        await update.message.reply_text(f"🗣️ فهمت: {text}")
        history.append({"role":"user","content":text})
        if len(history) > 21: history[1:] = history[-20:]
        r = client.chat.completions.create(model="llama-3.3-70b-versatile", messages=history, max_tokens=500)
        reply = r.choices[0].message.content
        history.append({"role":"assistant","content":reply})
        from gtts import gTTS
        import os as oss
        tts = gTTS(text=reply, lang="ar")
        voice_out = f"/tmp/reply_{update.message.voice.file_id}.mp3"
        tts.save(voice_out)
        await update.message.reply_text(reply)
        with open(voice_out, "rb") as v:
            await context.bot.send_voice(chat_id=update.effective_chat.id, voice=v)
        oss.remove(audio_path)
        oss.remove(voice_out)
    except Exception as e:
        await update.message.reply_text(f"خطأ: {str(e)}")

app = ApplicationBuilder().token(os.getenv("TELEGRAM_TOKEN")).build()
app.add_handler(CommandHandler("tasks", tasks_cmd))
app.add_handler(CommandHandler("done", done_cmd))
app.add_handler(CommandHandler("clear", clear_cmd))
app.add_handler(MessageHandler(filters.VOICE, handle_voice))
app.add_handler(MessageHandler(filters.VOICE, handle_voice))
app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
app.add_handler(MessageHandler(filters.TEXT, msg))
print("Hermes Agent شغال...")
app.run_polling()

async def handle_photo(update, context):
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text("جاري تحليل الصورة...")
    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        file_path = f"/tmp/{photo.file_id}.jpg"
        await file.download_to_drive(file_path)
        import base64
        with open(file_path, "rb") as f:
            img_data = base64.b64encode(f.read()).decode()
        caption = update.message.caption or "حلل هذه الصورة بالتفصيل بالعربية"
        response = client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            messages=[{"role":"user","content":[{"type":"text","text":caption},{"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{img_data}"}}]}],
            max_tokens=800
        )
        await update.message.reply_text("🔍 " + response.choices[0].message.content)
        os.remove(file_path)
    except Exception as e:
        await update.message.reply_text(f"خطأ: {str(e)}")
