import asyncio
import missions
from progression import level_of, boost, unlock, reward, grant_xp
import discord
import gear
import random
from bosses import NORMAL, roll
from combat import Battle,Fighter,SKILLS


def install(bot,db,ensure,panel,descriptions,training):
    rooms={}
    members={}
    icons={'Tank':'🛡️','DPS':'⚔️','Healer':'💚'}
    def fighter(member):
        uid=str(member.id); slots=gear.loadout(db,uid)
        primary=gear.info(db,uid,slots[1]) if 1 in slots else None
        if not primary: return None
        data=[gear.info(db,uid,k) for k in slots.values()]; role=primary[1]
        a=sum(x[2] for x in data if x); d=sum(x[3] for x in data if x)
        name=discord.utils.escape_markdown(discord.utils.escape_mentions(member.display_name))[:45]+f' · {member.id}'
        p=Fighter(name,role,{'Tank':30,'DPS':55,'Healer':25}[role]+a*3,{'Tank':30,'DPS':8,'Healer':10}[role]+d*2,{'Tank':450,'DPS':280,'Healer':300}[role],35+a*2)
        p.rarity=primary[4]; return boost(p,level_of(db,uid))
    def short(p): return p.name.rsplit(' · ',1)[0]
    def bar(h,m,enemy=False):
        n=min(10,max(0,(h*10+m-1)//m)); return ('🟥' if enemy or h*4<=m else '🟨' if h*2<=m else '🟩')*n+'⬛'*(10-n)
    class Room:
        def __init__(self,ctx,p,boss=None):
            self.boss=boss; self.image_key=None; self.reward_text=""; self.owner=ctx.author.id; self.channel=ctx.channel; self.players={self.owner:p}; self.battle=None; self.actions={}; self.targets={}; self.lock=asyncio.Lock(); self.task=None; self.message=None; self.closed=False; self.view=None; self.deadline=0
        def release(self):
            self.closed=True; rooms.pop(self.channel.id,None)
            for uid in self.players: members.pop(uid,None)
            if self.task and self.task is not asyncio.current_task(): self.task.cancel()
        def arm(self,seconds):
            if self.task and self.task is not asyncio.current_task(): self.task.cancel()
            self.deadline=int(discord.utils.utcnow().timestamp())+seconds
            turn=self.battle.turn if self.battle else None
            async def timer():
                await asyncio.sleep(seconds)
                async with self.lock:
                    if self.closed: return
                    if turn is None and self.battle is None: self.release(); await self.refresh()
                    elif self.battle and self.battle.turn==turn: await self.advance()
            self.task=asyncio.create_task(timer())
        async def refresh(self):
            if self.view: self.view.stop()
            self.view=self.render()
            try:
                await self.message.edit(view=self.view,allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException: self.release()
        async def advance(self):
            self.battle.resolve(self.actions,self.targets); self.actions={}; self.targets={}
            if self.battle.done:
                if self.boss and not self.battle.hp:
                    try:
                        with db:
                            for uid,p in self.players.items():
                                db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(self.boss.coins,str(uid)))
                                missions.record(db,uid,{'win1':1,'win3':1,'phantom':int(self.boss.phantom),'survive':int(not p.defeated),'skills':p.specials})
                                xp=reward(self.boss); old,new=grant_xp(db,uid,xp)
                                suffix=f' · +{xp} XP'+(f' · Nível {old} → {new}' if new>old else '') if old<70 else ' · Nível máximo'
                                rarity=random.choices(range(6),weights=self.boss.weights)[0]
                                item=random.choice(list(gear.CATALOG))
                                if gear.grant(db,str(uid),item,rarity):
                                    self.reward_text+=f'\n{short(p)}: {self.boss.coins} moedas · {gear.CATALOG[item][0]} ({gear.RARITIES[rarity][1]})'+suffix
                                else: self.reward_text+=f'\n{short(p)}: {self.boss.coins} moedas · inventário cheio, sem item'+suffix
                    except Exception:
                        self.reward_text='\nFalha ao entregar recompensas; transação revertida.'
                self.release()
            else: self.arm(30)
            await self.refresh()
        def render(self):
            b=self.battle; v,c=panel(('Combate contra boss' if b else 'Expedição') if self.boss else ('Combate cooperativo' if b else 'Grupo de treinamento')); v.timeout=None
            def add(s): c.add_item(discord.ui.TextDisplay(s))
            def sep(): c.add_item(discord.ui.Separator())
            def button(label,callback,style=discord.ButtonStyle.secondary):
                x=discord.ui.Button(label=label,style=style); x.callback=callback; return x
            if self.boss:
                url = self.boss.image
                c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(url)))
                add(f"### {self.boss.name} · {self.boss.difficulty}"+(" · Variante rara" if self.boss.phantom else ""))
            if not b:
                add(f'**{len(self.players)}/10 jogadores** · '+('Sala encerrada' if self.closed else f'Expira <t:{self.deadline}:R>'))
            else:
                target=b.target(); add('**'+('Vitória!' if not b.hp else 'Combate encerrado')+'**' if self.closed else f'**Turno {b.turn}** · Encerra <t:{self.deadline}:R>')
                add(f'### Vida do inimigo\n{bar(b.hp,b.maximum,True)}\n**{b.hp}/{b.maximum} HP**')
                if not self.closed:
                    move=b.intent()
                    if move and move.name!='Ataque básico':
                        target=b.target(move.bypass)
                        focus='Toda a equipe' if move.area else short(target) if target else '—'
                        add(f'⚠️ **Fase {b.phase} · {move.name}**\n🎯 **Alvo previsto:** {focus}'+('\n-# Ignora provocação' if move.area or move.bypass else '\n-# Provocação pode alterar o alvo')+(' · Aplica veneno' if move.poison else ''))
                    else: add(f'🎯 **Alvo previsto:** {short(target) if target else "—"}\n-# '+('Provocação ativa' if target is not None and b.taunt is target and b.until>=b.turn else 'Nenhuma provocação ativa'))
            sep(); add('### Formação da equipe')
            for uid,p in self.players.items():
                text=f'{icons[p.role]} **{short(p)}** · {p.role}'
                if b:
                    effects=[label for key,label in {'poison':'☠️ Veneno','fort':'🛡️ Fortaleza','focus':'🎯 Concentração','recovery':'⏳ Recuperação'}.items() if p.effects.get(key,0)>=b.turn]
                    if p.shield: effects.append(f'Escudo: {p.shield}')
                    text+=f'\n{bar(p.hp,p.maximum)} **{p.hp}/{p.maximum} HP**\n-# '+('💀 Derrotado' if not p.hp else ('✅ Pronto' if p.name in self.actions else '⏳ Aguardando')+(' · '+' · '.join(effects) if effects else ''))
                add(text)
            if b and b.log:
                sep(); add('### Registro do último turno')
                lines=[]
                for line in b.log:
                    if ': +0 HP' in line: continue
                    for p in self.players.values(): line=line.replace(p.name,short(p))
                    lines.append(line)
                add(('\n'.join(lines) or 'Sem alterações de vida.')[:1800])
            if self.reward_text: sep(); add('### Recompensas'+self.reward_text)
            if not self.closed:
                if not b: c.add_item(discord.ui.ActionRow(button('Entrar',self.join,discord.ButtonStyle.success),button('Sair',self.leave),button('Iniciar',self.start,discord.ButtonStyle.primary),button('Cancelar',self.cancel,discord.ButtonStyle.danger)))
                else: c.add_item(discord.ui.ActionRow(button('Selecionar ação',self.choose,discord.ButtonStyle.primary),button('Encerrar',self.cancel,discord.ButtonStyle.danger)))
            add('-# Guild Manager • RPG v1.0'+('' if self.boss else ' · Sem recompensas')); return v
        async def join(self,i):
            async with self.lock:
                if self.closed or self.battle or len(self.players)>=10 or i.user.id in members or str(i.user.id) in training: return await i.response.send_message('Grupo indisponível ou você já está em combate.',ephemeral=True)
                p=fighter(i.user)
                if not p: return await i.response.send_message('Crie seu perfil e equipe uma arma primária.',ephemeral=True)
                self.players[i.user.id]=p; members[i.user.id]=self; await i.response.defer(); await self.refresh()
        async def leave(self,i):
            async with self.lock:
                if self.closed or self.battle or i.user.id not in self.players or i.user.id==self.owner: return await i.response.send_message('Apenas membros podem sair antes do início; o líder pode cancelar.',ephemeral=True)
                self.players.pop(i.user.id); members.pop(i.user.id,None); await i.response.defer(); await self.refresh()
        async def start(self,i):
            async with self.lock:
                if self.closed or self.battle or i.user.id!=self.owner or len(self.players)<2: return await i.response.send_message('Somente o líder pode iniciar, com pelo menos dois jogadores.',ephemeral=True)
                if self.boss: self.boss=roll(self.boss)
                self.battle=Battle(list(self.players.values()),self.boss)
                if not self.boss: self.battle.maximum=self.battle.hp=400*len(self.players)
                self.arm(30); await i.response.defer(); await self.refresh()
        async def cancel(self,i):
            async with self.lock:
                if self.closed or i.user.id!=self.owner: return await i.response.send_message('Somente o líder pode encerrar.',ephemeral=True)
                self.release(); await i.response.defer(); await self.refresh()
        async def choose(self,i):
            async with self.lock:
                p=self.players.get(i.user.id); b=self.battle
                if self.closed or not b or not p or not p.hp: return await i.response.send_message('Você não pode agir neste turno.',ephemeral=True)
                turn=b.turn; uid=i.user.id
                def valid(j): return j.user.id==uid and not self.closed and b.turn==turn and p.hp>0
                async def commit(j,a,target=None):
                    if not valid(j) or a not in dict(b.available(p)): return await j.response.send_message('Ação expirada.',ephemeral=True)
                    self.actions[p.name]=a
                    if target: self.targets[p.name]=target.name
                    else: self.targets.pop(p.name,None)
                    await j.response.edit_message(content='Ação confirmada. Você pode alterá-la até o fim do turno.',view=None)
                    if all(q.name in self.actions for q in b.team if q.hp): await self.advance()
                    else: await self.refresh()
                view=discord.ui.View(timeout=30)
                select=discord.ui.Select(placeholder='Selecionar habilidade',options=[discord.SelectOption(label=n,value=k,description=descriptions.get(k,'Habilidade mítica: uma vez por batalha.')[:100]) for k,n in b.available(p)])
                async def selected(j):
                    async with self.lock:
                        if not valid(j): return await j.response.send_message('Turno expirado.',ephemeral=True)
                        a=select.values[0]
                        if a=='heal' or (a=='mythic' and p.role=='Healer'):
                            candidates=[q for q in b.team if q.hp]
                            if a=='mythic': candidates=[q for q in b.team if not q.hp] or candidates
                            tv=discord.ui.View(timeout=30); ts=discord.ui.Select(placeholder='Escolher aliado',options=[discord.SelectOption(label=short(q),value=str(b.team.index(q)),description=f'{q.role} · {q.hp}/{q.maximum} HP') for q in candidates])
                            async def picked(k):
                                async with self.lock: await commit(k,a,b.team[int(ts.values[0])])
                            ts.callback=picked; tv.add_item(ts); view.stop(); return await j.response.edit_message(content='Escolha o alvo:',view=tv)
                        await commit(j,a)
                select.callback=selected; view.add_item(select)
                waiting=[f'{n}: {p.cooldown[k]-turn}t' for k,n,_ in SKILLS[p.role] if p.cooldown.get(k,0)>turn]
                await i.response.send_message('**Seu turno**'+('\nRecargas: '+' · '.join(waiting) if waiting else ''),view=view,ephemeral=True)
    async def open_room(ctx,boss=None):
        if not await ensure(ctx): return
        if boss and level_of(db,ctx.author.id)<unlock(boss): return await ctx.send(f'🔒 {boss.name}: nível {unlock(boss)} necessário para abrir a expedição. Você pode entrar em grupos de outros jogadores.')
        if ctx.channel.id in rooms or ctx.author.id in members or str(ctx.author.id) in training: return await ctx.send('Já existe um grupo neste canal ou você está em combate.')
        p=fighter(ctx.author)
        if not p: return await ctx.send('Equipe uma arma primária.')
        room=Room(ctx,p,boss); rooms[ctx.channel.id]=room; members[ctx.author.id]=room; room.arm(300)
        try:
            room.view=room.render(); room.message=await ctx.send(view=room.view,allowed_mentions=discord.AllowedMentions.none()); room.image_key=room.boss.key if room.boss else None
        except Exception: room.release(); raise
    @bot.command(name='grupo')
    async def grupo(ctx): await open_room(ctx)
    @bot.command(name='boss')
    async def boss(ctx,numero:int=0):
        if not await ensure(ctx): return
        if not 1<=numero<=len(NORMAL):
            level=level_of(db,ctx.author.id)
            v,c=panel('Expedições · Bosses')
            c.add_item(discord.ui.TextDisplay(f'**Seu nível: {level}** · {sum(level>=unlock(b) for b in NORMAL)}/{len(NORMAL)} desbloqueados\nEscolha com `#boss número`'))
            c.add_item(discord.ui.TextDisplay('\n'.join(f'{"🔓" if level>=unlock(b) else "🔒"} {i}. **{b.name}** · {b.difficulty} · Nv. {unlock(b)}' for i,b in enumerate(NORMAL,1))))
            c.add_item(discord.ui.TextDisplay('-# Qualquer nível pode entrar em expedições abertas.'))
            await ctx.send(view=v); return
        await open_room(ctx,NORMAL[numero-1])
    return members
