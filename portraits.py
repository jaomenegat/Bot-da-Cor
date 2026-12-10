"""Collectible boss portraits; reuse the existing profile tables and image URLs."""
import random
from bosses import BOSSES

CHANCE = .05

def setup(db):
    with db:
        db.executemany('INSERT INTO rpg_portraits(id,name,url) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,url=excluded.url', [(f'boss_{b.key}',b.name,b.image) for b in BOSSES.values()])

def roll_drop(db,uid,boss,rng=random):
    if boss.key not in BOSSES or rng.random()>=CHANCE: return None
    key=f'boss_{boss.key}'
    if db.execute('INSERT OR IGNORE INTO rpg_portrait_unlocks(user,portrait) VALUES(?,?)',(str(uid),key)).rowcount: return boss.name
    return None
