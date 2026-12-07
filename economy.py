from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

def setup(db, week):
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_rewards(week TEXT,user TEXT,amount INTEGER NOT NULL,PRIMARY KEY(week,user)); CREATE TABLE IF NOT EXISTS rpg_daily(user TEXT PRIMARY KEY,day TEXT); CREATE TABLE IF NOT EXISTS rpg_equipped(user TEXT,slot INTEGER,item TEXT,PRIMARY KEY(user,slot));''')
    with db: db.execute('INSERT OR IGNORE INTO config VALUES(?,?)',('rpg_reward_start',week))

def settle(db,week):
    with db:
        start=db.execute("SELECT v FROM config WHERE k='rpg_reward_start'").fetchone()[0]
        rows=db.execute('SELECT e.week,s.user,100*(s.sat+s.sun) FROM events e JOIN signups s ON e.id=s.event WHERE e.week>=? AND e.week<? AND e.message IS NOT NULL AND (s.sat+s.sun)>0',(start,week)).fetchall()
        for w,u,a in rows:
            if db.execute('INSERT OR IGNORE INTO rpg_rewards VALUES(?,?,?)',(w,u,a)).rowcount:
                db.execute('INSERT OR IGNORE INTO rpg_profiles(user,name) VALUES(?,?)',(u,'Aventureiro'))
                db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(a,u))
        db.execute('UPDATE events SET closed=1 WHERE week<?',(week,))

def today(): return datetime.now(ZoneInfo('America/Sao_Paulo')).date()
def week_now(at=None):
    at=at or datetime.now(ZoneInfo('America/Sao_Paulo'))
    d=(at-timedelta(minutes=1)).date()
    return (d-timedelta(days=d.weekday())).isoformat()
