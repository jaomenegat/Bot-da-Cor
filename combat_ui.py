import discord
import gear
from progression import boost, level_of
from combat import Battle,Fighter,SKILLS

SKILL_DESCRIPTIONS = {'basic': 'Causa 100% do ATQ. Sem recarga.', 'defend': 'Reduz o dano recebido em 50% neste turno.', 'taunt': 'Força o inimigo a atacar você por 2 turnos. Recarga: 3.', 'guard': 'Reduz o dano recebido pela equipe em 40% neste turno. Recarga: 3.', 'fort': 'Reduz seu dano recebido em 70% por 2 turnos. Recarga: 4.', 'smash': 'Causa 500% do ATQ. Bloqueia habilidades por 2 turnos. Recarga: 5.', 'precise': 'Causa 180% do ATQ. Recarga: 1 turno.', 'expose': 'Causa 120% do ATQ e aumenta dano recebido pelo inimigo em 15% por 2 turnos. Recarga: 4.', 'focus': 'Eleva a chance de crítico de 10% para 40% por 2 turnos. Recarga: 4.', 'execute': 'Causa 300% do ATQ, ou 450% se o inimigo tiver até 20% de HP. Recarga: 5.', 'heal': 'Cura o aliado selecionado em 200% da potência de cura. Recarga: 1.', 'group': 'Cura todos os aliados vivos em 100% da potência de cura. Recarga: 3.', 'cleanse': 'Remove veneno dos aliados vivos e cura 1/3 da potência de cura. Recarga: 4.', 'shield': 'Escudo coletivo de 150% da potência de cura por 2 turnos. Recarga: 5.'}

def install(bot,db,ensure,panel,footer):
    active={}
    from coop import install as install_coop
    group_members=install_coop(bot,db,ensure,panel,SKILL_DESCRIPTIONS,active)
    @bot.command(name='treino')
    async def treino(ctx):
        if not await ensure(ctx): return
        uid=str(ctx.author.id)
        if ctx.author.id in group_members: return await ctx.send("Você já está em um grupo.")
        if uid in active: return await ctx.send('Você já tem um treino ativo. Use o painel ou aguarde expirar.')
        slots=gear.loadout(db,uid); primary=gear.info(db,uid,slots[1]) if 1 in slots else None
        if not primary: return await ctx.send('Equipe uma arma primária com #equipamentos.')
        data=[gear.info(db,uid,k) for k in slots.values()]; role=primary[1]; a=sum(x[2] for x in data if x); d=sum(x[3] for x in data if x)
        player=Fighter('Você',role,{'Tank':30,'DPS':55,'Healer':25}[role]+a*3,{'Tank':30,'DPS':8,'Healer':10}[role]+d*2,{'Tank':450,'DPS':280,'Healer':300}[role],35+a*2)
        player.rarity=primary[4]; boost(player,level_of(db,uid))
        team=[player]+[Fighter('Aliado '+r,r,35 if r=='DPS' else 20,30 if r=='Tank' else 8,400 if r=='Tank' else 280,35) for r in ('Tank','DPS','Healer') if r!=role]
        battle=Battle(team); active[uid]=battle; message=None
        def render():
            v,c=panel('Treinamento de combate'); v.timeout=180
            target=battle.target(); status=('Vitória!' if not battle.hp else 'Treino encerrado') if battle.done else f'Turno {battle.turn} · Alvo previsto: {target.name if target else "—"}'
            def bar(hp, maximum, enemy=False):
                filled = min(10, max(0, (hp * 10 + maximum - 1) // maximum))
                color = '🟥' if enemy or hp * 4 <= maximum else '🟨' if hp * 2 <= maximum else '🟩'
                return color * filled + '⬛' * (10 - filled)
            def add(text):
                c.add_item(discord.ui.TextDisplay(text))
            def sep():
                c.add_item(discord.ui.Separator())
            add(f'**{status}**')
            add(f'### Inimigo de treinamento\n{bar(battle.hp,battle.maximum,True)}\n**{battle.hp:,} / {battle.maximum:,} HP** · {battle.hp*100//battle.maximum}%'.replace(',', '.'))
            if not battle.done:
                taunted = target is not None and battle.taunt is target and battle.until >= battle.turn
                add(f'🎯 **Alvo previsto:** {target.name if target else "—"}\n-# '+('Provocação ativa' if taunted else 'Nenhuma provocação ativa'))
            sep()
            add('### Formação da equipe')
            icons={'Tank':'🛡️','DPS':'⚔️','Healer':'💚'}
            labels={'poison':'☠️ Veneno','fort':'🛡️ Fortaleza','focus':'🎯 Concentração','recovery':'⏳ Recuperação'}
            for p in team:
                effects=[label for key,label in labels.items() if p.effects.get(key,0)>=battle.turn]
                if p.shield: effects.append(f'🛡️ Escudo: {p.shield}')
                if not p.hp: effects=['💀 Derrotado']
                add(f'{icons[p.role]} **{p.name}** · {p.role}\n{bar(p.hp,p.maximum)}  **{p.hp}/{p.maximum} HP**'+('\n-# '+' · '.join(effects) if effects else ''))
            if battle.log:
                sep(); add('### Registro do último turno')
                lines=[]
                for line in battle.log:
                    if ': +0 HP' in line: continue
                    icon='☠️' if 'veneno' in line else '💥' if line.startswith('Inimigo') else '💚' if ': +' in line else '⚔️'
                    lines.append(f'{icon} {line}')
                add('\n'.join(lines) or '-# Nenhuma alteração de vida neste turno.')
            if not battle.done:
                sep()
                waiting=[f'{n}: {max(0,player.cooldown.get(k,0)-battle.turn)}t' for k,n,_ in SKILLS[player.role] if player.cooldown.get(k,0)>battle.turn]
                if waiting: add('-# Recargas: '+' · '.join(waiting))
            async def timeout():
                if active.get(uid) is battle: active.pop(uid,None)
            v.on_timeout=timeout
            if not battle.done:
                if player.hp>0: options=battle.available(player)
                else: options=[('defend','Avançar turno (derrotado)')]
                select=discord.ui.Select(placeholder='Selecionar habilidade',options=[discord.SelectOption(label=n,value=k,description=((SKILL_DESCRIPTIONS.get(k) or {'Tank':'Provoca e protege a equipe; Fortaleza por 2 turnos.','DPS':'Causa 500% do ATQ.','Healer':'Revive um aliado com 30% HP ou cura 300%.'}[player.role]+' Uma vez por batalha.'))[:100] if player.hp>0 else 'Avança o turno enquanto seus aliados continuam lutando.') for k,n in options]); turn=battle.turn
                async def choose(i):
                    if i.user.id!=ctx.author.id: return await i.response.send_message('Este treino não é seu.',ephemeral=True)
                    if active.get(uid) is not battle or turn!=battle.turn: return await i.response.send_message('Turno expirado.',ephemeral=True)
                    action=select.values[0]
                    if action=='heal' or (action=='mythic' and player.role=='Healer'):
                        candidates=[p for p in team if p.hp>0]
                        if action=='mythic': candidates=[p for p in team if not p.hp] or candidates
                        target_view=discord.ui.View(timeout=60)
                        target_select=discord.ui.Select(placeholder='Escolher aliado',options=[discord.SelectOption(label=p.name,value=str(team.index(p)),description=f'{p.role} • {p.hp}/{p.maximum} HP') for p in candidates])
                        async def pick(j):
                            if j.user.id!=ctx.author.id or active.get(uid) is not battle or turn!=battle.turn:
                                return await j.response.send_message('Seleção expirada.',ephemeral=True)
                            target_view.stop()
                            await advance(action,team[int(target_select.values[0])].name)
                            await j.response.edit_message(content='Alvo confirmado.',view=None)
                            await message.edit(view=render())
                        target_select.callback=pick
                        target_view.add_item(target_select)
                        return await i.response.send_message('Escolha o alvo da habilidade:',view=target_view,ephemeral=True)
                    await advance(action)
                    await i.response.edit_message(view=render())
                async def advance(action,target_name=None):
                    actions={player.name:action}
                    for p in team[1:]:
                        avail=dict(battle.available(p)); preferred=['taunt','guard','fort'] if p.role=='Tank' else ['group','heal','shield'] if p.role=='Healer' else ['execute','precise','expose']; actions[p.name]=next((k for k in preferred if k in avail),'basic')
                    battle.resolve(actions,{player.name:target_name} if target_name else None)
                    if battle.done: active.pop(uid,None)
                    v.stop()
                select.callback=choose; c.add_item(discord.ui.ActionRow(select))
                stop=discord.ui.Button(label='Encerrar treino',style=discord.ButtonStyle.danger)
                async def end(i):
                    if i.user.id!=ctx.author.id: return await i.response.send_message('Este treino não é seu.',ephemeral=True)
                    if active.get(uid) is not battle: return await i.response.send_message('Treino expirado.',ephemeral=True)
                    battle.done=True; active.pop(uid,None); v.stop(); await i.response.edit_message(view=render())
                stop.callback=end; c.add_item(discord.ui.ActionRow(stop))
            c.add_item(discord.ui.TextDisplay('-# Guild Manager • RPG v1.0')); return v
        try: message=await ctx.send(view=render())
        except Exception: active.pop(uid,None); raise
