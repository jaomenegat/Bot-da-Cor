import time, random
import gear
import notifications
PERIOD=259200
BASE={'nameless_sword':150,'nameless_spear':150,'stormbreaker_spear':180,'panacea_fan':200,'thundercry_blade':180}

BASE.update({k: 200 if v[1]=="Healer" else 150 for k,v in gear.CATALOG.items() if k not in BASE})

def setup(db):
    notifications.setup(db)
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_auction(id INTEGER PRIMARY KEY AUTOINCREMENT,item TEXT,rarity INTEGER,initial INTEGER,ends INTEGER,bid INTEGER DEFAULT 0,winner TEXT,state TEXT DEFAULT 'active');
    CREATE TABLE IF NOT EXISTS rpg_bids(id INTEGER PRIMARY KEY AUTOINCREMENT,auction INTEGER,user TEXT,amount INTEGER,at INTEGER);''')

def tick(db,now=None):
    now=int(time.time()) if now is None else now
    with db:
        r=db.execute('SELECT * FROM rpg_auction ORDER BY id DESC LIMIT 1').fetchone()
        if r and r['state']=='active' and r['ends']>now: return
        if r and r['state']=='active':
            state='unsold'
            if r['winner']: state='delivered' if gear.grant(db,r['winner'],r['item'],r['rarity']) else 'pending'
            if r['winner']:
                name=gear.CATALOG[r['item']][0]
                rarity=gear.RARITIES[r['rarity']][1]
                status='O equipamento já está no seu inventário.' if state=='delivered' else 'Inventário cheio: libere espaço e use #leilao > Resgatar pendentes.'
                notifications.enqueue(db,r['winner'],f"**Casa de Leilões**\nVocê venceu o leilão #{r['id']}: {name} ({rarity}) por {r['bid']} moedas. {status}")
            db.execute('UPDATE rpg_auction SET state=? WHERE id=?',(state,r['id']))
        item=random.choice(list(BASE)); rarity=random.choices(range(6),weights=[35,30,20,10,4,1])[0]
        db.execute('INSERT INTO rpg_auction(item,rarity,initial,ends) VALUES(?,?,?,?)',(item,rarity,int(BASE[item]*[1,1.5,2,3,5,10][rarity]),now+PERIOD))

def minimum(r): return r['initial'] if not r['bid'] else r['bid']+max(10,(r['bid']+19)//20)

def bid(db,u,i,p):
    tick(db)
    with db:
        r=db.execute("SELECT * FROM rpg_auction WHERE id=? AND state='active'",(i,)).fetchone()
        now=int(time.time())
        if not r or r['ends']<=now or not minimum(r)<=p<=100000000: return 'Lance inválido ou leilão encerrado.'
        cost=p-r['bid'] if r['winner']==u else p
        if not db.execute('UPDATE rpg_profiles SET coins=coins-? WHERE user=? AND coins>=?',(cost,u,cost)).rowcount: return 'Saldo insuficiente.'
        if r['winner'] and r['winner']!=u:
            db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(r['bid'],r['winner']))
            notifications.enqueue(db,r['winner'],f"**Casa de Leilões**\nSeu lance no leilão #{i} foi superado. {r['bid']} moedas foram devolvidas à sua carteira. Novo lance: {p} moedas.")
        db.execute('UPDATE rpg_auction SET bid=?,winner=?,ends=? WHERE id=?',(p,u,max(r['ends'],now+120),i))
        db.execute('INSERT INTO rpg_bids(auction,user,amount,at) VALUES(?,?,?,?)',(i,u,p,now))
    return 'Lance registrado.'

def claim(db,u):
    count=0
    with db:
        for r in db.execute("SELECT * FROM rpg_auction WHERE winner=? AND state='pending' ORDER BY id",(u,)).fetchall():
            if not gear.grant(db,u,r['item'],r['rarity']): break
            db.execute("UPDATE rpg_auction SET state='delivered' WHERE id=?",(r['id'],)); count+=1
    return count
