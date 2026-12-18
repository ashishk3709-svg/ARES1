"""Additive ARES schema for the consolidated upgrade."""
import sqlite3
from pathlib import Path
DB = Path(__file__).resolve().parent.parent / 'ares.db'

def connect():
    c=sqlite3.connect(DB, timeout=20); c.row_factory=sqlite3.Row; return c

def init():
    with connect() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS reputation(chat_id INTEGER,user_id INTEGER,name TEXT,score INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(chat_id,user_id));
        CREATE TABLE IF NOT EXISTS media_filters(chat_id INTEGER,keyword TEXT,source_chat INTEGER,message_id INTEGER,media_type TEXT,creator_id INTEGER,created_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(chat_id,keyword));
        CREATE TABLE IF NOT EXISTS name_history(chat_id INTEGER,user_id INTEGER,old_name TEXT,new_name TEXT,changed_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS media_settings(chat_id INTEGER,key TEXT,file_id TEXT,media_type TEXT,updated_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(chat_id,key));
        CREATE TABLE IF NOT EXISTS lock_backup(chat_id INTEGER PRIMARY KEY,permissions TEXT);
        CREATE INDEX IF NOT EXISTS idx_rep_chat_score ON reputation(chat_id,score DESC);
        CREATE INDEX IF NOT EXISTS idx_media_filter_chat ON media_filters(chat_id,keyword);
        ''')

def rep(chat,user,name,delta=0):
    with connect() as c:
        c.execute('INSERT INTO reputation(chat_id,user_id,name,score) VALUES(?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name,score=MAX(0,reputation.score+?)',(chat,user,name,delta,delta))
        r=c.execute('SELECT score FROM reputation WHERE chat_id=? AND user_id=?',(chat,user)).fetchone(); return r['score']

def leaderboard(chat,limit=10):
    with connect() as c: return c.execute('SELECT name,score FROM reputation WHERE chat_id=? ORDER BY score DESC,name LIMIT ?',(chat,limit)).fetchall()

def save_media_filter(chat,key,source_chat,msg_id,kind,creator):
    with connect() as c: c.execute('INSERT INTO media_filters(chat_id,keyword,source_chat,message_id,media_type,creator_id) VALUES(?,?,?,?,?,?) ON CONFLICT(chat_id,keyword) DO UPDATE SET source_chat=excluded.source_chat,message_id=excluded.message_id,media_type=excluded.media_type,creator_id=excluded.creator_id,created_at=CURRENT_TIMESTAMP',(chat,key.lower(),source_chat,msg_id,kind,creator))

def get_media_filter(chat,key):
    with connect() as c: return c.execute('SELECT * FROM media_filters WHERE chat_id=? AND keyword=?',(chat,key.lower())).fetchone()

def list_media_filters(chat):
    with connect() as c: return c.execute('SELECT keyword,media_type FROM media_filters WHERE chat_id=? ORDER BY keyword',(chat,)).fetchall()

def delete_media_filter(chat,key):
    with connect() as c: c.execute('DELETE FROM media_filters WHERE chat_id=? AND keyword=?',(chat,key.lower()))

def set_media(chat,key,file_id,kind):
    with connect() as c: c.execute('INSERT INTO media_settings(chat_id,key,file_id,media_type) VALUES(?,?,?,?) ON CONFLICT(chat_id,key) DO UPDATE SET file_id=excluded.file_id,media_type=excluded.media_type,updated_at=CURRENT_TIMESTAMP',(chat,key,file_id,kind))

def get_media(chat,key):
    with connect() as c: return c.execute('SELECT * FROM media_settings WHERE chat_id=? AND key=?',(chat,key)).fetchone()

def media_list(chat):
    with connect() as c: return c.execute('SELECT key,media_type FROM media_settings WHERE chat_id=? ORDER BY key',(chat,)).fetchall()

def reset_media(chat,key):
    with connect() as c: c.execute('DELETE FROM media_settings WHERE chat_id=? AND key=?',(chat,key))

def remember_name(chat,user,name):
    with connect() as c:
        row=c.execute('SELECT name FROM users WHERE chat_id=? AND user_id=?',(chat,user)).fetchone()
        if row and row['name'] != name: c.execute('INSERT INTO name_history(chat_id,user_id,old_name,new_name) VALUES(?,?,?,?)',(chat,user,row['name'],name))
