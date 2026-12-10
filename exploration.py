"""Fixed-tier group challenges; cooldowns and unclaimed loot persist in SQLite."""
from dataclasses import dataclass
import random
import os
import time
import gear
from bosses import NORMAL

COOLDOWN = 12 * 3600

@dataclass(frozen=True)
class Exploration:
    tier: int
    @property
    def base(self): return NORMAL[(3,6,9)[self.tier-1]]
    @property
    def level(self): return (15,30,45)[self.tier-1]
    @property
    def rank(self): return self.base.rank
    @property
    def key(self): return self.base.key
    @property
    def name(self): return ('Exploração I — Qinghe','Exploração II — Kaifeng','Exploração III — Hexi')[self.tier-1]
    @property
    def difficulty(self): return '💀 Extrema'
    @property
    def phantom(self): return False
    @property
    def image(self): return os.getenv("RPG_ASSET_BASE", "https://raw.githubusercontent.com/jaomenegat/Bot-da-Cor/main/assets").rstrip("/")+"/explorations/"+ ("qinghe", "kaifeng", "hexi")[self.tier-1]+".webp"
    def health(self,players): return round(self.base.health(players)*(1.8,2.65,3.5)[self.tier-1]*(1+.12*max(0,players-3)))
    @property
    def attack(self): return round(self.base.attack*(2.0,1.82,2.0)[self.tier-1])
    @property
    def defense(self): return round(self.base.defense*1.15)
    @property
    def coins(self): return (1500,3500,7000)[self.tier-1]
    @property
    def xp(self): return (500,1000,1800)[self.tier-1]
    @property
    def weights(self):
        # Exploration is a three-wave, 12-hour challenge. Minimum rarity: rare.
        # Order: common, uncommon, rare, epic, legendary, mythic.
        return ((0, 0, 62.8, 30, 6, 1.2),
                (0, 0, 53, 36, 9, 2),
                (0, 0, 42, 43, 12, 3))[self.tier-1]

TIERS=tuple(Exploration(i) for i in range(1,4))

def setup(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_exploration_cooldown(user TEXT PRIMARY KEY, ready_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS rpg_battle_loot(id INTEGER PRIMARY KEY AUTOINCREMENT,user TEXT NOT NULL,item TEXT NOT NULL,rarity INTEGER NOT NULL CHECK(rarity BETWEEN 0 AND 5));
    CREATE INDEX IF NOT EXISTS rpg_battle_loot_user ON rpg_battle_loot(user,id);''')

def ready_at(db,uid):
    row=db.execute('SELECT ready_at FROM rpg_exploration_cooldown WHERE user=?',(str(uid),)).fetchone()
    return row[0] if row else 0

def reserve(db,users,now=None):
    """Atomic per-player cooldown shared by all tiers, starts when combat starts."""
    now=int(time.time()) if now is None else int(now)
    users=tuple(dict.fromkeys(str(uid) for uid in users))
    with db:
        if any(ready_at(db,uid)>now for uid in users): return False
        db.executemany('INSERT INTO rpg_exploration_cooldown VALUES(?,?) ON CONFLICT(user) DO UPDATE SET ready_at=excluded.ready_at',[(uid,now+COOLDOWN) for uid in users])
    return True

def drops(db,uid,weights,count):
    """Call inside victory transaction. Keep overflow without changing arsenal limit."""
    result=[]
    for _ in range(count):
        rarity=random.choices(range(6),weights=weights)[0]; item=random.choice(tuple(gear.CATALOG))
        delivered=gear.grant(db,str(uid),item,rarity)
        if not delivered: db.execute('INSERT INTO rpg_battle_loot(user,item,rarity) VALUES(?,?,?)',(str(uid),item,rarity))
        result.append((item,rarity,delivered))
    return result

def claim(db,uid):
    uid=str(uid); claimed=[]
    with db:
        rows=db.execute('SELECT id,item,rarity FROM rpg_battle_loot WHERE user=? ORDER BY id LIMIT 20',(uid,)).fetchall()
        for ident,item,rarity in rows:
            if not gear.grant(db,uid,item,rarity): break
            db.execute('DELETE FROM rpg_battle_loot WHERE user=? AND id=?',(uid,ident)); claimed.append((item,rarity))
        left=db.execute('SELECT count(*) FROM rpg_battle_loot WHERE user=?',(uid,)).fetchone()[0]
    return claimed,left
