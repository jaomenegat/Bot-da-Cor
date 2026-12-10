"""Collectible companions. No background tasks; one collection per player."""
import os
import random
import time
from dataclasses import dataclass
import exploration
from progression import grant_xp

DURATION = 6 * 3600
BASE = os.getenv('RPG_ASSET_BASE', 'https://raw.githubusercontent.com/jaomenegat/Bot-da-Cor/main/assets').rstrip('/')
RARITIES = ('Raro', 'Lendário', 'Mítico')
ICONS = ('🔵', '🟡', '🔴')
SPECIES = {'ganso': ('Ganso', 'XP', (100, 250, 500)), 'gato': ('Gato', 'moedas', (300, 750, 1500)), 'cavalo': ('Cavalo', 'armas', (1, 2, 3))}
HORSE_WEIGHTS = ((50, 30, 15, 4.5, .5, 0), (25, 35, 25, 13, 1.8, .2), (10, 25, 35, 24, 5, 1))
RNG = random.SystemRandom()

@dataclass(frozen=True)
class Pet:
    species: str
    tier: int
    @property
    def key(self): return f'{self.species}_{self.tier+1}'
    @property
    def name(self): return f'{SPECIES[self.species][0]} {RARITIES[self.tier]}'
    @property
    def reward(self): return SPECIES[self.species][2][self.tier]
    @property
    def description(self): return f'{self.reward} {SPECIES[self.species][1]} a cada 6h'
    @property
    def image(self): return f'{BASE}/pets/{self.key}.webp'

CATALOG = {p.key:p for species in SPECIES for p in (Pet(species,i) for i in range(3))}

def setup(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_pets(user TEXT NOT NULL,pet TEXT NOT NULL,PRIMARY KEY(user,pet));
    CREATE TABLE IF NOT EXISTS rpg_pet_collection(user TEXT PRIMARY KEY,pet TEXT NOT NULL,started INTEGER,revision INTEGER NOT NULL DEFAULT 0);''')

def owned(db,uid):
    keys={r[0] for r in db.execute('SELECT pet FROM rpg_pets WHERE user=?',(str(uid),))}
    return [p for p in CATALOG.values() if p.key in keys]

def state(db,uid):
    row=db.execute('SELECT pet,started,revision FROM rpg_pet_collection WHERE user=?',(str(uid),)).fetchone()
    return tuple(row) if row else (None,None,0)

def roll_drop(db,uid,is_exploration=False,rng=RNG):
    """Caller owns the victory transaction. Duplicate species/tier never reroll."""
    if rng.random() >= (.01 if is_exploration else .005): return None
    tier=rng.choices(range(3),weights=(80,17,3))[0]
    pet=CATALOG[f'{rng.choice(tuple(SPECIES))}_{tier+1}']
    if db.execute('INSERT OR IGNORE INTO rpg_pets VALUES(?,?)',(str(uid),pet.key)).rowcount:
        return pet
    return None

def send(db,uid,key,revision,now=None):
    uid=str(uid); now=int(time.time()) if now is None else int(now)
    with db:
        if key not in CATALOG or not db.execute('SELECT 1 FROM rpg_pets WHERE user=? AND pet=?',(uid,key)).fetchone(): return 'Pet indisponível.'
        from pet_market import locked
        if locked(db,uid,key): return 'Pet anunciado no mercado.'
        if not db.execute('SELECT 1 FROM rpg_profiles WHERE user=?',(uid,)).fetchone(): return 'Perfil inexistente.'
        db.execute('INSERT OR IGNORE INTO rpg_pet_collection(user,pet,started,revision) VALUES(?,?,NULL,0)',(uid,key))
        changed=db.execute('UPDATE rpg_pet_collection SET pet=?,started=?,revision=revision+1 WHERE user=? AND started IS NULL AND revision=?',(key,now,uid,revision)).rowcount
        return f'{CATALOG[key].name} enviado! Retorna em 6 horas.' if changed else 'Já existe uma coleta ou este painel está desatualizado.'

def claim(db,uid,revision,now=None):
    uid=str(uid); now=int(time.time()) if now is None else int(now)
    with db:
        key,started,current=state(db,uid)
        if started is None or current!=revision: return 'Nenhuma coleta disponível neste painel.'
        if now < started+DURATION: return 'A coleta ainda não terminou.'
        pet=CATALOG[key]
        if not db.execute('SELECT 1 FROM rpg_profiles WHERE user=?',(uid,)).fetchone(): return 'Perfil inexistente.'
        if not db.execute('UPDATE rpg_pet_collection SET started=NULL,revision=revision+1 WHERE user=? AND revision=? AND started=?',(uid,revision,started)).rowcount: return 'Coleta já resgatada.'
        if pet.species=='ganso':
            old,new=grant_xp(db,uid,pet.reward)
            return ('Nível máximo atingido; XP não acumulado.' if old>=70 else f'+{pet.reward} XP'+(f' · Nível {old} → {new}' if new>old else ''))
        if pet.species=='gato':
            db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(pet.reward,uid))
            return f'+{pet.reward} moedas'
        loot=exploration.drops(db,uid,HORSE_WEIGHTS[pet.tier],pet.reward)
        import gear
        lines=[f'{gear.CATALOG[item][0]} · {gear.RARITIES[rarity][1]}' + (' (pendente)' if not delivered else '') for item,rarity,delivered in loot]
        return '\n'.join(lines)+ ('\nUse #resgatarloot após liberar espaço.' if any(not x[2] for x in loot) else '')


def install(bot,db,ensure,panel,footer):
    import discord
    setup(db)
    class Inventory:
        def __init__(self,uid):
            self.uid=str(uid); self.selected=None; self.version=0
        def render(self,notice=''):
            self.version+=1; version=self.version
            from pet_market import locked
            pets=owned(db,self.uid); available=[p for p in pets if not locked(db,self.uid,p.key)]; keys={p.key for p in available}
            current,started,revision=state(db,self.uid)
            if self.selected not in keys: self.selected=current if current in keys else (available[0].key if available else None)
            now=int(time.time()); ready=started is not None and now>=started+DURATION
            v,c=panel('Companheiros do aventureiro')
            def add(s): c.add_item(discord.ui.TextDisplay(s))
            if started is not None:
                pet=CATALOG[current]; deadline=started+DURATION
                add(f'**Em coleta: {pet.name}**\n{pet.description}\n'+('✅ Pronto para resgatar!' if ready else f'Retorna <t:{deadline}:R> · <t:{deadline}:t>'))
            else: add('**Nenhum pet em coleta**\nSelecione um companheiro e envie-o por 6 horas.')
            if notice: add(notice)
            add(f'**Seus pets — {len(pets)}/9**')
            for pet in pets:
                c.add_item(discord.ui.Section(discord.ui.TextDisplay(f'{ICONS[pet.tier]} **{pet.name}**\n{pet.description}'+(' · Anunciado' if pet.key not in keys else '')),accessory=discord.ui.Thumbnail(pet.image)))
            if not pets: add('Você ainda não possui pets. Vença bosses ou explorações para encontrá-los.')
            async def authorized(i):
                if str(i.user.id)!=self.uid:
                    await i.response.send_message('Abra seu próprio inventário com #pet.',ephemeral=True); return False
                if version!=self.version:
                    await i.response.send_message('Painel desatualizado. Use #pet.',ephemeral=True); return False
                return True
            if available:
                selector=discord.ui.Select(placeholder='Selecionar pet',disabled=started is not None,options=[discord.SelectOption(label=p.name,value=p.key,description=p.description,default=p.key==(current if started is not None else self.selected)) for p in available])
                async def select(i):
                    if not await authorized(i): return
                    values=(i.data or {}).get('values',[])
                    if len(values)!=1 or values[0] not in keys: return await i.response.send_message('Pet inválido.',ephemeral=True)
                    self.selected=values[0]; await i.response.edit_message(view=self.render())
                selector.callback=select; c.add_item(discord.ui.ActionRow(selector))
            send_button=discord.ui.Button(label='Enviar pet',style=discord.ButtonStyle.success,disabled=not available or started is not None)
            claim_button=discord.ui.Button(label='Resgatar recompensas',style=discord.ButtonStyle.primary,disabled=not ready)
            async def dispatch(i):
                if not await authorized(i): return
                msg=send(db,self.uid,self.selected,revision); await i.response.edit_message(view=self.render(msg))
            async def redeem(i):
                if not await authorized(i): return
                msg=claim(db,self.uid,revision); await i.response.edit_message(view=self.render(msg))
            send_button.callback=dispatch; claim_button.callback=redeem
            c.add_item(discord.ui.ActionRow(send_button,claim_button)); footer(c)
            return v
    @bot.command(name='pet')
    async def pet(ctx):
        if await ensure(ctx): await ctx.send(view=Inventory(ctx.author.id).render(),allowed_mentions=discord.AllowedMentions.none())
