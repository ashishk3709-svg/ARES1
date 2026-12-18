import io, os, unicodedata
from PIL import Image, ImageDraw, ImageFont

FONT_DIRS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets"), "/system/fonts", "/system_ext/fonts", "/data/data/com.termux/files/usr/share/fonts"]
EMOJI_CANDIDATES = ["NotoColorEmoji.ttf", "NotoEmoji-Regular.ttf", "NotoSansSymbols2-Regular.ttf"]
TEXT_CANDIDATES = ["NotoSansMath-Regular.ttf", "NotoSans-Regular.ttf", "NotoSansCJK-Regular.ttc", "NotoSerif-Regular.ttf", "Roboto-Regular.ttf", "DroidSans.ttf"]
BOLD_CANDIDATES = ["NotoSans-Bold.ttf", "Roboto-Bold.ttf"]
ITALIC_CANDIDATES = ["NotoSans-Italic.ttf", "Roboto-Italic.ttf"]

def locate(names):
    for d in FONT_DIRS:
        for n in names:
            p=os.path.join(d,n)
            if os.path.exists(p): return p
    return None

def font(size, kind="regular"):
    names = TEXT_CANDIDATES
    if kind=="bold": names=BOLD_CANDIDATES+TEXT_CANDIDATES
    if kind=="italic": names=ITALIC_CANDIDATES+TEXT_CANDIDATES
    p=locate(names)
    try:
        if p: return ImageFont.truetype(p,size)
    except OSError: pass
    return ImageFont.load_default()

def emoji_font(size=32):
    p=locate(EMOJI_CANDIDATES)
    if p:
        try: return ImageFont.truetype(p,size)
        except OSError: pass
    return font(size)

def emoji_cluster(s):
    return any(ord(c)>0xFFFF or 0x1F000<=ord(c)<=0x1FAFF or 0x2600<=ord(c)<=0x27BF for c in s)

def graphemes(s):
    out=[]; i=0
    while i<len(s):
        t=s[i]; i+=1
        while i<len(s):
            cp=ord(s[i])
            if unicodedata.combining(s[i]) or cp in (0xFE0E,0xFE0F,0x20E3) or 0x1F3FB<=cp<=0x1F3FF:
                t+=s[i]; i+=1
            elif cp==0x200D and i+1<len(s):
                t+=s[i:i+2]; i+=2
            elif 0x1F1E6<=cp<=0x1F1FF and i<len(s) and 0x1F1E6<=ord(s[i])<=0x1F1FF:
                t+=s[i]; i+=1
            else: break
        out.append(t)
    return out

def styles(text, entities):
    marks=[set() for _ in text]
    pos=[0]
    for ch in text: pos.append(pos[-1]+len(ch.encode("utf-16-le"))//2)
    for e in entities or []:
        for i in range(len(text)):
            if pos[i]<e.offset+e.length and pos[i+1]>e.offset: marks[i].add(e.type)
    return marks

def draw_text(draw, xy, text, fnt, fill, emoji=False):
    try: draw.text(xy,text,font=fnt,fill=fill,embedded_color=emoji)
    except (TypeError, OSError): draw.text(xy,text,font=fnt,fill=fill)

def render(name, message, timestamp, entities=None, avatar_bytes=None):
    message=(message or "").strip()
    if not message: raise ValueError("Empty message")
    probe=Image.new("RGBA",(512,512)); pd=ImageDraw.Draw(probe)
    mark=styles(message,entities)
    chunks=[]; cursor=0
    for g in graphemes(message):
        start=cursor; cursor+=len(g)
        active=set()
        for k in range(start,min(cursor,len(mark))): active|=mark[k]
        em=emoji_cluster(g)
        f=emoji_font(30) if em else font(26,"bold" if "bold" in active else "italic" if "italic" in active else "regular")
        try: b=pd.textbbox((0,0),g,font=f,embedded_color=em)
        except (TypeError,OSError): b=pd.textbbox((0,0),g,font=f)
        chunks.append({"t":g,"w":max(12,b[2]-b[0]),"font":f,"emoji":em,"style":active})
    lines=[]; line=[]; w=0
    for item in chunks:
        if item["t"]=="\n": lines.append(line); line=[]; w=0; continue
        if line and w+item["w"]>398: lines.append(line); line=[]; w=0
        line.append(item); w+=item["w"]
    if line or not lines: lines.append(line)
    pages=[lines[i:i+8] for i in range(0,len(lines),8)]
    outputs=[]
    for page in pages:
        height=max(150, min(450, 112+len(page)*39))
        top=(512-height)//2; bottom=top+height
        im=Image.new("RGBA",(512,512),(0,0,0,0)); d=ImageDraw.Draw(im)
        d.rounded_rectangle((24,top+6,488,bottom+6),radius=30,fill=(0,0,0,80))
        d.rounded_rectangle((24,top,488,bottom),radius=30,fill="#102333",outline="#2C4B63",width=3)
        x=54; baseline=top+47
        if avatar_bytes:
            try:
                avatar=Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((42,42))
                mask=Image.new("L",(42,42),0); ImageDraw.Draw(mask).ellipse((0,0,41,41),fill=255)
                im.paste(avatar,(48,top+24),mask)
                x=101
            except Exception:
                x=54
        for g in graphemes((name or "Unknown")[:58]):
            em=emoji_cluster(g); f=emoji_font(29) if em else font(23,"bold")
            try: b=d.textbbox((0,0),g,font=f,embedded_color=em)
            except (TypeError,OSError): b=d.textbbox((0,0),g,font=f)
            draw_text(d,(x,baseline),g,f,"#79C5FF",em); x+=max(10,b[2]-b[0])+1
            if x>455: break
        baseline=top+91
        for row in page:
            x=54
            for it in row:
                draw_text(d,(x,baseline),it["t"],it["font"],"#FFFFFF",it["emoji"])
                width=it["w"]
                if "underline" in it["style"]: d.line((x,baseline+5,x+width,baseline+5),fill="white",width=1)
                if "strikethrough" in it["style"]: d.line((x,baseline-8,x+width,baseline-8),fill="white",width=1)
                x+=width
            baseline+=39
        d.text((54,bottom-26),timestamp,font=font(15),fill="#A9BDCE")
        buf=io.BytesIO(); im.save(buf,format="WEBP",quality=90,method=4); buf.seek(0); outputs.append(buf)
    return outputs
