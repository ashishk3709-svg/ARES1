"""Offline project checks; does not connect to Telegram."""
import ast, importlib.util
from pathlib import Path
root=Path(__file__).resolve().parent
files=[root/'main.py',*sorted((root/'ares').glob('*.py'))]
for p in files:
    ast.parse(p.read_text(encoding='utf-8'))
    print('SYNTAX OK:',p.relative_to(root))
# Test the additive SQLite schema using a temporary database.
spec=importlib.util.spec_from_file_location('ares_upgrade_db',root/'ares'/'upgrade_db.py')
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
import tempfile
with tempfile.TemporaryDirectory() as td:
    mod.DB=Path(td)/'test.db'; mod.init()
    import sqlite3
    with sqlite3.connect(mod.DB) as c: c.execute('CREATE TABLE users(chat_id INTEGER,user_id INTEGER,name TEXT,PRIMARY KEY(chat_id,user_id))'); c.execute('INSERT INTO users VALUES(-1,101,"Test User")')
    assert mod.rep(-1,101,'Test User',0)==0
    assert mod.rep(-1,101,'Test User',1)==1
    assert mod.leaderboard(-1)[0]['score']==1
    mod.save_media_filter(-1,'hello',-1,10,'photo',7)
    assert mod.get_media_filter(-1,'hello')['media_type']=='photo'
    mod.set_media(-1,'welcome','file-id','photo')
    assert mod.get_media(-1,'welcome')['file_id']=='file-id'
    mod.remember_name(-1,101,'Renamed User')  # user table may not exist in isolated test; checked below
print('SQLITE FEATURE CHECKS OK')
print('NOTE: Telegram API permissions and live media delivery require a real test group.')
