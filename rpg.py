"""RPG independente. URLs de retratos configuráveis, sem cópias por jogador."""
import os
import gear
from progression import required, unlock, MAX_LEVEL
from bosses import NORMAL
from economy import today, week_now
import discord
from discord.ext import commands

STARTERS = {'sword':'Espadachim','martial':'Artista marcial','wanderer':'Andarilho'}

ASSET_BASE = os.getenv('RPG_ASSET_BASE', 'https://raw.githubusercontent.com/jaomenegat/Bot-da-Cor/main/assets').rstrip('/')
PORTRAIT_FILES = {'sword':'espadachim.webp','martial':'artista_marcial.webp','wanderer':'andarilho.webp'}

def install_rpg(bot,db):
    db.executescript('''CREATE TABLE IF NOT EXISTS rpg_profiles(user TEXT PRIMARY KEY,name TEXT NOT NULL,level INTEGER NOT NULL DEFAULT 1,xp INTEGER NOT NULL DEFAULT 0,coins INTEGER NOT NULL DEFAULT 0,hp INTEGER NOT NULL DEFAULT 100,attack INTEGER NOT NULL DEFAULT 10,defense INTEGER NOT NULL DEFAULT 5);
    CREATE TABLE IF NOT EXISTS rpg_items(id TEXT PRIMARY KEY,name TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS rpg_inventory(user TEXT,item TEXT,quantity INTEGER NOT NULL CHECK(quantity>0),PRIMARY KEY(user,item));
    CREATE TABLE IF NOT EXISTS rpg_portraits(id TEXT PRIMARY KEY,name TEXT NOT NULL,url TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS rpg_portrait_unlocks(user TEXT,portrait TEXT,PRIMARY KEY(user,portrait));
    CREATE TABLE IF NOT EXISTS rpg_portrait_equipped(user TEXT PRIMARY KEY,portrait TEXT NOT NULL);''')
    with db:
        db.executemany('INSERT OR IGNORE INTO rpg_portraits(id,name) VALUES(?,?)',STARTERS.items())
        db.executemany("UPDATE rpg_portraits SET url=? WHERE id=? AND url=''", [(f'{ASSET_BASE}/portraits/{filename}', key) for key,filename in PORTRAIT_FILES.items()])
    gear.setup(db)
    def profile(uid):
        return db.execute('SELECT * FROM rpg_profiles WHERE user=?',(str(uid),)).fetchone()
    def equipped(uid):
        r=db.execute('SELECT portrait FROM rpg_portrait_equipped WHERE user=?',(str(uid),)).fetchone()
        return r[0] if r else 'sword'
    def portraits(uid):
        return db.execute('SELECT * FROM rpg_portraits WHERE id IN (?,?,?) OR id IN (SELECT portrait FROM rpg_portrait_unlocks WHERE user=?) ORDER BY id',(*STARTERS,str(uid))).fetchall()
    def panel(title):
        v=discord.ui.LayoutView(timeout=180); c=discord.ui.Container(accent_colour=0xbd303b); c.add_item(discord.ui.TextDisplay('## '+title)); c.add_item(discord.ui.Separator()); v.add_item(c); return v,c
    def footer(c): c.add_item(discord.ui.TextDisplay('-# Guild Manager • RPG v1.0'))
    async def refresh(message,member):
        if message:
            try: await message.edit(view=profile_view(member,True),allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException: pass
    class Rename(discord.ui.Modal,title='Personalizar personagem'):
        name=discord.ui.TextInput(label='Nome do personagem',min_length=2,max_length=32)
        def __init__(self,member,message):
            super().__init__(); self.member=member; self.message=message; self.name.default=profile(member.id)['name']
        async def on_submit(self,i):
            name=str(self.name).strip()
            if i.user.id!=self.member.id or len(name)<2 or '\n' in name: return await i.response.send_message('Nome inválido.',ephemeral=True)
            with db: db.execute('UPDATE rpg_profiles SET name=? WHERE user=?',(name,str(i.user.id)))
            await i.response.send_message('Nome atualizado!',ephemeral=True)
            await refresh(self.message,self.member)
    def collection(member,message,index=0):
        items=portraits(member.id); index=index%len(items); p=items[index]
        v,c=panel('Coleção de retratos')
        c.add_item(discord.ui.TextDisplay(f"**{p['name']}** • {index+1}/{len(items)}\n"+('Equipado' if equipped(member.id)==p['id'] else 'Disponível')))
        if p['url']: c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(p['url'])))
        else: c.add_item(discord.ui.TextDisplay('Imagem ainda não configurada.'))
        row=discord.ui.ActionRow()
        for label,delta in [('Anterior',-1),('Próximo',1)]:
            b=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary)
            async def navigate(i,d=delta):
                if i.user.id!=member.id: return await i.response.send_message('Coleção privada.',ephemeral=True)
                await i.response.edit_message(view=collection(member,message,index+d))
            b.callback=navigate; row.add_item(b)
        b=discord.ui.Button(label='Equipar',style=discord.ButtonStyle.success,disabled=equipped(member.id)==p['id'])
        async def equip(i):
            if i.user.id!=member.id or p['id'] not in {r['id'] for r in portraits(member.id)}: return await i.response.send_message('Retrato indisponível.',ephemeral=True)
            with db: db.execute('INSERT INTO rpg_portrait_equipped VALUES(?,?) ON CONFLICT(user) DO UPDATE SET portrait=excluded.portrait',(str(member.id),p['id']))
            await i.response.edit_message(view=collection(member,message,index)); await refresh(message,member)
        b.callback=equip; row.add_item(b); c.add_item(row); footer(c); return v
    def profile_view(member,own=False):
        p=profile(member.id); name=discord.utils.escape_mentions(discord.utils.escape_markdown(p['name'])); target=required(p['level']); filled=max(0,min(10,p['xp']*10//max(1,target)))
        weapons=gear.loadout(db,str(member.id)); bonuses=[gear.info(db,str(member.id),k) for k in weapons.values()]; attack=p['attack']+sum(x[2] for x in bonuses); defense=p['defense']+sum(x[3] for x in bonuses); role=gear.info(db,str(member.id),weapons[1])[1] if 1 in weapons else 'não definida'
        portrait=db.execute('SELECT * FROM rpg_portraits WHERE id=?',(equipped(member.id),)).fetchone()
        v,c=panel('Perfil do aventureiro')
        n=max(0,p['level']-1)
        stats={'Tank':(450,30,30),'DPS':(280,55,8),'Healer':(300,25,10)}
        hp,atk,df=stats.get(role,(100,10,5)); a=sum(x[2] for x in bonuses if x); d=sum(x[3] for x in bonuses if x)
        next_boss=next((b for b in NORMAL if unlock(b)>p['level']),None)
        xp_text='Nível máximo' if p['level']>=MAX_LEVEL else f"{p['xp']}/{target} XP · {p['xp']*100//target}%\n"+'🟨'*filled+'⬛'*(10-filled)
        body=f"**{name}**\n**Nível {p['level']}** · {xp_text}\n\n**Vida máxima:** {hp+5*n}\n**Ataque:** {atk+3*a+n} • **Defesa:** {df+2*d+n}\n**Cura:** {35+2*a+n}\n**Moedas:** {p['coins']}\n**Função:** {role}\n**Retrato:** {portrait['name'] if portrait else 'Espadachim'}\n\n**Expedições:** {sum(p['level']>=unlock(b) for b in NORMAL)}/{len(NORMAL)} desbloqueadas\n"+(f'🔒 Próximo: {next_boss.name} · Nv. {unlock(next_boss)}' if next_boss else 'Todas desbloqueadas')

        if portrait and portrait['url']: c.add_item(discord.ui.Section(discord.ui.TextDisplay(body),accessory=discord.ui.Thumbnail(portrait['url'])))
        else: c.add_item(discord.ui.TextDisplay(body))
        if own:
            row=discord.ui.ActionRow(); b=discord.ui.Button(label='Personalizar',style=discord.ButtonStyle.primary)
            async def rename(i):
                if i.user.id!=member.id: return await i.response.send_message('Este perfil não é seu.',ephemeral=True)
                await i.response.send_modal(Rename(member,i.message))
            b.callback=rename; row.add_item(b); b=discord.ui.Button(label='Retratos',style=discord.ButtonStyle.secondary)
            async def open_collection(i):
                if i.user.id!=member.id: return await i.response.send_message('Este perfil não é seu.',ephemeral=True)
                await i.response.send_message(view=collection(member,i.message),ephemeral=True)
            b.callback=open_collection; row.add_item(b); c.add_item(row)
        footer(c); return v
    @bot.command(name='perfil')
    async def perfil(ctx,membro:discord.Member=None):
        m=membro or ctx.author
        if m.bot: return await ctx.send('Bots não possuem personagem.')
        if not profile(m.id):
            if m.id!=ctx.author.id: return await ctx.send('Este membro ainda não criou um personagem.')
            with db: db.execute('INSERT OR IGNORE INTO rpg_profiles(user,name) VALUES(?,?)',(str(m.id),m.display_name[:32]))
        await ctx.send(view=profile_view(m,m.id==ctx.author.id),allowed_mentions=discord.AllowedMentions.none())
    async def ensure(ctx):
        if not profile(ctx.author.id):
            await ctx.send('Crie seu personagem com #perfil primeiro.'); return False
        return True
    @bot.command(name='carteira')
    async def carteira(ctx):
        if not await ensure(ctx): return
        uid=str(ctx.author.id); p=profile(uid); w=week_now()
        pending=db.execute('SELECT COALESCE(SUM(100*(s.sat+s.sun)),0) FROM signups s JOIN events e ON e.id=s.event WHERE e.week=? AND s.user=? AND e.message IS NOT NULL',(w,uid)).fetchone()[0]
        v,c=panel('Carteira do aventureiro'); c.add_item(discord.ui.TextDisplay(f"### 🪙 {p['coins']} moedas\nSaldo disponível\n\n**Recompensas pendentes**\nGvG: {pending} moedas\nPagamento na próxima segunda, às 00h01 (Brasília)."))
        rows=db.execute('SELECT week,amount FROM rpg_rewards WHERE user=? ORDER BY week DESC LIMIT 5',(uid,)).fetchall()
        if rows: c.add_item(discord.ui.TextDisplay('**Últimos pagamentos GvG**\n'+'\n'.join(f'{r[0]}: +{r[1]}' for r in rows)))
        footer(c); await ctx.send(view=v)
    @bot.command(name='daily')
    async def daily(ctx):
        if not await ensure(ctx): return
        uid=str(ctx.author.id); day=today().isoformat()
        with db:
            changed=db.execute('INSERT INTO rpg_daily VALUES(?,?) ON CONFLICT(user) DO UPDATE SET day=excluded.day WHERE rpg_daily.day<excluded.day',(uid,day)).rowcount
            if changed: db.execute('UPDATE rpg_profiles SET coins=coins+25 WHERE user=?',(uid,))
        await ctx.send('Você recebeu 25 moedas!' if changed else 'Recompensa diária já resgatada.')
    def inventory_view(member, equipment=False):
        uid=str(member.id); rows=gear.items(db,uid); slots=gear.loadout(db,uid)
        v,c=panel('Arsenal do aventureiro' if equipment else 'Inventário do aventureiro')
        c.add_item(discord.ui.TextDisplay(f"**{len(rows)}/20 espaços ocupados**\n"+'■'*len(rows)+'□'*(20-len(rows))))
        c.add_item(discord.ui.Separator())
        def describe(k):
            n,role,a,d,r=gear.info(db,uid,k); emoji,rarity=gear.RARITIES[r]
            return f'{emoji} **{n}** · {rarity}\n-# {role} · ATQ +{a} · DEF +{d} · #{k}'+(' · Anunciado' if gear.locked(db,k) else '')
        for slot in (1,2):
            k=slots.get(slot); c.add_item(discord.ui.TextDisplay(f'**Arma {slot}**\n'+(describe(k) if k else 'Não equipada')))
        c.add_item(discord.ui.Separator())
        c.add_item(discord.ui.TextDisplay('**Mochila**\n'+('\n'.join(describe(r[0]) for r in rows if r[0] not in slots.values()) or 'Nenhum item na mochila.')))
        async def authorized(i):
            if i.user.id==member.id: return True
            await i.response.send_message('Este inventário não é seu.',ephemeral=True); return False
        if not gear.claimed(db,uid):
            claim=discord.ui.Button(label='Resgatar kit inicial',style=discord.ButtonStyle.success)
            async def claim_cb(i):
                if not await authorized(i): return
                if not gear.starter(db,uid): return await i.response.send_message('Kit já resgatado ou mochila cheia.',ephemeral=True)
                await i.response.edit_message(view=inventory_view(member,equipment))
            claim.callback=claim_cb; c.add_item(discord.ui.ActionRow(claim))
        options=[discord.SelectOption(label=f'{gear.CATALOG[r[1]][0]} · {gear.RARITIES[r[2]][1]} #{r[0]}',value=str(r[0])) for r in rows if not gear.locked(db,r[0])]
        if options:
            for slot in (1,2):
                select=discord.ui.Select(placeholder=f'Equipar arma {slot}',options=options+[discord.SelectOption(label='Desequipar',value='none')])
                async def choose(i,slot=slot,select=select):
                    if not await authorized(i): return
                    if select.values[0]=='none': gear.unequip(db,uid,slot)
                    elif not gear.equip(db,uid,slot,int(select.values[0])): return await i.response.send_message('Arma indisponível.',ephemeral=True)
                    await i.response.edit_message(view=inventory_view(member,equipment))
                select.callback=choose; c.add_item(discord.ui.ActionRow(select))
            available=[o for o in options if int(o.value) not in slots.values()]
            if available:
                select=discord.ui.Select(placeholder='Descartar item',options=available)
                async def choose_discard(i):
                    if not await authorized(i): return
                    k=int(select.values[0]); data=gear.info(db,uid,k)
                    if not data or k in gear.loadout(db,uid).values(): return await i.response.send_message('Item indisponível ou equipado.',ephemeral=True)
                    original=i.message; confirm,cc=panel('Descartar equipamento'); cc.add_item(discord.ui.TextDisplay(describe(k)+'\n\nEsta ação é irreversível.'))
                    yes=discord.ui.Button(label='Descartar',style=discord.ButtonStyle.danger); no=discord.ui.Button(label='Cancelar',style=discord.ButtonStyle.secondary)
                    async def finish(j):
                        if not await authorized(j): return
                        ok=gear.discard(db,uid,k)
                        result,rc=panel('Item descartado' if ok else 'Item indisponível ou equipado'); await j.response.edit_message(view=result)
                        try: await original.edit(view=inventory_view(member,equipment))
                        except discord.HTTPException: pass
                    async def cancel(j):
                        if await authorized(j): await j.response.edit_message(view=panel('Descarte cancelado')[0])
                    yes.callback=finish; no.callback=cancel; cc.add_item(discord.ui.ActionRow(yes,no)); footer(cc)
                    await i.response.send_message(view=confirm,ephemeral=True)
                select.callback=choose_discard; c.add_item(discord.ui.ActionRow(select))
        footer(c); return v
    @bot.command(name='inventario')
    async def inventario(ctx):
        if await ensure(ctx): await ctx.send(view=inventory_view(ctx.author))
    @bot.command(name='equipamentos')
    async def equipamentos(ctx):
        if await ensure(ctx): await ctx.send(view=inventory_view(ctx.author,True))
    @bot.command(name='ranking')
    async def ranking(ctx):
        rows=db.execute('SELECT name,level,xp FROM rpg_profiles ORDER BY level DESC,xp DESC,user LIMIT 10').fetchall()
        v,c=panel('Ranking de aventureiros'); c.add_item(discord.ui.TextDisplay('\n'.join(f"{i}. {discord.utils.escape_mentions(discord.utils.escape_markdown(r[0]))} — Nível {r[1]} • {r[2]} XP" for i,r in enumerate(rows,1)) or 'Sem personagens.')); footer(c); await ctx.send(view=v,allowed_mentions=discord.AllowedMentions.none())
    GUIDE = [('Primeiros passos', '**Comece aqui**\n1. `#perfil` — crie seu personagem.\n2. `#equipamentos` — resgate o kit inicial e equipe duas armas.\n3. `#treino` — pratique sem riscos.\n4. `#boss 1` — abra sua primeira expedição.\n\n`#perfil @membro` consulta outro personagem. Personalize nome e retrato no perfil.'), ('Combate e expedições', '`#treino` — treino solo com aliados simulados.\n`#grupo` — treino cooperativo de 2 a 10 jogadores.\n`#boss` — catálogo e níveis exigidos.\n`#boss número` — abra uma expedição.\n\nTurnos de 30 segundos. Escolha sua ação em privado. Treinos não dão recompensas. Qualquer nível pode entrar em uma expedição aberta.'), ('Armas e raridades', '`#inventario` — veja seus itens (20 espaços).\n`#equipamentos` — equipe, desequipe ou descarte armas.\nA arma principal define sua classe; ambas somam atributos.\n\n**Raridades:** Comum, Incomum, Raro, Épico, Lendário e Mítico.\nArmas lendárias e míticas na posição principal concedem passivas; míticas também concedem uma habilidade especial.'), ('Classes e habilidades', '**Tank:** provocação e proteção da equipe.\n**DPS:** dano, vulnerabilidade e execução.\n**Healer:** cura direcionada, cura coletiva, purificação e escudo.\n\nTodas as classes podem atacar e defender. Habilidades especiais possuem recarga em turnos, sem energia. Consulte as descrições no menu de combate.'), ('Economia e comércio', '`#daily` — 25 moedas por dia.\n`#carteira` — saldo e pagamentos GvG.\n`#mercado` — consulte anúncios.\n`#vender` — anuncie itens (taxa de 10%).\n`#leilao` — lances e resgates pendentes.\n`#troca @membro` — proposta de troca.\n`#comerciohistorico` — histórico.\nAvisos de comércio são enviados por DM quando possível.'), ('Progressão', '`#perfil` — nível, XP e atributos.\n`#ranking` — classificação.\n`#boss` — desbloqueios.\nVitórias concedem XP, moedas e armas se houver espaço. Nível máximo 70. Phantoms dão recompensas superiores.'), ('GvG', '`#carteira` — consulte pagamentos.\nInscrições de GvG rendem 100 moedas por dia inscrito, pagas na segunda seguinte, às 00h01, conforme o registro válido.')]
    GUIDE = list(GUIDE) + [('Missões diárias', '`#missoes` — veja três objetivos diários e resgate moedas. Renovação às 00h de Brasília. Apenas expedições vitoriosas contam.')]
    def guide_view(owner, page=0):
        v,c=panel('Guia do Aventureiro')
        c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(f'{ASSET_BASE}/banners/guia.webp')))
        c.add_item(discord.ui.TextDisplay('Escolha uma categoria para aprender a jogar.'))
        sel=discord.ui.Select(placeholder='Escolher categoria',options=[discord.SelectOption(label=title,value=str(j),default=j==page) for j,(title,_) in enumerate(GUIDE)])
        async def navigate(i):
            if i.user.id!=owner:
                return await i.response.send_message(view=guide_view(i.user.id,int(sel.values[0])),ephemeral=True)
            await i.response.edit_message(view=guide_view(owner,int(sel.values[0])))
        sel.callback=navigate
        c.add_item(discord.ui.ActionRow(sel))
        c.add_item(discord.ui.Separator())
        title,body=GUIDE[page]
        if page==2:
            body+='\n\n**Catálogo de armas**\n'+'\n'.join(f'{n} — {role} · +{a} ATQ / +{d} DEF' for n,role,a,d in gear.CATALOG.values())
        c.add_item(discord.ui.TextDisplay('### '+title+'\n'+body))
        footer(c)
        return v
    @bot.command(name='ajuda')
    async def ajuda(ctx):
        await ctx.send(view=guide_view(ctx.author.id),allowed_mentions=discord.AllowedMentions.none())
    @bot.command(name='retratoimagem',hidden=True)
    @commands.is_owner()
    async def retratoimagem(ctx,retrato:str,url:str):
        if retrato not in STARTERS or not url.startswith('https://'): return await ctx.send('Use #retratoimagem sword|martial|wanderer URL_HTTPS')
        with db: db.execute('UPDATE rpg_portraits SET url=? WHERE id=?',(url,retrato))
        await ctx.send('Imagem configurada.')

    from missions import install as install_missions
    install_missions(bot,db,ensure,panel,footer)

    from commerce import install
    install(bot,db,ensure,panel,footer)

    from expansion import install as install_expansion
    install_expansion(bot,db,ensure,panel,footer)

    from combat_ui import install as install_combat
    install_combat(bot,db,ensure,panel,footer)
