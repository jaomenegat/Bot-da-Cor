import discord
import time
import gear, market, trade
from discord.ext import commands

def install(bot,db,ensure,panel,footer):
    @bot.command(name='troca')
    async def troca(ctx,membro:discord.Member,oferece:int=None,recebe:int=0,moedas:int=0):
        if not await ensure(ctx): return
        a,b=str(ctx.author.id),str(membro.id)
        if oferece is None:
            if a==b or membro.bot: return await ctx.send('Destinatário inválido.')
            v,c=panel('Montar proposta de troca'); selected=[0,0]; deadline=time.monotonic()+180
            for index,uid in enumerate((a,b)):
                options=[discord.SelectOption(label='Nenhum item',value='0')]+[discord.SelectOption(label=f'{gear.CATALOG[r[1]][0]} · {gear.RARITIES[r[2]][1]} #{r[0]}',value=str(r[0])) for r in gear.items(db,uid) if not gear.locked(db,r[0]) and r[0] not in gear.loadout(db,uid).values()]
                sel=discord.ui.Select(placeholder='Seu item' if index==0 else 'Item solicitado',options=options)
                async def choose(i,sel=sel,index=index):
                    if str(i.user.id)!=a: return await i.response.send_message('Painel de outro jogador.',ephemeral=True)
                    selected[index]=int(sel.values[0]); await i.response.defer()
                sel.callback=choose; c.add_item(discord.ui.ActionRow(sel))
            class Coins(discord.ui.Modal,title='Finalizar proposta'):
                amount=discord.ui.TextInput(label='Moedas (negativo para receber)',default='0',max_length=10)
                async def on_submit(self,i):
                    if str(i.user.id)!=a or time.monotonic()>deadline: return await i.response.send_message('Proposta expirada.',ephemeral=True)
                    try: value=int(str(self.amount))
                    except ValueError: return await i.response.send_message('Valor inválido.',ephemeral=True)
                    await i.response.send_message('Enviando proposta.',ephemeral=True)
                    await troca.callback(ctx,membro,*selected,value)
            btn=discord.ui.Button(label='Revisar e enviar',style=discord.ButtonStyle.success)
            async def submit(i):
                if str(i.user.id)!=a: return await i.response.send_message('Painel de outro jogador.',ephemeral=True)
                await i.response.send_modal(Coins())
            btn.callback=submit; c.add_item(discord.ui.ActionRow(btn)); footer(c); return await ctx.send(view=v)
        if a==b or membro.bot or not 0<=oferece or not 0<=recebe or abs(moedas)>100000000 or not (oferece or recebe or moedas): return await ctx.send('Proposta inválida.')
        descriptions=[]
        for u,k in ((a,oferece),(b,recebe)):
            data=gear.info(db,u,k) if k else None
            if k and (not data or gear.locked(db,k) or k in gear.loadout(db,u).values()): return await ctx.send('Item indisponível.')
            descriptions.append(f'{data[0]} · {gear.RARITIES[data[4]][1]} · #{k}' if data else 'Nenhum item')
        v,c=panel('Proposta de troca'); c.add_item(discord.ui.TextDisplay(f'<@{a}> oferece: {descriptions[0]}\n<@{b}> oferece: {descriptions[1]}\nMoedas: {abs(moedas)} de <@{a if moedas>=0 else b}> para <@{b if moedas>=0 else a}>\nA proposta expira em 3 minutos.'))
        finished=False; deadline=time.monotonic()+180
        async def accept(i):
            nonlocal finished
            if str(i.user.id)!=b or finished or time.monotonic()>deadline: return await i.response.send_message('Proposta indisponível para você.',ephemeral=True)
            finished=True
            result=trade.exchange(db,a,b,oferece,recebe,moedas)
            await i.response.edit_message(view=panel(result)[0])
        async def cancel(i):
            nonlocal finished
            if str(i.user.id) not in (a,b) or finished: return await i.response.send_message('Proposta indisponível.',ephemeral=True)
            finished=True; await i.response.edit_message(view=panel('Troca cancelada')[0])
        yes=discord.ui.Button(label='Aceitar troca',style=discord.ButtonStyle.success); yes.callback=accept
        no=discord.ui.Button(label='Cancelar',style=discord.ButtonStyle.danger); no.callback=cancel
        c.add_item(discord.ui.ActionRow(yes,no)); footer(c); await ctx.send(view=v,allowed_mentions=discord.AllowedMentions.none())
    @bot.command(name='impostos')
    async def impostos(ctx):
        if str(ctx.author.id)!=market.OWNER: return await ctx.send('Comando exclusivo do beneficiário.')
        r=db.execute("SELECT count(*),coalesce(sum(tax),0) FROM rpg_market WHERE state='sold'").fetchone()
        v,c=panel('Impostos da guilda'); c.add_item(discord.ui.TextDisplay(f'**{r[1]} moedas arrecadadas**\n{r[0]} vendas concluídas')); footer(c); await ctx.send(view=v)
