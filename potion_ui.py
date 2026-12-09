"""Private, turn-bound selection of items already owned. No combat action consumed."""
import discord
from consumables import CATALOG, stock, short_description

async def open_menu(interaction, *, db, uid, player, effects, turn, valid, lock, target, refresh, drops=False, rewards=True, timeout=30, ephemeral=False):
    # Called with no lock held; the actual selection rechecks state under the combat lock.
    async with lock:
        if str(interaction.user.id)!=str(uid) or not valid():
            return await interaction.response.send_message('Turno expirado ou seleção inválida.',ephemeral=ephemeral)
        owned=stock(db,uid)
        if not owned: return await interaction.response.send_message('Você não possui consumíveis. Use #loja.',ephemeral=ephemeral)
        if not effects.ready(player,turn): return await interaction.response.send_message('Consumíveis em recarga.',ephemeral=ephemeral)
        # Target is supplied dynamically so an old camp target cannot be used after a new choice.
        def render(page):
            view=discord.ui.View(timeout=max(.1,timeout))
            candidates=[(item,owned[item.key]) for item in CATALOG.values() if item.key in owned]
            pages=(len(candidates)+24)//25
            visible=candidates[page*25:page*25+25]
            select=discord.ui.Select(placeholder='Escolher consumível',options=[discord.SelectOption(label=f'{item.name} · ×{qty}',value=item.key,description=short_description(item)[:100]) for item,qty in visible])
            async def selected(i):
                async with lock:
                    if str(i.user.id)!=str(uid) or not valid(): return await i.response.send_message('Turno expirado.',ephemeral=ephemeral)
                    values=(i.data or {}).get('values',[])
                    key=values[0] if len(values)==1 else None
                    if key not in {item.key for item,_ in visible}: return await i.response.send_message('Consumível inválido.',ephemeral=ephemeral)
                    ok,text=effects.use(db,uid,player,key,turn,target(),drops=drops,rewards=rewards)
                    if not ok: return await i.response.send_message(text,ephemeral=ephemeral)
                    view.stop()
                    await i.response.edit_message(content=text,view=None)
                    await refresh()
            select.callback=selected; view.add_item(select)
            for label,delta,disabled in [('◀',-1,page==0),('▶',1,page==pages-1)]:
                if pages<=1: break
                btn=discord.ui.Button(label=label,disabled=disabled,style=discord.ButtonStyle.secondary)
                async def navigate(i,d=delta):
                    async with lock:
                        if str(i.user.id)!=str(uid) or not valid(): return await i.response.send_message('Turno expirado.',ephemeral=ephemeral)
                        view.stop(); await i.response.edit_message(view=render(max(0,min(pages-1,page+d))))
                btn.callback=navigate; view.add_item(btn)
            return view
        await interaction.response.send_message('Escolha um consumível. Não ocupa a ação do turno. Para venenos no acampamento, selecione um inimigo antes.',view=render(0),ephemeral=ephemeral)
