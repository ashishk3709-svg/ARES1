import asyncio, html, logging, os, random, re, secrets, string, tempfile
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from telegram import Update, InputFile, ChatPermissions
from telegram.constants import ChatType
from telegram.ext import (
    Application, CommandHandler, MessageHandler, ChatMemberHandler,
    ContextTypes, filters
)

from ares.config import TOKEN, BOT_NAME, MAX_DOWNLOAD_MB, GEMINI_API_KEY, GEMINI_MODEL
from ares import db
from ares import upgrade_db as udb
from ares.qs import render as render_qs

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
log=logging.getLogger("ARES")
AFK_CACHE={}
LAST_MESSAGES={}

TRUTHS=["What is one skill you wish you had?","What is the funniest thing that happened at school?","What is one goal you are working toward?","What song is stuck in your head?"]
DARES=["Speak like a news reporter for the next two minutes.","Share a harmless fun fact about yourself.","Give someone in the group a genuine compliment.","Describe your day using only three emojis."]
JOKES=["Why did the computer go to therapy? It had too many bytes of emotional baggage.","Why was the maths book sad? It had too many problems.","I told my phone I needed space. It deleted my photos."]
QUOTES=["Small steps every day add up to big change.","Discipline beats motivation when motivation takes a day off.","Stay curious. Keep building."]
ROASTS=["Your Wi-Fi has more connection than your attention span.","You bring loading-screen energy to every conversation.","Even autocorrect gives up and says ‘good luck’."]
COMPLIMENTS=["You make the group more fun.","Your effort deserves credit.","You have a good way of making people feel included."]

def group_only(update):
    return bool(update.effective_chat and update.effective_chat.type in (ChatType.GROUP,ChatType.SUPERGROUP))

async def is_admin(update, context):
    if not group_only(update): return False
    member=await context.bot.get_chat_member(update.effective_chat.id,update.effective_user.id)
    return member.status in ("administrator","creator")

async def require_admin(update,context):
    if not await is_admin(update,context):
        await update.effective_message.reply_text("This command is for group admins.")
        return False
    return True

def target_user(update):
    m=update.effective_message
    return m.reply_to_message.from_user if m and m.reply_to_message and m.reply_to_message.from_user else None

async def check_target_authority(update, context, target):
    actor = update.effective_user
    chat_id = update.effective_chat.id
    if not target:
        return False
    if target.id == actor.id:
        await update.effective_message.reply_text("You cannot use moderation commands on yourself.")
        return False
    if target.id == context.bot.id:
        await update.effective_message.reply_text("I cannot moderate myself.")
        return False
    try:
        actor_member = await context.bot.get_chat_member(chat_id, actor.id)
        target_member = await context.bot.get_chat_member(chat_id, target.id)
        actor_status = actor_member.status
        target_status = target_member.status
        if target_status == "creator":
            await update.effective_message.reply_text("The group owner cannot be moderated by this command.")
            return False
        if target_status == "administrator" and actor_status != "creator":
            await update.effective_message.reply_text("Only the group owner can moderate another admin.")
            return False
        if actor_status not in ("creator", "administrator"):
            await update.effective_message.reply_text("You do not have permission to moderate this member.")
            return False
        return True
    except Exception:
        await update.effective_message.reply_text("Could not verify member ranks. No action was taken.")
        return False

def parse_duration(s):
    m=re.fullmatch(r"(\d+)([mhd])",s.lower())
    if not m: return None
    n=int(m.group(1)); unit=m.group(2)
    return timedelta(minutes=n) if unit=="m" else timedelta(hours=n) if unit=="h" else timedelta(days=n)

async def start(update:Update,context:ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(f"⚡ {BOT_NAME} is online.\nUse /help to explore commands.")

async def help_cmd(update,context):
    await update.effective_message.reply_text(
"""⚔️ ARES COMMAND CENTER

CORE
/start /help /ping /id /info /stats /admins

MODERATION (reply to a member)
/ban /unban /kick /mute 10m /unmute /promote /demote
/pin /unpin /purge /warn /warnings /lock /unlock /report

AUTOMATION
/welcome_on /welcome_off /goodbye_on /goodbye_off
/antilink_on /antilink_off /setrules text /rules
/filter word | response /filters /delfilter word
/note name | text /get name /delnote name /afk reason

FUN
/love /ship /slap /hug /kiss /roast /compliment
/truth /dare /8ball question /roll /coin /joke /quote /meme

TOOLS
/qr text /translate text | language /wiki topic /weather city
/sticker (reply to photo) /toimg (reply to sticker) /qs
/dl public_url

Admin actions need Telegram permissions. Use /help in a group for command syntax."""
    )

async def ping(update,context):
    await update.effective_message.reply_text("⚡ ARES is online.")

async def id_cmd(update,context):
    m=update.effective_message
    target=target_user(update)
    if target: await m.reply_text(f"User ID: `{target.id}`\nChat ID: `{m.chat_id}`",parse_mode="Markdown")
    else: await m.reply_text(f"Your ID: `{update.effective_user.id}`\nChat ID: `{m.chat_id}`",parse_mode="Markdown")

async def info(update,context):
    m=update.effective_message; u=target_user(update) or update.effective_user
    await m.reply_text(f"Name: {u.full_name}\nID: `{u.id}`\nUsername: @{u.username}" if u.username else f"Name: {u.full_name}\nID: `{u.id}`",parse_mode="Markdown")

async def stats(update,context):
    s=db.get_stats(update.effective_chat.id)
    await update.effective_message.reply_text(f"📊 Group stats\nMessages tracked: {s['messages']}\nMembers joined: {s['joins']}\nMembers left: {s['leaves']}")

async def admins(update,context):
    admins=await context.bot.get_chat_administrators(update.effective_chat.id)
    names=[f"• {a.user.full_name}" for a in admins]
    await update.effective_message.reply_text("👑 Group admins\n"+"\n".join(names))

async def moderation(update,context):
    cmd=update.effective_message.text.split()[0].split("@")[0][1:]
    m=update.effective_message
    if not await require_admin(update,context): return
    target=target_user(update)
    if cmd=="unban":
        if not context.args: return await m.reply_text("Usage: /unban USER_ID")
        try: await context.bot.unban_chat_member(m.chat_id,int(context.args[0]),only_if_banned=True); await m.reply_text("User unbanned.")
        except Exception as e: await m.reply_text(f"Could not unban: {e}")
        return
    if cmd in ("pin","unpin","purge") and m.reply_to_message:
        try:
            if cmd=="pin": await context.bot.pin_chat_message(m.chat_id,m.reply_to_message.message_id); await m.reply_text("📌 Pinned.")
            elif cmd=="unpin": await context.bot.unpin_chat_message(m.chat_id,m.reply_to_message.message_id); await m.reply_text("Unpinned.")
            else:
                ids=list(range(m.reply_to_message.message_id,m.message_id+1))
                for mid in ids[-100:]:
                    try: await context.bot.delete_message(m.chat_id,mid)
                    except Exception: pass
        except Exception as e: await m.reply_text(f"Action failed: {e}")
        return
    if cmd=="lock":
        chat=await context.bot.get_chat(m.chat_id)
        import json
        perms=chat.permissions
        saved={k:getattr(perms,k,None) for k in ("can_send_messages","can_send_audios","can_send_documents","can_send_photos","can_send_videos","can_send_video_notes","can_send_voice_notes","can_send_polls","can_send_other_messages","can_add_web_page_previews","can_invite_users","can_pin_messages","can_change_info")}
        db.set_setting(m.chat_id,"lock_permissions",json.dumps(saved))
        await context.bot.set_chat_permissions(m.chat_id,ChatPermissions(can_send_messages=False,can_send_audios=False,can_send_documents=False,can_send_photos=False,can_send_videos=False,can_send_video_notes=False,can_send_voice_notes=False,can_send_polls=False,can_send_other_messages=False,can_add_web_page_previews=False))
        return await m.reply_text("🔒 Group locked. Members cannot send messages; admins are unaffected.")
    if cmd=="unlock":
        import json
        raw=db.get_setting(m.chat_id,"lock_permissions","")
        if raw:
            try: perms=ChatPermissions(**json.loads(raw))
            except Exception: perms=ChatPermissions(can_send_messages=True)
        else: perms=ChatPermissions(can_send_messages=True)
        await context.bot.set_chat_permissions(m.chat_id,perms)
        return await m.reply_text("🔓 Group permissions restored. If the group had custom defaults before ARES lock, they were restored from the saved snapshot.")
    if cmd=="report":
        if not m.reply_to_message: return await m.reply_text("Reply to a message with /report.")
        admins=await context.bot.get_chat_administrators(m.chat_id)
        for a in admins:
            if not a.user.is_bot:
                try: await context.bot.send_message(a.user.id,f"🚩 Report in {m.chat.title}\nReported message: {m.reply_to_message.text or '[non-text message]'}")
                except Exception: pass
        return await m.reply_text("Report sent to reachable admins.")
    if not target: return await m.reply_text("Reply to the member's message first.")
    if cmd in ("ban", "kick", "mute", "unmute", "promote", "demote"):
        if not await check_target_authority(update, context, target): return
    try:
        if cmd=="ban": await context.bot.ban_chat_member(m.chat_id,target.id)
        elif cmd=="kick":
            await context.bot.ban_chat_member(m.chat_id,target.id); await context.bot.unban_chat_member(m.chat_id,target.id,only_if_banned=True)
        
        elif cmd=="mute":
            duration=parse_duration(context.args[0]) if context.args else timedelta(hours=1)
            if not duration: return await m.reply_text("Use /mute 10m, /mute 2h or /mute 1d.")
            until=datetime.now().astimezone()+duration
            await context.bot.restrict_chat_member(m.chat_id,target.id,ChatPermissions(can_send_messages=False,can_send_audios=False,can_send_documents=False,can_send_photos=False,can_send_videos=False,can_send_video_notes=False,can_send_voice_notes=False,can_send_polls=False,can_send_other_messages=False,can_add_web_page_previews=False),until_date=until)
        elif cmd=="unmute": await context.bot.restrict_chat_member(m.chat_id,target.id,ChatPermissions(can_send_messages=True,can_send_audios=True,can_send_documents=True,can_send_photos=True,can_send_videos=True,can_send_video_notes=True,can_send_voice_notes=True,can_send_polls=True,can_send_other_messages=True,can_add_web_page_previews=True))
        elif cmd=="promote": await context.bot.promote_chat_member(m.chat_id,target.id,can_delete_messages=True,can_restrict_members=True,can_invite_users=True,can_pin_messages=True)
        elif cmd=="demote": await context.bot.promote_chat_member(m.chat_id,target.id,can_manage_chat=False,can_delete_messages=False,can_manage_video_chats=False,can_restrict_members=False,can_promote_members=False,can_change_info=False,can_invite_users=False,can_pin_messages=False,can_post_messages=False,can_edit_messages=False)
        await m.reply_text(f"✅ {cmd.title()} action completed for {target.full_name}.")
    except Exception as e: await m.reply_text(f"Action failed. Check ARES admin permissions. ({type(e).__name__})")

async def warn(update,context):
    if not await require_admin(update,context): return
    target=target_user(update)
    if not target: return await update.effective_message.reply_text("Reply to a member with /warn.")
    if target.id == update.effective_user.id:
        return await update.effective_message.reply_text("You cannot warn yourself.")
    if not await check_target_authority(update, context, target): return
    n=db.add_warning(update.effective_chat.id,target.id)
    if n in (1,2,4):
        return await update.effective_message.reply_text(f"⚠️ {target.full_name}: warning {n}/5.")
    if n == 3:
        try:
            await context.bot.restrict_chat_member(update.effective_chat.id,target.id,ChatPermissions(can_send_messages=False),until_date=datetime.now().astimezone()+timedelta(hours=1))
            return await update.effective_message.reply_text(f"🔇 {target.full_name}: warning 3/5. Muted for 1 hour.")
        except Exception as e:
            return await update.effective_message.reply_text(f"Warning 3/5 recorded, but mute failed: {type(e).__name__}.")
    if n >= 5:
        try:
            await context.bot.ban_chat_member(update.effective_chat.id,target.id)
            return await update.effective_message.reply_text(f"⛔ {target.full_name}: warning 5/5. Banned.")
        except Exception as e:
            return await update.effective_message.reply_text(f"Warning 5/5 recorded, but ban failed: {type(e).__name__}.")

async def warnings(update,context):
    if not await require_admin(update,context): return
    target=target_user(update) or update.effective_user
    await update.effective_message.reply_text(f"Warnings: {db.warning_count(update.effective_chat.id,target.id)}/5")


async def welcome_toggle(update,context):
    if not await require_admin(update,context): return
    key=update.effective_message.text.split()[0][1:]
    db.set_setting(update.effective_chat.id,"welcome","1" if key=="welcome_on" else "0")
    await update.effective_message.reply_text(f"Welcome messages {'enabled' if key=='welcome_on' else 'disabled'}.")

async def goodbye_toggle(update,context):
    if not await require_admin(update,context): return
    key=update.effective_message.text.split()[0][1:]
    db.set_setting(update.effective_chat.id,"goodbye","1" if key=="goodbye_on" else "0")
    await update.effective_message.reply_text(f"Goodbye messages {'enabled' if key=='goodbye_on' else 'disabled'}.")

async def antilink_toggle(update,context):
    if not await require_admin(update,context): return
    key=update.effective_message.text.split()[0][1:]
    db.set_setting(update.effective_chat.id,"antilink","1" if key=="antilink_on" else "0")
    await update.effective_message.reply_text(f"Anti-link {'enabled' if key=='antilink_on' else 'disabled'}.")

async def setrules(update,context):
    if not await require_admin(update,context): return
    body=" ".join(context.args)
    if not body: return await update.effective_message.reply_text("Usage: /setrules Your group rules")
    db.set_setting(update.effective_chat.id,"rules",body)
    await update.effective_message.reply_text("Rules saved.")

async def rules(update,context):
    await update.effective_message.reply_text(db.get_setting(update.effective_chat.id,"rules","No rules have been set."))

async def filter_admin(update,context):
    if not await require_admin(update,context): return
    m=update.effective_message
    if not m.reply_to_message:
        return await m.reply_text("Reply to the original text/photo/sticker/GIF/video/document with /filter keyword.")
    key=" ".join(context.args).strip().lower()
    if not key: return await m.reply_text("Usage: reply to a message with /filter keyword")
    src=m.reply_to_message
    kind="text" if src.text else "photo" if src.photo else "sticker" if src.sticker else "animation" if src.animation else "video" if src.video else "document" if src.document else "voice" if src.voice else "audio" if src.audio else "caption" if src.caption else "other"
    udb.save_media_filter(m.chat_id,key,src.chat_id,src.message_id,kind,update.effective_user.id)
    await m.reply_text(f"Saved media filter '{key}' ({kind}). Send the exact keyword to trigger it.")

async def filters_list(update,context):
    rows=udb.list_media_filters(update.effective_chat.id)
    await update.effective_message.reply_text("Media filters:\n"+("\n".join(f"• {r['keyword']} — {r['media_type']}" for r in rows) if rows else "none"))

async def delfilter(update,context):
    if not await require_admin(update,context): return
    if not context.args: return await update.effective_message.reply_text("Usage: /delfilter keyword")
    key=" ".join(context.args).lower(); udb.delete_media_filter(update.effective_chat.id,key); db.del_filter(update.effective_chat.id,key); await update.effective_message.reply_text("Filter removed.")

async def note_admin(update,context):
    if not await require_admin(update,context): return
    raw=" ".join(context.args)
    if "|" not in raw: return await update.effective_message.reply_text("Usage: /note name | text")
    k,v=raw.split("|",1); db.put_note(update.effective_chat.id,k.strip(),v.strip()); await update.effective_message.reply_text("Note saved.")

async def get_note(update,context):
    if not context.args: return await update.effective_message.reply_text("Usage: /get name")
    v=db.get_note(update.effective_chat.id," ".join(context.args))
    await update.effective_message.reply_text(v or "Note not found.")

async def delnote(update,context):
    if not await require_admin(update,context): return
    if not context.args: return await update.effective_message.reply_text("Usage: /delnote name")
    db.del_note(update.effective_chat.id," ".join(context.args)); await update.effective_message.reply_text("Note deleted.")

async def afk(update,context):
    reason=" ".join(context.args) or "AFK"
    db.set_afk(update.effective_chat.id,update.effective_user.id,reason)
    await update.effective_message.reply_text(f"💤 {update.effective_user.first_name} is AFK: {reason}")

async def fun(update,context):
    cmd=update.effective_message.text.split()[0].split("@")[0][1:]
    m=update.effective_message; target=target_user(update)
    if cmd=="love":
        if not target: return await m.reply_text("Reply to someone with /love.")
        score=secrets.randbelow(101); await m.reply_text(f"💗 Compatibility meter: {score}%")
    elif cmd=="ship":
        if not target: return await m.reply_text("Reply to someone with /ship.")
        await m.reply_text(f"🚢 {update.effective_user.first_name} × {target.first_name}: fictional group ship!")
    elif cmd in ("slap","hug","kiss","poke","pat","wave","cuddle","highfive","bonk","dance","cry","laugh","smile"):
        if not target: return await m.reply_text(f"Reply to someone with /{cmd}.")
        phrase={"slap":"a cartoon slapstick bonk","hug":"a friendly virtual hug","kiss":"a friendly cheek-kiss","poke":"a playful poke","pat":"a friendly pat","wave":"a wave","cuddle":"a cozy virtual cuddle","highfive":"a high-five","bonk":"a cartoon bonk","dance":"a dance","cry":"a dramatic pretend cry","laugh":"a laugh","smile":"a smile"}[cmd]
        await m.reply_text(f"{update.effective_user.first_name} sends {target.first_name} {phrase} ✨")
        custom=udb.get_media(m.chat_id,"action:"+cmd)
        if custom:
            if custom['media_type']=="photo": await context.bot.send_photo(m.chat_id,custom['file_id'])
            else: await context.bot.send_animation(m.chat_id,custom['file_id'])
    elif cmd=="roast": await m.reply_text(random.choice(ROASTS))
    elif cmd=="compliment": await m.reply_text(random.choice(COMPLIMENTS))
    elif cmd=="truth": await m.reply_text("🟣 Truth: "+random.choice(TRUTHS))
    elif cmd=="dare": await m.reply_text("🟠 Dare: "+random.choice(DARES))
    elif cmd=="8ball": await m.reply_text(random.choice(["Yes.","No.","Maybe.","Ask again later.","The outlook is good.","Not enough information."]))
    elif cmd=="roll": await m.reply_text(f"🎲 {random.randint(1,6)}")
    elif cmd=="coin": await m.reply_text(random.choice(["🪙 Heads","🪙 Tails"]))
    elif cmd=="joke": await m.reply_text(random.choice(JOKES))
    elif cmd=="quote": await m.reply_text("💬 "+random.choice(QUOTES))
    elif cmd=="meme": await m.reply_text("Meme command: reply to a public image and use /sticker, or share a meme image in the group.")

async def qr_cmd(update,context):
    text=" ".join(context.args)
    if not text: return await update.effective_message.reply_text("Usage: /qr text")
    try:
        import qrcode
        img=qrcode.make(text); b=io_bytes(img)
        await update.effective_message.reply_photo(InputFile(b,filename="ares_qr.png"))
    except Exception as e: await update.effective_message.reply_text(f"QR failed: {type(e).__name__}")

def io_bytes(img):
    import io
    b=io.BytesIO(); img.save(b,format="PNG"); b.seek(0); return b

async def translate(update,context):
    raw=" ".join(context.args)
    if "|" not in raw: return await update.effective_message.reply_text("Usage: /translate text | language (needs internet)")
    text,lang=raw.rsplit("|",1)
    await update.effective_message.reply_text("Translation provider is not configured in this offline-safe MVP. Use a connected translation API to enable this command.")

async def wiki(update,context):
    topic=" ".join(context.args)
    if not topic: return await update.effective_message.reply_text("Usage: /wiki topic")
    try:
        import urllib.parse, urllib.request, json
        url="https://en.wikipedia.org/api/rest_v1/page/summary/"+urllib.parse.quote(topic)
        req=urllib.request.Request(url,headers={"User-Agent":"ARESBot/1.0"})
        with urllib.request.urlopen(req,timeout=8) as res: data=json.loads(res.read().decode())
        await update.effective_message.reply_text(data.get("extract","No summary found.")[:3500])
    except Exception: await update.effective_message.reply_text("Could not fetch a summary right now.")

async def weather(update,context):
    city=" ".join(context.args)
    if not city: return await update.effective_message.reply_text("Usage: /weather city")
    try:
        import urllib.parse, urllib.request, json
        q=urllib.parse.urlencode({"name":city,"count":1,"language":"en","format":"json"})
        req=urllib.request.Request("https://geocoding-api.open-meteo.com/v1/search?"+q,headers={"User-Agent":"ARESBot/1.0"})
        with urllib.request.urlopen(req,timeout=8) as r: loc=json.loads(r.read().decode())
        if not loc.get("results"): return await update.effective_message.reply_text("City not found.")
        place=loc["results"][0]
        q=urllib.parse.urlencode({"latitude":place["latitude"],"longitude":place["longitude"],"current":"temperature_2m,relative_humidity_2m,wind_speed_10m"})
        with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?"+q,timeout=8) as r: w=json.loads(r.read().decode())["current"]
        await update.effective_message.reply_text(f"🌤 {place['name']}: {w['temperature_2m']}°C\nHumidity: {w['relative_humidity_2m']}%\nWind: {w['wind_speed_10m']} km/h")
    except Exception: await update.effective_message.reply_text("Weather lookup failed. Check internet.")

async def sticker(update,context):
    m=update.effective_message
    src=m.reply_to_message
    if not src or not src.photo: return await m.reply_text("Reply to a photo with /sticker.")
    f=await src.photo[-1].get_file(); data=await f.download_as_bytearray()
    from PIL import Image
    import io
    im=Image.open(io.BytesIO(data)).convert("RGBA"); im.thumbnail((512,512))
    out=io.BytesIO(); im.save(out,format="WEBP"); out.seek(0)
    await m.reply_sticker(InputFile(out,filename="ares.webp"))

async def toimg(update,context):
    m=update.effective_message; src=m.reply_to_message
    if not src or not src.sticker: return await m.reply_text("Reply to a sticker with /toimg.")
    f=await src.sticker.get_file(); data=await f.download_as_bytearray()
    await m.reply_document(InputFile(bytes(data),filename="sticker.webp"))

async def qs(update,context):
    m=update.effective_message; original=m.reply_to_message
    quote=getattr(m,"quote",None)
    if quote and getattr(quote,"text",None):
        text=quote.text; entities=quote.entities or []
        sender=original.from_user.full_name if original and original.from_user else "Quoted message"
        date=original.date if original else m.date
    elif original:
        text=original.text or original.caption
        entities=(original.entities if original.text else original.caption_entities) or []
        sender=original.from_user.full_name if original.from_user else (original.sender_chat.title if original.sender_chat else "Unknown")
        date=original.date
    else:
        text=" ".join(context.args); entities=[]; sender=update.effective_user.full_name; date=m.date
    if text is None or text=="": return await m.reply_text("Reply to a text/caption or use /qs your text.")
    try:
        avatar_bytes=None
        source_user=original.from_user if original and original.from_user else (update.effective_user if not original else None)
        if source_user:
            try:
                photos=await context.bot.get_user_profile_photos(source_user.id,limit=1)
                if photos.total_count and photos.photos:
                    photo=photos.photos[0][-1]
                    tgfile=await context.bot.get_file(photo.file_id)
                    avatar_bytes=bytes(await tgfile.download_as_bytearray())
            except Exception:
                avatar_bytes=None
        for i,b in enumerate(render_qs(sender,text,date.astimezone().strftime("%I:%M %p"),entities,avatar_bytes=avatar_bytes),1):
            await m.reply_sticker(InputFile(b,filename=f"ares_qs_{i}.webp"))
    except Exception as e:
        log.exception("QS render failed"); await m.reply_text(f"QS failed: {type(e).__name__}")


async def ask(update, context):
    import json
    import urllib.request
    import urllib.error

    m = update.effective_message
    question = " ".join(context.args).strip()
    replied = m.reply_to_message
    context_text = ""
    if replied:
        context_text = (replied.text or replied.caption or "").strip()

    if not question and not context_text:
        return await m.reply_text("Usage: /ask your question — or reply to a message with /ask")
    if not GEMINI_API_KEY:
        return await m.reply_text("Gemini API key is missing from .env.")

    prompt = (
        "Answer clearly and accurately. If unsure, say so.\n"
        f"Message context: {context_text[:3000]}\n"
        f"Question: {question or 'Explain the message.'}"
    )
    status = await m.reply_text("✨ Gemini is thinking...")

    def generate():
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
        data = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 900}
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=90) as response:
            result = json.loads(response.read().decode())
        return "".join(
            part.get("text", "")
            for part in result["candidates"][0]["content"]["parts"]
        ).strip()

    try:
        answer = await asyncio.to_thread(generate)
        await status.edit_text(answer[:3900] if answer else "Gemini returned an empty answer.")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:1200]
        await status.edit_text(f"Gemini HTTP error {e.code}: {detail}")
    except TimeoutError:
        await status.edit_text("Gemini timed out after 90 seconds. Check FadeHost network access.")
    except Exception as e:
        await status.edit_text(f"Gemini error: {type(e).__name__}: {str(e)[:500]}")


async def dl(update,context):
    if not context.args: return await update.effective_message.reply_text("Usage: /dl public_url")
    url=context.args[0]
    parsed=urlparse(url)
    if parsed.scheme!="https" or not parsed.netloc: return await update.effective_message.reply_text("Only valid HTTPS public links are accepted.")
    await update.effective_message.reply_text("⏳ Checking public link…")
    try:
        import yt_dlp
        with tempfile.TemporaryDirectory() as td:
            opts={"outtmpl":td+"/%(title).80s.%(ext)s","format":"best[filesize<="+str(MAX_DOWNLOAD_MB*1024*1024)+"]/best","max_filesize":MAX_DOWNLOAD_MB*1024*1024,"noplaylist":True,"quiet":True,"no_warnings":True}
            with yt_dlp.YoutubeDL(opts) as y: y.download([url])
            paths=list(Path(td).glob("*"))
            if not paths: return await update.effective_message.reply_text("No downloadable file found or source blocks access.")
            p=paths[0]
            if p.stat().st_size>MAX_DOWNLOAD_MB*1024*1024: return await update.effective_message.reply_text("File exceeds configured size limit.")
            with p.open("rb") as f: await update.effective_message.reply_document(InputFile(f,filename=p.name),read_timeout=60,write_timeout=60)
    except Exception as e: await update.effective_message.reply_text(f"Download unavailable: {type(e).__name__}. No private/DRM bypass is supported.")

async def welcome(update,context):
    chat=update.effective_chat
    for u in update.effective_message.new_chat_members:
        db.add_member_event(chat.id,"joins")
        if db.get_setting(chat.id,"welcome","1")=="1":
            custom=udb.get_media(chat.id,"welcome")
            if custom:
                if custom['media_type']=="photo": await context.bot.send_photo(chat.id,custom['file_id'],caption=f"👋 Welcome {u.full_name} to {chat.title}!")
                else: await context.bot.send_animation(chat.id,custom['file_id'],caption=f"👋 Welcome {u.full_name} to {chat.title}!")
            else: await update.effective_message.reply_text(f"👋 Welcome {u.full_name} to {chat.title}!")

async def goodbye(update,context):
    chat=update.effective_chat
    for u in update.effective_message.left_chat_member and [update.effective_message.left_chat_member] or []:
        db.add_member_event(chat.id,"leaves")
        if db.get_setting(chat.id,"goodbye","0")=="1":
            custom=udb.get_media(chat.id,"goodbye")
            if custom:
                if custom['media_type']=="photo": await context.bot.send_photo(chat.id,custom['file_id'],caption=f"👋 {u.full_name} left the group.")
                else: await context.bot.send_animation(chat.id,custom['file_id'],caption=f"👋 {u.full_name} left the group.")
            else: await update.effective_message.reply_text(f"👋 {u.full_name} left the group.")

async def track(update,context):
    m=update.effective_message
    if not m or not m.from_user or m.from_user.is_bot or not group_only(update): return
    db.add_message(m.chat_id,m.from_user.id,m.from_user.full_name)
    udb.remember_name(m.chat_id,m.from_user.id,m.from_user.full_name)
    afk=db.get_afk(m.chat_id,m.from_user.id)
    if afk:
        db.clear_afk(m.chat_id,m.from_user.id)
        await m.reply_text(f"Welcome back, {m.from_user.first_name}. AFK status cleared.")
    if db.get_setting(m.chat_id,"antilink","0")=="1" and re.search(r"https?://|t\.me/",m.text or "") and not await is_admin(update,context):
        try: await m.delete()
        except Exception: pass
        return
    text=(m.text or "").strip().lower()
    if text:
        media_row=udb.get_media_filter(m.chat_id,text)
        if media_row:
            try: await context.bot.copy_message(chat_id=m.chat_id,from_chat_id=media_row['source_chat'],message_id=media_row['message_id'])
            except Exception: log.exception("media filter copy failed")
            return
        for row in db.list_filters(m.chat_id):
            response=db.get_filter(m.chat_id,row["keyword"])
            if row["keyword"] in text:
                await m.reply_text(response); break
        if text.startswith("/"): return
        for entity in m.entities or []:
            if entity.type=="mention": pass

async def member_update(update,context):
    old=update.chat_member.old_chat_member; new=update.chat_member.new_chat_member
    chat=update.effective_chat
    if old.status in ("left","kicked") and new.status in ("member","administrator"):
        db.add_member_event(chat.id,"joins")
    elif old.status in ("member","administrator") and new.status in ("left","kicked"):
        db.add_member_event(chat.id,"leaves")

async def tr_cmd(update,context):
    m=update.effective_message
    text=" ".join(context.args).strip()
    if not text and m.reply_to_message: text=m.reply_to_message.text or m.reply_to_message.caption or ""
    if not text: return await m.reply_text("Reply to a message with /tr, or use /tr your text.")
    try:
        import httpx
        async with httpx.AsyncClient(timeout=12) as client:
            r=await client.get("https://api.mymemory.translated.net/get",params={"q":text[:4500],"langpair":"auto|en"})
            r.raise_for_status(); data=r.json(); result=data.get("responseData",{}).get("translatedText")
        if not result: raise ValueError("empty translation")
        await m.reply_text("🇬🇧 "+result[:4000])
    except Exception: await m.reply_text("Translation is temporarily unavailable. Please try again later.")

async def rep_cmd(update,context):
    m=update.effective_message; target=target_user(update)
    if target:
        if target.id==update.effective_user.id: return await m.reply_text("You cannot give yourself reputation.")
        score=udb.rep(m.chat_id,target.id,target.full_name,1)
        await m.reply_text(f"⭐ {target.full_name} now has {score} reputation point(s).")
    else:
        score=udb.rep(m.chat_id,update.effective_user.id,update.effective_user.full_name,0)
        await m.reply_text(f"⭐ Your reputation: {score}")

async def leaderboard(update,context):
    rows=udb.leaderboard(update.effective_chat.id,10)
    if not rows: return await update.effective_message.reply_text("No reputation scores yet.")
    await update.effective_message.reply_text("🏆 Reputation leaderboard\n"+"\n".join(f"{i}. {r['name']} — {r['score']} ⭐" for i,r in enumerate(rows,1)))

async def filter_meta(update,context):
    key=" ".join(context.args).lower()
    row=udb.get_media_filter(update.effective_chat.id,key) if key else None
    if not row: return await update.effective_message.reply_text("Usage: /filterinfo keyword — keyword not found.")
    await update.effective_message.reply_text(f"Filter: {key}\nType: {row['media_type']}\nCreated: {row['created_at']}\nCreator ID: {row['creator_id']}")

async def media_config(update,context):
    if not await require_admin(update,context): return
    m=update.effective_message; cmd=m.text.split()[0].split('@')[0][1:]
    if cmd=="media_settings":
        rows=udb.media_list(m.chat_id)
        return await m.reply_text("Custom media:\n"+("\n".join(f"• {r['key']} ({r['media_type']})" for r in rows) if rows else "No custom media configured."))
    if cmd=="reset_media":
        if not context.args: return await m.reply_text("Usage: /reset_media welcome|goodbye|action_name")
        udb.reset_media(m.chat_id,context.args[0].lower()); return await m.reply_text("Custom media reset.")
    src=m.reply_to_message
    if not src: return await m.reply_text("Reply to a photo/GIF with this command.")
    key="welcome" if cmd=="set_welcome_image" else "goodbye" if cmd=="set_goodbye_image" else "group_photo" if cmd=="set_group_photo" else "action:"+((context.args[0].lower() if context.args else ""))
    if key.startswith("action:") and key=="action:": return await m.reply_text("Usage: /set_action hug (reply to a photo/GIF).")
    if src.photo: file_id=src.photo[-1].file_id; kind="photo"
    elif src.animation: file_id=src.animation.file_id; kind="animation"
    else: return await m.reply_text("Supported media: photo or GIF/animation.")
    if key=="group_photo":
        try:
            f=await context.bot.get_file(file_id); data=await f.download_as_bytearray(); await context.bot.set_chat_photo(m.chat_id,photo=bytes(data)); return await m.reply_text("Group photo updated.")
        except Exception as e: return await m.reply_text(f"Could not update group photo: {type(e).__name__}. Check bot's change-info permission.")
    udb.set_media(m.chat_id,key,file_id,kind); await m.reply_text(f"Saved custom media for {key}.")

async def stop_filter(update,context):
    await delfilter(update,context)

async def translate_dummy(update,context):
    await update.effective_message.reply_text("Translation API is not configured.")

def main():
    if not TOKEN or TOKEN=="PASTE_YOUR_NEW_BOT_TOKEN_HERE":
        raise RuntimeError("Set BOT_TOKEN in .env first.")
    db.init_db()
    udb.init()
    app=Application.builder().token(TOKEN).build()
    for name,fn in [("start",start),("help",help_cmd),("ping",ping),("id",id_cmd),("info",info),("stats",stats),("admins",admins),
      ("ban",moderation),("unban",moderation),("kick",moderation),("mute",moderation),("unmute",moderation),("promote",moderation),("demote",moderation),("pin",moderation),("unpin",moderation),("purge",moderation),("lock",moderation),("unlock",moderation),("report",moderation),
      ("warn",warn),("warnings",warnings),("welcome_on",welcome_toggle),("welcome_off",welcome_toggle),("goodbye_on",goodbye_toggle),("goodbye_off",goodbye_toggle),("antilink_on",antilink_toggle),("antilink_off",antilink_toggle),("setrules",setrules),("rules",rules),
      ("filter",filter_admin),("filters",filters_list),("delfilter",delfilter),("stop",stop_filter),("filterinfo",filter_meta),("tr",tr_cmd),("rep",rep_cmd),("leaderboard",leaderboard), ("set_welcome_image",media_config),("set_goodbye_image",media_config),("set_group_photo",media_config),("set_action",media_config),("media_settings",media_config),("reset_media",media_config),("note",note_admin),("get",get_note),("delnote",delnote),("afk",afk),
      ("love",fun),("ship",fun),("slap",fun),("hug",fun),("kiss",fun),("poke",fun),("pat",fun),("wave",fun),("cuddle",fun),("highfive",fun),("bonk",fun),("dance",fun),("cry",fun),("laugh",fun),("smile",fun),("roast",fun),("compliment",fun),("truth",fun),("dare",fun),("8ball",fun),("roll",fun),("coin",fun),("joke",fun),("quote",fun),("meme",fun),
      ("qr",qr_cmd),("ask",ask),("translate",translate),("wiki",wiki),("weather",weather),("sticker",sticker),("toimg",toimg),("qs",qs),("dl",dl)]:
        app.add_handler(CommandHandler(name,fn))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS,welcome))
    app.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER,goodbye))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND,track),group=1)
    app.add_handler(ChatMemberHandler(member_update,ChatMemberHandler.CHAT_MEMBER))
    log.info("%s is starting…",BOT_NAME)
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__=="__main__":
    main()
