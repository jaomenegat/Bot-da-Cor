import time
import gear
import notifications
OWNER='722520551540654160'

def setup(db):
    notifications.setup(db)
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_market(id INTEGER PRIMARY KEY AUTOINCREMENT, instance INTEGER NOT NULL, seller TEXT NOT NULL, price INTEGER NOT NULL, expires INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'active', buyer TEXT, tax INTEGER DEFAULT 0);
    CREATE UNIQUE INDEX IF NOT EXISTS market_active_item ON rpg_market(instance) WHERE state='active';''')

def expire(db):
    db.execute("UPDATE rpg_market SET state='expired' WHERE state='active' AND expires<=?",(int(time.time()),))

def locked(db,i):
    return bool(db.execute("SELECT 1 FROM rpg_market WHERE instance=? AND state='active' AND expires>?",(i,int(time.time()))).fetchone())

def list_item(db,u,i,p):
    with db:
        expire(db)
        if not 1<=p<=100000000 or not gear.info(db,u,i) or i in gear.loadout(db,u).values() or locked(db,i): return 'Item ou preço inválido.'
        if db.execute("SELECT count(*) FROM rpg_market WHERE seller=? AND state='active'",(u,)).fetchone()[0]>=5: return 'Limite de cinco anúncios.'
        db.execute('INSERT INTO rpg_market(instance,seller,price,expires) VALUES(?,?,?,?)',(i,u,p,int(time.time())+604800))
    return 'Anúncio criado.'

def cancel(db,u,i):
    with db:
        expire(db)
        return 'Anúncio cancelado.' if db.execute("UPDATE rpg_market SET state='cancelled' WHERE id=? AND seller=? AND state='active'",(i,u)).rowcount else 'Anúncio indisponível.'

def buy(db,u,i):
    with db:
        expire(db)
        r=db.execute("SELECT * FROM rpg_market WHERE id=? AND state='active'",(i,)).fetchone()
        if not r or r['seller']==u or not gear.info(db,r['seller'],r['instance']) or r['instance'] in gear.loadout(db,r['seller']).values(): return 'Anúncio indisponível.'
        if len(gear.items(db,u))>=20: return 'Inventário cheio.'
        p=r['price']; tax=p//10
        if not db.execute('UPDATE rpg_profiles SET coins=coins-? WHERE user=? AND coins>=?',(p,u,p)).rowcount: return 'Saldo insuficiente.'
        db.execute('INSERT OR IGNORE INTO rpg_profiles(user,name) VALUES(?,?)',(OWNER,'Aventureiro'))
        db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(p-tax,r['seller']))
        db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(tax,OWNER))
        db.execute('UPDATE rpg_gear_instances SET user=? WHERE id=?',(u,r['instance']))
        db.execute("UPDATE rpg_market SET state='sold',buyer=?,tax=? WHERE id=?",(u,tax,i))
        name=gear.info(db,u,r['instance'])[0]
        notifications.enqueue(db,r['seller'],f"**Mercado da Guilda**\nSeu equipamento {name} foi vendido por {p} moedas. Você recebeu {p-tax} moedas (imposto: {tax}).")
    return 'Compra concluída.'
