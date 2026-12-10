"""Player-to-player companion trading, isolated from existing gear listings."""
import time
import pets
import market
import notifications

DURATION=604800

def setup(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_pet_market(id INTEGER PRIMARY KEY AUTOINCREMENT,pet TEXT NOT NULL,seller TEXT NOT NULL,price INTEGER NOT NULL,expires INTEGER NOT NULL,state TEXT NOT NULL DEFAULT 'active',buyer TEXT,tax INTEGER DEFAULT 0);
    CREATE UNIQUE INDEX IF NOT EXISTS pet_market_active ON rpg_pet_market(seller,pet) WHERE state='active';''')

def expire(db):
    db.execute("UPDATE rpg_pet_market SET state='expired' WHERE state='active' AND expires<=?",(int(time.time()),))

def locked(db,uid,key):
    return bool(db.execute("SELECT 1 FROM rpg_pet_market WHERE seller=? AND pet=? AND state='active' AND expires>?",(str(uid),key,int(time.time()))).fetchone())

def collecting(db,uid,key):
    pet,started,_=pets.state(db,uid)
    return pet==key and started is not None

def active_count(db,uid):
    now=int(time.time())
    return sum(db.execute(f"SELECT count(*) FROM {table} WHERE seller=? AND state='active' AND expires>?",(str(uid),now)).fetchone()[0] for table in ('rpg_market','rpg_pet_market'))

def list_pet(db,uid,key,price):
    uid=str(uid)
    with db:
        expire(db)
        if not 1<=price<=100000000 or key not in pets.CATALOG or not db.execute('SELECT 1 FROM rpg_pets WHERE user=? AND pet=?',(uid,key)).fetchone(): return 'Pet ou preço inválido.'
        if collecting(db,uid,key): return 'Resgate a coleta antes de anunciar este pet.'
        if locked(db,uid,key): return 'Pet já anunciado.'
        if active_count(db,uid)>=5: return 'Limite de cinco anúncios.'
        db.execute('INSERT INTO rpg_pet_market(pet,seller,price,expires) VALUES(?,?,?,?)',(key,uid,price,int(time.time())+DURATION))
        return 'Pet anunciado.'

def cancel(db,uid,ident):
    with db:
        expire(db)
        return 'Anúncio cancelado.' if db.execute("UPDATE rpg_pet_market SET state='cancelled' WHERE id=? AND seller=? AND state='active'",(ident,str(uid))).rowcount else 'Anúncio indisponível.'

def buy(db,uid,ident):
    uid=str(uid)
    with db:
        expire(db)
        r=db.execute("SELECT * FROM rpg_pet_market WHERE id=? AND state='active'",(ident,)).fetchone()
        if not r or r['seller']==uid: return 'Anúncio indisponível.'
        seller,key,price=r['seller'],r['pet'],r['price']
        if key not in pets.CATALOG or collecting(db,seller,key) or not db.execute('SELECT 1 FROM rpg_pets WHERE user=? AND pet=?',(seller,key)).fetchone(): return 'Pet indisponível.'
        if db.execute('SELECT 1 FROM rpg_pets WHERE user=? AND pet=?',(uid,key)).fetchone(): return 'Você já possui este pet.'
        if not db.execute('SELECT 1 FROM rpg_profiles WHERE user=?',(seller,)).fetchone(): return 'Vendedor indisponível.'
        if not db.execute('UPDATE rpg_profiles SET coins=coins-? WHERE user=? AND coins>=?',(price,uid,price)).rowcount: return 'Saldo insuficiente.'
        tax=price//10
        db.execute('INSERT OR IGNORE INTO rpg_profiles(user,name) VALUES(?,?)',(market.OWNER,'Aventureiro'))
        db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(price-tax,seller))
        db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(tax,market.OWNER))
        if db.execute('DELETE FROM rpg_pets WHERE user=? AND pet=?',(seller,key)).rowcount!=1: raise RuntimeError('Pet indisponível durante transferência')
        db.execute('INSERT INTO rpg_pets(user,pet) VALUES(?,?)',(uid,key))
        # Preserve revision even if the sold pet was the last completed companion.
        if not db.execute("UPDATE rpg_pet_market SET state='sold',buyer=?,tax=? WHERE id=? AND state='active'",(uid,tax,ident)).rowcount: raise RuntimeError('Anúncio já encerrado')
        notifications.enqueue(db,seller,f'**Mercado da Guilda**\nSeu pet {pets.CATALOG[key].name} foi vendido por {price} moedas. Você recebeu {price-tax} moedas (imposto: {tax}).')
        return 'Compra de pet concluída.'
