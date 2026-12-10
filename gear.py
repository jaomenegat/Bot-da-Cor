import time
CATALOG = {'nameless_sword': ('Nameless Sword', 'DPS', 5, 0), 'nameless_spear': ('Nameless Spear', 'DPS', 4, 1), 'stormbreaker_spear': ('Stormbreaker Spear', 'Tank', 2, 5), 'panacea_fan': ('Panacea Fan', 'Healer', 1, 2), 'thundercry_blade': ('Thundercry Blade (Mo Blade)', 'Tank', 1, 6)}
STARTER_ITEMS = tuple(CATALOG)
CATALOG.update({'heavenquaker_spear': ('Heavenquaker Spear', 'DPS', 5, 1), 'infernal_twinblades': ('Infernal Twinblades', 'DPS', 6, 0), 'inkwell_fan': ('Inkwell Fan', 'DPS', 4, 2), 'mortal_rope_dart': ('Mortal Rope Dart', 'DPS', 6, 0), 'vernal_umbrella': ('Vernal Umbrella', 'DPS', 4, 2), 'strategic_sword': ('Strategic Sword', 'DPS', 5, 1), 'soulshade_umbrella': ('Soulshade Umbrella', 'Healer', 2, 1)})
# Additional tank weapons. Keep starter kit and existing IDs unchanged.
CATALOG.update({'phalanxbane_blade': ('Phalanxbane Blade', 'Tank', 3, 4), 'snowparting_blade': ('Snowparting Blade', 'Tank', 0, 7)})
RARITIES = [('⚪','Comum'),('🟢','Incomum'),('🔵','Raro'),('🟣','Épico'),('🟡','Lendário'),('🔴','Mítico')]
RARITY_MULTIPLIERS = (1, 1.5, 2.5, 4.5, 7.5, 12)

def setup(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_gear_instances(id INTEGER PRIMARY KEY AUTOINCREMENT,user TEXT NOT NULL,item TEXT NOT NULL,rarity INTEGER NOT NULL CHECK(rarity BETWEEN 0 AND 5));
    CREATE INDEX IF NOT EXISTS rpg_gear_owner ON rpg_gear_instances(user);
    CREATE TABLE IF NOT EXISTS rpg_gear_slots(user TEXT,slot INTEGER CHECK(slot IN (1,2)),instance INTEGER UNIQUE,PRIMARY KEY(user,slot));
    CREATE TABLE IF NOT EXISTS rpg_gear_starter(user TEXT PRIMARY KEY);''')
def claimed(db,uid):
    return bool(db.execute('SELECT 1 FROM rpg_gear_starter WHERE user=?',(uid,)).fetchone())
def items(db,uid):
    return db.execute('SELECT id,item,rarity FROM rpg_gear_instances WHERE user=? ORDER BY id',(uid,)).fetchall()
def grant(db,uid,item,rarity=0):
    if item not in CATALOG or not 0<=rarity<6 or len(items(db,uid))>=20: return False
    db.execute('INSERT INTO rpg_gear_instances(user,item,rarity) VALUES(?,?,?)',(uid,item,rarity)); return True
def starter(db,uid):
    with db:
        if len(items(db,uid))+len(STARTER_ITEMS)>20 or not db.execute('INSERT OR IGNORE INTO rpg_gear_starter VALUES(?)',(uid,)).rowcount: return False
        for k in STARTER_ITEMS: grant(db,uid,k)
    return True
def loadout(db,uid):
    return {r[0]:r[1] for r in db.execute('SELECT s.slot,s.instance FROM rpg_gear_slots s JOIN rpg_gear_instances g ON g.id=s.instance AND g.user=s.user WHERE s.user=?',(uid,))}
def info(db,uid,i):
    r=db.execute('SELECT item,rarity FROM rpg_gear_instances WHERE user=? AND id=?',(uid,i)).fetchone()
    if not r: return None
    n,role,a,d=CATALOG[r[0]]; rarity=r[1]; return n,role,int(a*RARITY_MULTIPLIERS[rarity]+.5),int(d*RARITY_MULTIPLIERS[rarity]+.5),rarity
def locked(db,i):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='rpg_market'").fetchone(): return False
    return bool(db.execute("SELECT 1 FROM rpg_market WHERE instance=? AND state='active' AND expires>?",(i,int(time.time()))).fetchone())
def equip(db,uid,slot,i):
    if slot not in (1,2) or not info(db,uid,i) or locked(db,i): return False
    with db:
        db.execute('DELETE FROM rpg_gear_slots WHERE user=? AND instance=?',(uid,i))
        db.execute('INSERT INTO rpg_gear_slots VALUES(?,?,?) ON CONFLICT(user,slot) DO UPDATE SET instance=excluded.instance',(uid,slot,i))
    return True
def unequip(db,uid,slot):
    with db: db.execute('DELETE FROM rpg_gear_slots WHERE user=? AND slot=?',(uid,slot))
def discard(db,uid,i):
    if locked(db,i): return False
    with db:
        return bool(db.execute('DELETE FROM rpg_gear_instances WHERE user=? AND id=? AND NOT EXISTS(SELECT 1 FROM rpg_gear_slots WHERE instance=?)',(uid,i,i)).rowcount)


def discard_many(db,uid,ids):
    """All or nothing: never delete equipped, advertised or foreign items."""
    ids=tuple(dict.fromkeys(int(i) for i in ids))
    if not 1<=len(ids)<=20: return 0
    marks=','.join('?' for _ in ids)
    with db:
        # Validate the entire selection before one bulk DELETE (no await in this transaction).
        has_market=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rpg_market'").fetchone()
        condition="user=? AND id IN ("+marks+") AND NOT EXISTS(SELECT 1 FROM rpg_gear_slots s WHERE s.instance=rpg_gear_instances.id)"
        args=(str(uid),*ids)
        if has_market:
            condition+=" AND NOT EXISTS(SELECT 1 FROM rpg_market m WHERE m.instance=rpg_gear_instances.id AND m.state='active' AND m.expires>?)"
            args+= (int(time.time()),)
        count=db.execute('SELECT count(*) FROM rpg_gear_instances WHERE '+condition,args).fetchone()[0]
        if count!=len(ids): return 0
        deleted=db.execute('DELETE FROM rpg_gear_instances WHERE '+condition,args).rowcount
        if deleted!=len(ids): raise RuntimeError('Descarte incompleto')
        return deleted
