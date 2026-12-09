"""Independent shop panel. Existing market, gear and auction are untouched."""
import asyncio
import os
import uuid
import discord
import consumables as items

PAGE_SIZE=4
QUANTITIES=(1,2,3,5,10,20)


def install(bot,db,ensure,panel,footer):
    items.setup(db)
    class Shop:
        def __init__(self,uid):
            self.uid=str(uid); self.tier=1; self.page=0; self.owned=False
            self.selected=None; self.quantity=1; self.version=0; self.view=None; self.lock=asyncio.Lock()

        def render(self,notice=None):
            self.version+=1; version=self.version
            previous=self.view
            v,c=panel('Meus consumíveis' if self.owned else 'Jianghu Merchant · Loja'); self.view=v
            if previous: previous.stop()
            def add(text): c.add_item(discord.ui.TextDisplay(text))
            def sep(): c.add_item(discord.ui.Separator())
            banner=os.getenv('RPG_SHOP_BANNER','')
            if banner.startswith('https://') and not self.owned: c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(banner)))
            owned=items.stock(db,self.uid); balance=items.balance(db,self.uid)
            add(f'**Saldo: {balance} moedas**')
            if notice: add(notice)
            catalog=[x for x in items.CATALOG.values() if x.tier==self.tier and (not self.owned or owned.get(x.key,0)>0)]
            pages=max(1,(len(catalog)+PAGE_SIZE-1)//PAGE_SIZE); self.page=max(0,min(self.page,pages-1))
            visible=catalog[self.page*PAGE_SIZE:(self.page+1)*PAGE_SIZE]
            if self.selected not in {x.key for x in visible}: self.selected=None; self.quantity=1
            sep()
            for item in visible:
                add(f'**{item.name}** · '+(f'**×{owned.get(item.key,0)}**' if self.owned else f'**{item.price} moedas**')+f'\n{item.description}'+(' · indisponível: inimigos sem cura' if item.kind=='ruin' else ''))
            if not visible: add('Nenhum consumível encontrado.')
            async def authorized(i):
                if str(i.user.id)!=self.uid:
                    await i.response.send_message('Abra sua própria loja com #loja.',ephemeral=True); return False
                if version!=self.version:
                    await i.response.send_message('Painel desatualizado. Use os controles atuais.',ephemeral=True); return False
                return True
            async def change(i,fn):
                async with self.lock:
                    if not await authorized(i): return
                    fn(); await i.response.edit_message(view=self.render())
            def selection(placeholder,choices,current,handler):
                sel=discord.ui.Select(placeholder=placeholder,options=[discord.SelectOption(label=label,value=str(value),default=value==current) for label,value in choices])
                async def select(i):
                    values=(i.data or {}).get('values',[])
                    choice=next((value for _,value in choices if values==[str(value)]),None)
                    if choice is None: return await i.response.send_message('Opção inválida.',ephemeral=True)
                    await change(i,lambda:handler(choice))
                sel.callback=select; c.add_item(discord.ui.ActionRow(sel))
            def filter_tier(x): self.tier=x; self.page=0; self.selected=None
            sep()
            selection('Nível',[(f'Consumíveis — Nível {r}',i) for i,r in enumerate(items.ROMAN,1)],self.tier,filter_tier)
            if visible and not self.owned:
                def select_item(x): self.selected=x; self.quantity=1
                selection('Escolher consumível',[(x.name,x.key) for x in visible],self.selected,select_item)
                if self.selected:
                    selection('Quantidade',[(str(x),x) for x in QUANTITIES],self.quantity,lambda x:setattr(self,'quantity',x))
                    item=items.CATALOG[self.selected]; quantity=self.quantity; total=quantity*item.price; token=uuid.uuid4().hex
                    add(f'**Compra:** {quantity}× {item.name} · **{total} moedas**')
                    buy_button=discord.ui.Button(label='Comprar',style=discord.ButtonStyle.success,disabled=total>balance or item.kind=='ruin')
                    if item.kind=='ruin': add('-# Compra desabilitada: os inimigos atuais não se curam.')
                    async def buy(i):
                        async with self.lock:
                            if not await authorized(i): return
                            if item.kind=='ruin': return await i.response.send_message('Consumível indisponível no combate atual.',ephemeral=True)
                            # Version check rejects stale/repeated clicks; DB token is a second guard.
                            ok,text=items.buy(db,self.uid,item.key,quantity,token)
                            self.selected=None; self.quantity=1
                            await i.response.edit_message(view=self.render(text))
                    buy_button.callback=buy; c.add_item(discord.ui.ActionRow(buy_button))
            row=discord.ui.ActionRow()
            for label,delta,disabled in [('◀',-1,self.page==0),('▶',1,self.page>=pages-1)]:
                b=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary,disabled=disabled)
                def move(d): self.page+=d; self.selected=None
                async def nav(i,d=delta): await change(i,lambda:move(d))
                b.callback=nav; row.add_item(b)
                if delta==-1: row.add_item(discord.ui.Button(label=f'{self.page+1}/{pages}',style=discord.ButtonStyle.secondary,disabled=True))
            toggle=discord.ui.Button(label='Voltar à loja' if self.owned else 'Meus consumíveis',style=discord.ButtonStyle.primary)
            def switch(): self.owned=not self.owned; self.page=0; self.tier=1; self.selected=None
            async def mine(i): await change(i,switch)
            toggle.callback=mine; row.add_item(toggle); c.add_item(row); footer(c)
            return v

    @bot.command(name='loja')
    async def loja(ctx):
        if await ensure(ctx): await ctx.send(view=Shop(ctx.author.id).render(),allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name='consumiveis')
    async def consumiveis(ctx):
        if await ensure(ctx):
            session=Shop(ctx.author.id); session.owned=True
            await ctx.send(view=session.render(),allowed_mentions=discord.AllowedMentions.none())
