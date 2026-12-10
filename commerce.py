import os
import discord
from discord.ext import tasks, commands
import gear, market, auction, notifications, pets, pet_market

BASE=os.getenv('RPG_ASSET_BASE','https://raw.githubusercontent.com/jaomenegat/Bot-da-Cor/main/assets').rstrip('/')
# Enable only after uploading verified game images.
IMAGES={x.strip() for x in os.getenv('RPG_WEAPON_IMAGES',','.join(gear.CATALOG)).split(',') if x.strip()}
def image(c,item):
    if item in IMAGES: c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(f'{BASE}/weapons/{item}.webp')))
def listing(c,item,body):
    text=discord.ui.TextDisplay(body)
    if item in IMAGES:
        c.add_item(discord.ui.Section(text,accessory=discord.ui.Thumbnail(f'{BASE}/weapons/{item}.webp')))
    else:
        c.add_item(text)
def describe(item,r):
    n,role,a,d=gear.CATALOG[item]; e,label=gear.RARITIES[r]
    return f'{e} **{n}** · {label}\n-# {role} · ATQ +{(a*(2+r)+1)//2} · DEF +{(d*(2+r)+1)//2}'

def install(bot,db,ensure,panel,footer):
    market.setup(db); auction.setup(db); pets.setup(db); pet_market.setup(db)
    db.execute('CREATE TABLE IF NOT EXISTS rpg_auction_panel(channel INTEGER PRIMARY KEY,message INTEGER)'); db.commit()
    @tasks.loop(seconds=30)
    async def clock():
        auction.tick(db)
        with db:
            market.expire(db); pet_market.expire(db)
        await notifications.deliver(bot,db)
        await sync_panel()
    @bot.listen('on_ready')
    async def commerce_ready():
        if not clock.is_running(): clock.start()
    def button(c,label,cb,style=discord.ButtonStyle.secondary):
        b=discord.ui.Button(label=label,style=style); b.callback=cb; c.add_item(discord.ui.ActionRow(b))
    async def auth(i,u):
        if str(i.user.id)==u: return True
        await i.response.send_message('Abra seu próprio painel.',ephemeral=True); return False
    def confirm(u,title,action):
        v,c=panel(title)
        async def yes(i):
            if await auth(i,u): await i.response.edit_message(view=panel(action())[0])
        async def no(i):
            if await auth(i,u): await i.response.edit_message(view=panel('Cancelado')[0])
        button(c,'Confirmar',yes,discord.ButtonStyle.success); button(c,'Cancelar',no); return v
    class Amount(discord.ui.Modal,title='Definir valor'):
        amount=discord.ui.TextInput(label='Moedas',max_length=9)
        def __init__(self,u,action): super().__init__(); self.u=u; self.action=action
        async def on_submit(self,i):
            if not await auth(i,self.u): return
            try: p=int(str(self.amount)); assert 1<=p<=100000000
            except (ValueError,AssertionError): return await i.response.send_message('Valor inválido.',ephemeral=True)
            await i.response.send_message(view=confirm(self.u,f'Confirmar {p} moedas?',lambda:self.action(p)),ephemeral=True)
    def browse(u,page=0,rarity=-1,own=False,role="all",kind="all",order="new"):
        with db: market.expire(db)
        rows=db.execute("SELECT m.*,g.item,g.rarity FROM rpg_market m JOIN rpg_gear_instances g ON g.id=m.instance WHERE m.state='active' AND (?=-1 OR g.rarity=?) AND (?=0 OR m.seller=?) ORDER BY m.id DESC",(rarity,rarity,int(own),u)).fetchall()
        rows=[r for r in rows if (role=='all' or gear.CATALOG[r['item']][1]==role) and (kind=='all' or r['item'].endswith(kind))]
        if order!='new': rows.sort(key=lambda r:r['price'],reverse=order=='high')
        v,c=panel('Meus anúncios' if own else 'Mercado da Guilda')
        pages=max(1,(len(rows)+4)//5)
        page=max(0,min(page,pages-1))
        c.add_item(discord.ui.TextDisplay(f'{len(rows)} anúncios · Página {page+1}/{pages}'))
        visible=rows[page*5:page*5+5]
        for index,r in enumerate(visible):
            if index: c.add_item(discord.ui.Separator())
            listing(c,r['item'],describe(r['item'],r['rarity'])+f"\n**{r['price']} moedas** · anúncio #{r['id']}\nVendedor: <@{r['seller']}>")
        if visible:
            actions=discord.ui.Select(placeholder='Comprar ou cancelar anúncio',options=[discord.SelectOption(label=f"{'Cancelar' if r['seller']==u else 'Comprar'} #{r['id']} · {gear.CATALOG[r['item']][0]}",value=str(r['id'])) for r in visible])
            async def choose_listing(i):
                if not await auth(i,u): return
                r=next(r for r in visible if str(r['id'])==actions.values[0])
                if r['seller']==u:
                    if market.cancel(db,u,r['id']): await i.response.edit_message(view=browse(u,page,rarity,own,role,kind,order))
                    else: await i.response.send_message('Anúncio indisponível.',ephemeral=True)
                else: await i.response.send_message(view=confirm(u,f"Comprar por {r['price']} moedas?",lambda:market.buy(db,u,r['id'])),ephemeral=True)
            actions.callback=choose_listing; c.add_item(discord.ui.ActionRow(actions))
        row=discord.ui.ActionRow()
        for label,delta in [('Anterior',-1),('Próximo',1),('Atualizar',0)]:
            b=discord.ui.Button(label=label)
            async def nav(i,d=delta):
                if await auth(i,u): await i.response.edit_message(view=browse(u,page+d,rarity,own,role,kind,order))
            b.callback=nav; row.add_item(b)
        sel=discord.ui.Select(placeholder='Filtrar raridade',options=[discord.SelectOption(label='Todas',value='-1')]+[discord.SelectOption(label=x[1],value=str(j)) for j,x in enumerate(gear.RARITIES)])
        async def filt(i):
            if await auth(i,u): await i.response.edit_message(view=browse(u,0,int(sel.values[0]),own,role,kind,order))
        sel.callback=filt; c.add_item(discord.ui.ActionRow(sel))
        for label,values,current,index in [('Função',[('Todas','all'),('DPS','DPS'),('Tank','Tank'),('Healer','Healer')],role,0),('Tipo',[('Todos','all'),('Pets','pets'),('Espada','sword'),('Lança','spear'),('Leque','fan'),('Mo Blade','blade'),('Lâminas duplas','twinblades'),('Dardo de corda','dart'),('Guarda-chuva','umbrella')],kind,1),('Preço',[('Recentes','new'),('Menor preço','low'),('Maior preço','high')],order,2)]:
            selector=discord.ui.Select(placeholder=label,options=[discord.SelectOption(label=l,value=x,default=x==current) for l,x in values])
            async def filter_extra(i,selector=selector,index=index):
                if await auth(i,u):
                    if index==1 and selector.values[0]=='pets': return await i.response.edit_message(view=browse_pets(u,own=own))
                    args=[role,kind,order]; args[index]=selector.values[0]
                    await i.response.edit_message(view=browse(u,0,rarity,own,*args))
            selector.callback=filter_extra; c.add_item(discord.ui.ActionRow(selector))
        async def mine(i):
            if await auth(i,u): await i.response.edit_message(view=browse(u,0,-1,not own))
        async def sell(i):
            if await auth(i,u): await i.response.send_message(view=sell_view(u),ephemeral=True)
        for label,callback in [('Todos anúncios' if own else 'Meus anúncios',mine),('Anunciar item',sell)]:
            b=discord.ui.Button(label=label); b.callback=callback; row.add_item(b)
        c.add_item(row); footer(c); return v
    def browse_pets(u,page=0,own=False,rarity=-1):
        with db: pet_market.expire(db)
        rows=db.execute("SELECT * FROM rpg_pet_market WHERE state='active' AND (?=0 OR seller=?) ORDER BY id DESC",(int(own),u)).fetchall()
        rows=[r for r in rows if r['pet'] in pets.CATALOG and (rarity==-1 or pets.CATALOG[r['pet']].tier==rarity)]
        pages=max(1,(len(rows)+4)//5); page=max(0,min(page,pages-1)); visible=rows[page*5:page*5+5]
        v,c=panel('Mercado de pets — Meus anúncios' if own else 'Mercado de pets')
        c.add_item(discord.ui.TextDisplay(f'{len(rows)} anúncios · Página {page+1}/{pages}'))
        for idx,r in enumerate(visible):
            if idx: c.add_item(discord.ui.Separator())
            pet=pets.CATALOG[r['pet']]
            c.add_item(discord.ui.Section(discord.ui.TextDisplay(f"{pets.ICONS[pet.tier]} **{pet.name}**\n{pet.description}\n**{r['price']} moedas** · anúncio P#{r['id']}\nVendedor: <@{r['seller']}>"),accessory=discord.ui.Thumbnail(pet.image)))
        if visible:
            selector=discord.ui.Select(placeholder='Comprar ou cancelar anúncio',options=[discord.SelectOption(label=f"{'Cancelar' if r['seller']==u else 'Comprar'} P#{r['id']} · {pets.CATALOG[r['pet']].name}",value=str(r['id'])) for r in visible])
            async def choose(i):
                if not await auth(i,u): return
                r=next((r for r in visible if str(r['id'])==selector.values[0]),None)
                if not r: return await i.response.send_message('Anúncio indisponível.',ephemeral=True)
                if r['seller']==u:
                    result=pet_market.cancel(db,u,r['id'])
                    if result=='Anúncio cancelado.': await i.response.edit_message(view=browse_pets(u,page,own,rarity))
                    else: await i.response.send_message(result,ephemeral=True)
                else: await i.response.send_message(view=confirm(u,f"Comprar {pets.CATALOG[r['pet']].name} por {r['price']} moedas?",lambda:pet_market.buy(db,u,r['id'])),ephemeral=True)
            selector.callback=choose; c.add_item(discord.ui.ActionRow(selector))
        filt=discord.ui.Select(placeholder='Filtrar raridade',options=[discord.SelectOption(label='Todas',value='-1',default=rarity==-1)]+[discord.SelectOption(label=name,value=str(j),default=rarity==j) for j,name in enumerate(pets.RARITIES)])
        async def filter_rarity(i):
            if await auth(i,u): await i.response.edit_message(view=browse_pets(u,0,own,int(filt.values[0])))
        filt.callback=filter_rarity; c.add_item(discord.ui.ActionRow(filt))
        row=discord.ui.ActionRow()
        for label,delta in [('Anterior',-1),('Próximo',1),('Atualizar',0)]:
            b=discord.ui.Button(label=label,disabled=(delta==-1 and page==0) or (delta==1 and page==pages-1))
            async def nav(i,d=delta):
                if await auth(i,u): await i.response.edit_message(view=browse_pets(u,page+d,own,rarity))
            b.callback=nav; row.add_item(b)
        async def mine(i):
            if await auth(i,u): await i.response.edit_message(view=browse_pets(u,0,not own,rarity))
        async def sell(i):
            if await auth(i,u): await i.response.send_message(view=sell_pet_view(u),ephemeral=True)
        for label,cb in [('Todos anúncios' if own else 'Meus anúncios',mine),('Anunciar pet',sell)]:
            b=discord.ui.Button(label=label); b.callback=cb; row.add_item(b)
        c.add_item(row)
        async def weapons(i):
            if await auth(i,u): await i.response.edit_message(view=browse(u,own=own))
        button(c,'Equipamentos',weapons,discord.ButtonStyle.primary)
        footer(c); return v
    def sell_pet_view(u):
        v,c=panel('Anunciar pet')
        available=[p for p in pets.owned(db,u) if not pet_market.locked(db,u,p.key) and not pet_market.collecting(db,u,p.key)]
        if not available:
            c.add_item(discord.ui.TextDisplay('Nenhum pet disponível. Pets anunciados ou em coleta não podem ser vendidos.')); footer(c); return v
        selector=discord.ui.Select(placeholder='Escolher pet',options=[discord.SelectOption(label=p.name,value=p.key,description=p.description) for p in available])
        async def choose(i):
            if await auth(i,u):
                key=selector.values[0]; await i.response.send_modal(Amount(u,lambda price:pet_market.list_pet(db,u,key,price)))
        selector.callback=choose; c.add_item(discord.ui.ActionRow(selector)); footer(c); return v
    def sell_view(u):
        v,c=panel('Anunciar equipamento'); rows=[r for r in gear.items(db,u) if r[0] not in gear.loadout(db,u).values() and not gear.locked(db,r[0])]
        if not rows: c.add_item(discord.ui.TextDisplay('Nenhum item disponível.')); return v
        sel=discord.ui.Select(placeholder='Escolher item',options=[discord.SelectOption(label=f'{gear.CATALOG[r[1]][0]} · {gear.RARITIES[r[2]][1]} #{r[0]}',value=str(r[0])) for r in rows])
        async def choose(i):
            if await auth(i,u):
                k=int(sel.values[0]); await i.response.send_modal(Amount(u,lambda p:market.list_item(db,u,k,p)))
        sel.callback=choose; c.add_item(discord.ui.ActionRow(sel)); return v
    def auction_view(u=None):
        auction.tick(db); r=db.execute('SELECT * FROM rpg_auction ORDER BY id DESC LIMIT 1').fetchone(); v,c=panel(f"Casa de Leilões #{r['id']}")
        c.add_item(discord.ui.TextDisplay(describe(r['item'],r['rarity'])+f"\nLance inicial: {r['initial']}\nLance atual: {r['bid']}\nPróximo mínimo: {auction.minimum(r)}\nMaior lance: "+(f"<@{r['winner']}>" if r['winner'] else 'Nenhum')+f"\nEncerra <t:{r['ends']}:R>")); image(c,r['item'])
        async def bid(i):
            if u is None or await auth(i,u):
                uid=str(i.user.id)
                if not db.execute('SELECT 1 FROM rpg_profiles WHERE user=?',(uid,)).fetchone(): return await i.response.send_message('Crie seu perfil primeiro.',ephemeral=True)
                await i.response.send_modal(Amount(uid,lambda p:auction.bid(db,uid,r['id'],p)))
        async def refresh(i):
            if u is None or await auth(i,u): await i.response.edit_message(view=auction_view(u))
        async def claim(i):
            if u is None or await auth(i,u): await i.response.send_message(f'{auction.claim(db,str(i.user.id))} item(ns) resgatado(s).',ephemeral=True)
        button(c,'Dar lance',bid,discord.ButtonStyle.success); button(c,'Atualizar',refresh); button(c,'Resgatar pendentes',claim); footer(c); return v
    last_panel={}
    async def sync_panel():
        r=db.execute('SELECT * FROM rpg_auction ORDER BY id DESC LIMIT 1').fetchone()
        if not r: return
        signature=(r['id'],r['bid'],r['ends'],r['winner'])
        for channel_id,message_id in db.execute('SELECT channel,message FROM rpg_auction_panel').fetchall():
            if last_panel.get(channel_id)==signature: continue
            try:
                channel=bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
                try: msg=await channel.fetch_message(message_id) if message_id else None
                except discord.NotFound: msg=None
                view=auction_view(); view.timeout=None
                # Refresh even after restart; callbacks registered by edit/send.
                if msg: await msg.edit(view=view,allowed_mentions=discord.AllowedMentions.none())
                else: msg=await channel.send(view=view,allowed_mentions=discord.AllowedMentions.none())
                with db: db.execute('UPDATE rpg_auction_panel SET message=? WHERE channel=?',(msg.id,channel_id))
                last_panel[channel_id]=signature
            except discord.HTTPException: continue
    @bot.command(name='leilaopainel')
    @commands.is_owner()
    async def leilaopainel(ctx):
        with db: db.execute('INSERT OR IGNORE INTO rpg_auction_panel VALUES(?,NULL)',(ctx.channel.id,))
        auction.tick(db); await sync_panel(); await ctx.send('Canal configurado para o painel de leilões.')
    @bot.command(name='mercado')
    async def mercado(ctx):
        if await ensure(ctx): await ctx.send(view=browse(str(ctx.author.id)),allowed_mentions=discord.AllowedMentions.none())
    @bot.command(name='vender')
    async def vender(ctx):
        if await ensure(ctx): await ctx.send(view=sell_view(str(ctx.author.id)))
    @bot.command(name='leilao')
    async def leilao(ctx):
        if await ensure(ctx): await ctx.send(view=auction_view(str(ctx.author.id)),allowed_mentions=discord.AllowedMentions.none())
    @bot.command(name='comerciohistorico')
    async def history(ctx):
        if not await ensure(ctx): return
        u=str(ctx.author.id); v,c=panel('Histórico comercial'); rows=db.execute("SELECT * FROM rpg_market WHERE state='sold' AND (seller=? OR buyer=? OR ?=?) ORDER BY id DESC LIMIT 10",(u,u,u,market.OWNER)).fetchall(); c.add_item(discord.ui.TextDisplay('\n'.join(f"Venda #{r['id']} · {r['price']} moedas · imposto {r['tax']}" for r in rows) or 'Sem vendas.')); bids=db.execute('SELECT * FROM rpg_bids WHERE user=? ORDER BY id DESC LIMIT 10',(u,)).fetchall(); c.add_item(discord.ui.TextDisplay('**Seus lances**\n'+('\n'.join(f"Leilão #{r['auction']} · {r['amount']} moedas" for r in bids) or 'Nenhum'))); pet_rows=db.execute("SELECT * FROM rpg_pet_market WHERE state='sold' AND (seller=? OR buyer=? OR ?=?) ORDER BY id DESC LIMIT 10",(u,u,u,market.OWNER)).fetchall(); c.add_item(discord.ui.TextDisplay('**Vendas de pets**\n'+('\n'.join(f"Venda P#{r['id']} · {pets.CATALOG[r['pet']].name} · {r['price']} moedas · imposto {r['tax']}" for r in pet_rows) or 'Nenhuma'))); footer(c); await ctx.send(view=v)
