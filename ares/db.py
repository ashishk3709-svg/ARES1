import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "ares.db"

def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS warnings(chat_id INTEGER, user_id INTEGER, count INTEGER DEFAULT 0,
          PRIMARY KEY(chat_id,user_id));
        CREATE TABLE IF NOT EXISTS settings(chat_id INTEGER, key TEXT, value TEXT,
          PRIMARY KEY(chat_id,key));
        CREATE TABLE IF NOT EXISTS filters(chat_id INTEGER, keyword TEXT, response TEXT,
          PRIMARY KEY(chat_id,keyword));
        CREATE TABLE IF NOT EXISTS notes(chat_id INTEGER, name TEXT, body TEXT,
          PRIMARY KEY(chat_id,name));
        CREATE TABLE IF NOT EXISTS stats(chat_id INTEGER PRIMARY KEY, messages INTEGER DEFAULT 0,
          joins INTEGER DEFAULT 0, leaves INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS users(chat_id INTEGER, user_id INTEGER, name TEXT,
          messages INTEGER DEFAULT 0, reputation INTEGER DEFAULT 0, afk TEXT DEFAULT '',
          PRIMARY KEY(chat_id,user_id));
        """)

def get_setting(chat_id, key, default=""):
    with connect() as c:
        r = c.execute("SELECT value FROM settings WHERE chat_id=? AND key=?", (chat_id,key)).fetchone()
    return r["value"] if r else default

def set_setting(chat_id, key, value):
    with connect() as c:
        c.execute("INSERT INTO settings VALUES(?,?,?) ON CONFLICT(chat_id,key) DO UPDATE SET value=excluded.value",
                  (chat_id,key,str(value)))

def add_warning(chat_id, user_id):
    with connect() as c:
        c.execute("INSERT INTO warnings VALUES(?,?,1) ON CONFLICT(chat_id,user_id) DO UPDATE SET count=count+1",
                  (chat_id,user_id))
        return c.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?",
                         (chat_id,user_id)).fetchone()["count"]

def warning_count(chat_id, user_id):
    with connect() as c:
        r = c.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?", (chat_id,user_id)).fetchone()
    return r["count"] if r else 0

def clear_warnings(chat_id, user_id):
    with connect() as c:
        c.execute("DELETE FROM warnings WHERE chat_id=? AND user_id=?", (chat_id,user_id))

def add_message(chat_id, user_id, name):
    with connect() as c:
        c.execute("INSERT INTO stats(chat_id,messages) VALUES(?,1) ON CONFLICT(chat_id) DO UPDATE SET messages=messages+1",
                  (chat_id,))
        c.execute("""INSERT INTO users(chat_id,user_id,name,messages) VALUES(?,?,?,1)
        ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name,messages=messages+1""",
                  (chat_id,user_id,name))

def add_member_event(chat_id, field):
    if field not in ("joins","leaves"): return
    with connect() as c:
        c.execute(f"INSERT INTO stats(chat_id,{field}) VALUES(?,1) ON CONFLICT(chat_id) DO UPDATE SET {field}={field}+1",
                  (chat_id,))

def get_stats(chat_id):
    with connect() as c:
        r = c.execute("SELECT * FROM stats WHERE chat_id=?", (chat_id,)).fetchone()
    return dict(r) if r else {"messages":0,"joins":0,"leaves":0}

def top_users(chat_id, limit=10):
    with connect() as c:
        return c.execute("SELECT name,messages,reputation FROM users WHERE chat_id=? ORDER BY messages DESC LIMIT ?",
                         (chat_id,limit)).fetchall()

def set_afk(chat_id, user_id, reason):
    with connect() as c:
        c.execute("""INSERT INTO users(chat_id,user_id,name,afk) VALUES(?,?,?,?)
        ON CONFLICT(chat_id,user_id) DO UPDATE SET afk=excluded.afk""",
                  (chat_id,user_id,"User",reason))

def clear_afk(chat_id, user_id):
    with connect() as c:
        c.execute("UPDATE users SET afk='' WHERE chat_id=? AND user_id=?", (chat_id,user_id))

def get_afk(chat_id, user_id):
    with connect() as c:
        r=c.execute("SELECT afk FROM users WHERE chat_id=? AND user_id=?",(chat_id,user_id)).fetchone()
    return r["afk"] if r else ""

def add_rep(chat_id, user_id, name):
    with connect() as c:
        c.execute("""INSERT INTO users(chat_id,user_id,name,reputation) VALUES(?,?,?,1)
        ON CONFLICT(chat_id,user_id) DO UPDATE SET reputation=reputation+1,name=excluded.name""",
                  (chat_id,user_id,name))

def rep_count(chat_id, user_id):
    with connect() as c:
        r=c.execute("SELECT reputation FROM users WHERE chat_id=? AND user_id=?",(chat_id,user_id)).fetchone()
    return r["reputation"] if r else 0

def put_filter(chat_id, key, response):
    with connect() as c:
        c.execute("INSERT INTO filters VALUES(?,?,?) ON CONFLICT(chat_id,keyword) DO UPDATE SET response=excluded.response",
                  (chat_id,key.lower(),response))

def list_filters(chat_id):
    with connect() as c:
        return c.execute("SELECT keyword FROM filters WHERE chat_id=? ORDER BY keyword",(chat_id,)).fetchall()

def get_filter(chat_id, key):
    with connect() as c:
        r=c.execute("SELECT response FROM filters WHERE chat_id=? AND keyword=?",(chat_id,key.lower())).fetchone()
    return r["response"] if r else None

def del_filter(chat_id, key):
    with connect() as c:
        c.execute("DELETE FROM filters WHERE chat_id=? AND keyword=?",(chat_id,key.lower()))

def put_note(chat_id, key, body):
    with connect() as c:
        c.execute("INSERT INTO notes VALUES(?,?,?) ON CONFLICT(chat_id,name) DO UPDATE SET body=excluded.body",
                  (chat_id,key.lower(),body))

def get_note(chat_id, key):
    with connect() as c:
        r=c.execute("SELECT body FROM notes WHERE chat_id=? AND name=?",(chat_id,key.lower())).fetchone()
    return r["body"] if r else None

def del_note(chat_id, key):
    with connect() as c:
        c.execute("DELETE FROM notes WHERE chat_id=? AND name=?",(chat_id,key.lower()))
