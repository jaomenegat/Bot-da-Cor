"""Catalog and isolated SQLite stock for the RPG consumables shop.
All prices are in RPG coins; consumables do not occupy equipment slots.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Consumable:
    key: str
    kind: str
    name: str
    category: str
    tier: int
    power: float
    turns: int
    price: int
    description: str

CATEGORIES = ('Ataque','Defesa','Cura','Debuffs','Utilidade')
ROMAN = ('I','II','III')
# Values and prices are the approved initial catalog. Powers are fractions.
BASE = (
 ('strength','Elixir da Força','Ataque',(10,20,30),5,(100,300,750),'+{p}% de dano causado por {t} turnos.'),
 ('warrior_wine','Vinho do Guerreiro','Ataque',(5,10,15),5,(150,400,900),'+{p} pontos percentuais de chance crítica por {t} turnos.'),
 ('precision','Chá da Precisão','Ataque',(15,30,45),5,(120,350,800),'+{p}% de dano crítico por {t} turnos.'),
 ('penetration','Elixir da Penetração','Ataque',(10,20,30),4,(180,450,1000),'Ignora {p}% da defesa inimiga por {t} turnos.'),
 ('ginseng','Sopa de Ginseng','Defesa',(10,20,30),5,(100,300,750),'-{p}% de dano recebido por {t} turnos.'),
 ('iron_body','Pílula do Corpo de Ferro','Defesa',(15,25,40),3,(150,400,950),'Escudo de {p}% da vida máxima por {t} turnos.'),
 ('lotus','Chá de Lótus','Defesa',(20,35,50),5,(100,250,600),'-{p}% de dano periódico recebido por {t} turnos.'),
 ('rice_cake','Bolinho de Arroz Espiritual','Defesa',(10,20,30),5,(120,350,850),'+{p}% de vida máxima por {t} turnos.'),
 ('medicine','Poção Medicinal','Cura',(15,25,40),0,(80,220,550),'Recupera {p}% da vida máxima imediatamente.'),
 ('vitality','Elixir da Vitalidade','Cura',(15,30,45),5,(120,350,850),'+{p}% de cura realizada por {t} turnos.'),
 ('herbal_soup','Sopa de Ervas','Cura',(3,5,8),5,(100,300,700),'Regenera {p}% da vida máxima por turno durante {t} turnos.'),
 ('chrysanthemum','Chá de Crisântemo','Cura',(10,20,30),5,(100,280,650),'+{p}% de cura recebida por {t} turnos.'),
 ('snake','Veneno da Serpente','Debuffs',(1,1.5,2),5,(250,650,1500),'Causa {p}% da vida máxima do inimigo por turno durante {t} turnos (limite de 20% por batalha).'),
 ('meridian','Pó do Meridiano','Debuffs',(5,10,15),5,(200,500,1200),'Inimigo recebe +{p}% de dano por {t} turnos.'),
 ('scorpion','Veneno do Escorpião','Debuffs',(10,15,20),5,(180,450,1000),'Inimigo causa -{p}% de dano por {t} turnos.'),
 ('ruin','Essência da Ruína','Debuffs',(20,35,50),5,(150,400,900),'-{p}% de cura e regeneração do inimigo por {t} turnos.'),
 ('fortune','Elixir da Fortuna','Utilidade',(10,20,35),0,(300,800,1800),'+{p}% no peso relativo de raridades épica, lendária e mítica; uma batalha.'),
 ('wisdom','Chá da Sabedoria','Utilidade',(10,20,30),0,(150,400,900),'+{p}% de XP na vitória; uma batalha.'),
 ('purification','Pílula da Purificação','Utilidade',(0,),0,(250,),'Remove um efeito negativo.'),
 ('awakening','Elixir do Despertar','Utilidade',(0,),0,(650,),'Reduz em um turno as recargas das habilidades normais.'),
)
CATALOG = {}
for kind,name,category,powers,turns,prices,desc in BASE:
    for tier,(power,price) in enumerate(zip(powers,prices),1):
        key=f'{kind}_{tier}'
        CATALOG[key]=Consumable(key,kind,f'{name} {ROMAN[tier-1]}',category,tier,power/100,turns,price,desc.format(p=f'{power:g}',t=turns))


def setup(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_consumables(user TEXT NOT NULL,item TEXT NOT NULL,quantity INTEGER NOT NULL CHECK(quantity>0),PRIMARY KEY(user,item));
    CREATE TABLE IF NOT EXISTS rpg_consumable_purchases(token TEXT PRIMARY KEY,user TEXT NOT NULL,item TEXT NOT NULL,quantity INTEGER NOT NULL,total INTEGER NOT NULL);''')


def balance(db,uid):
    row=db.execute('SELECT coins FROM rpg_profiles WHERE user=?',(str(uid),)).fetchone()
    return row[0] if row else 0


def stock(db,uid):
    return {r[0]:r[1] for r in db.execute('SELECT item,quantity FROM rpg_consumables WHERE user=?',(str(uid),)) if r[0] in CATALOG}


def buy(db,uid,key,quantity,token):
    """Single atomic transaction; repeated purchase tokens never debit twice."""
    uid=str(uid)
    if key not in CATALOG or type(quantity) is not int or not 1<=quantity<=20 or not isinstance(token,str) or not 1<=len(token)<=64:
        return False,'Compra inválida.'
    item=CATALOG[key]; total=item.price*quantity
    # Savepoint makes the operation safe both inside and outside an existing transaction.
    db.execute('SAVEPOINT consumable_purchase')
    try:
        if not db.execute('INSERT OR IGNORE INTO rpg_consumable_purchases VALUES(?,?,?,?,?)',(token,uid,key,quantity,total)).rowcount:
            db.execute('RELEASE consumable_purchase')
            return False,'Compra já processada.'
        if not db.execute('UPDATE rpg_profiles SET coins=coins-? WHERE user=? AND coins>=?',(total,uid,total)).rowcount:
            db.execute('ROLLBACK TO consumable_purchase'); db.execute('RELEASE consumable_purchase')
            return False,'Saldo insuficiente.'
        db.execute('INSERT INTO rpg_consumables VALUES(?,?,?) ON CONFLICT(user,item) DO UPDATE SET quantity=quantity+excluded.quantity',(uid,key,quantity))
        db.execute('RELEASE consumable_purchase')
        return True,f'Comprado: {quantity}× {item.name} · {total} moedas.'
    except Exception:
        db.execute('ROLLBACK TO consumable_purchase'); db.execute('RELEASE consumable_purchase'); raise


def take_one(db,uid,key):
    """Atomic stock decrement. Call only after battle/turn/target validation."""
    if key not in CATALOG: return False
    uid=str(uid)
    db.execute('SAVEPOINT consumable_use')
    try:
        changed=db.execute('DELETE FROM rpg_consumables WHERE user=? AND item=? AND quantity=1',(uid,key)).rowcount
        if not changed:
            changed=db.execute('UPDATE rpg_consumables SET quantity=quantity-1 WHERE user=? AND item=? AND quantity>1',(uid,key)).rowcount
        db.execute('RELEASE consumable_use')
        return bool(changed)
    except Exception:
        db.execute('ROLLBACK TO consumable_use'); db.execute('RELEASE consumable_use'); raise


def short_description(item):
    p=f'{item.power*100:g}'; t=item.turns
    return {
        'strength':f'+{p}% dano · {t}t', 'warrior_wine':f'+{p} p.p. crítico · {t}t',
        'precision':f'+{p}% dano crítico · {t}t', 'penetration':f'{p}% penetração · {t}t',
        'ginseng':f'-{p}% dano recebido · {t}t', 'iron_body':f'Escudo de {p}% HP · {t}t',
        'lotus':f'-{p}% dano periódico · {t}t', 'rice_cake':f'+{p}% vida máxima · {t}t',
        'medicine':f'Cura imediata de {p}% HP', 'vitality':f'+{p}% cura realizada · {t}t',
        'herbal_soup':f'Regenera {p}% HP/turno · {t}t', 'chrysanthemum':f'+{p}% cura recebida · {t}t',
        'snake':f'{p}% HP inimigo/turno · {t}t (máx. 20%)', 'meridian':f'Inimigo recebe +{p}% dano · {t}t',
        'scorpion':f'Inimigo causa -{p}% dano · {t}t', 'ruin':f'-{p}% cura inimiga · {t}t',
        'fortune':f'+{p}% peso relativo de raridades superiores', 'wisdom':f'+{p}% XP na vitória',
        'purification':'Remove 1 efeito negativo', 'awakening':'-1 turno de recarga das habilidades',
    }[item.kind]
