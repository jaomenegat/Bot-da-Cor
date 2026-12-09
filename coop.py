from ultimates import get_ultimate
import asyncio
import time
import logging
import missions
from progression import level_of, fighter_stats, unlock, reward, grant_xp
import discord
import gear
import rpg_language as lang
import random
from bosses import NORMAL, roll
from combat import Battle,Fighter,SKILLS
from potion_ui import open_menu


logger = logging.getLogger(__name__)

def room_active(room):
    """Release only an ended room or one whose timer has stopped unexpectedly."""
    if room is None:
        return False
    if room.closed or (room.battle is not None and room.battle.done) or (room.task is not None and room.task.done()):
        room.release()
        return False
    return True

def training_active(training, uid):
    uid = str(uid)
    battle = training.get(uid)
    if battle is None:
        return False
    timer = getattr(battle, '_expiry_task', None)
    if battle.done or (timer is not None and timer.done()):
        battle.finish('unavailable')
        if training.get(uid) is battle:
            training.pop(uid, None)
        return False
    return True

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
        hp,atk,df,cure=fighter_stats(role,a,d,level_of(db,uid))
        p=Fighter(name,role,atk,df,hp,cure)
        p.rarity=primary[4]; p.weapon=primary[0]; return p
    def short(p): return p.name.rsplit(' · ',1)[0]
    def bar(h,m,enemy=False):
        n=min(10,max(0,(h*10+m-1)//m)); return ('🟥' if enemy or h*4<=m else '🟨' if h*2<=m else '🟩')*n+'⬛'*(10-n)
    class Room:
        def __init__(self,ctx,p,boss=None):
            self.boss=boss; self.image_key=None; self.reward_text=""; self.owner=ctx.author.id; self.channel=ctx.channel; self.players={self.owner:p}; self.battle=None; self.actions={}; self.targets={}; self.lock=asyncio.Lock(); self.task=None; self.message=None; self.closed=False; self.view=None; self.deadline=0; self.turn_deadline=0; self.selection_versions={}; self.dm_views=[]
        def release(self):
            self.closed=True
            if rooms.get(self.channel.id) is self: rooms.pop(self.channel.id,None)
            for uid in self.players:
                if members.get(uid) is self: members.pop(uid,None)
            if self.task and self.task is not asyncio.current_task(): self.task.cancel()
            for view in self.dm_views: view.stop()
            self.dm_views.clear()
        def arm(self,seconds):
            if self.task and self.task is not asyncio.current_task(): self.task.cancel()
            self.deadline=int(discord.utils.utcnow().timestamp())+seconds
            self.turn_deadline=time.monotonic()+seconds
            turn=self.battle.turn if self.battle else None
            async def timer():
                try:
                    await asyncio.sleep(seconds)
                    async with self.lock:
                        if self.closed: return
                        if turn is None and self.battle is None: self.release(); await self.refresh()
                        elif self.battle and self.battle.turn==turn: await self.advance()
                except Exception:
                    logger.exception('Falha no temporizador do grupo; liberando participantes')
                    self.release()
            self.task=asyncio.create_task(timer())
        async def refresh(self):
            try:
                if self.view: self.view.stop()
                self.view=self.render()
                await self.message.edit(view=self.view,allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException: self.release()
            except Exception:
                self.release()
                logger.exception('Falha no painel do grupo; liberando participantes')
        async def advance(self):
            for view in self.dm_views: view.stop()
            self.dm_views.clear()
            self.battle.resolve(self.actions,self.targets); self.actions={}; self.targets={}; self.selection_versions={}
            if self.battle.done:
                if self.boss and not self.battle.hp:
                    try:
                        with db:
                            for uid,p in self.players.items():
                                db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(self.boss.coins,str(uid)))
                                missions.record(db,uid,{'win1':1,'win3':1,'phantom':int(self.boss.phantom),'survive':int(not p.defeated),'skills':p.specials})
                                xp=self.battle.potions.xp(p,reward(self.boss)); old,new=grant_xp(db,uid,xp)
                                suffix=f' · +{xp} XP'+(f' · Nível {old} → {new}' if new>old else '') if old<70 else ' · Nível máximo'
                                if random.random()>=self.boss.drop_chance:
                                    self.reward_text+=f'\n{short(p)}: {self.boss.coins} moedas · sem equipamento'+suffix
                                    continue
                                rarity=random.choices(range(6),weights=self.battle.potions.weights(p,self.boss.weights))[0]
                                item=random.choice(list(gear.CATALOG))
                                if gear.grant(db,str(uid),item,rarity):
                                    self.reward_text+=f'\n{short(p)}: {self.boss.coins} moedas · {gear.CATALOG[item][0]} ({gear.RARITIES[rarity][1]})'+suffix
                                else: self.reward_text+=f'\n{short(p)}: {self.boss.coins} moedas · inventário cheio, sem item'+suffix
                    except Exception:
                        self.reward_text='\nFalha ao entregar recompensas; transação revertida.'
                self.release()
            else: self.arm(30)
            await self.refresh()
            if not self.closed: await self.send_turn_dms()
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
                debuffs=b.potions.enemy_labels(b,b.turn)
                if debuffs: add('-# '+' · '.join(debuffs))
                if not self.closed:
                    move=b.intent()
                    if move and move.name!='Ataque básico':
                        target=b.target(move.bypass)
                        focus='Toda a equipe' if move.area else short(target) if target else '—'
                        add(f'⚠️ **Fase {b.phase} · {move.name}**\n🎯 **Alvo previsto:** {focus}'+('\n-# Ignora provocação' if move.area or move.bypass else '\n-# Provocação pode alterar o alvo')+(' · '+move.hint if move.hint else ''))
                    else: add(f'🎯 **Alvo previsto:** {short(target) if target else "—"}\n-# '+('Provocação ativa' if target is not None and b.taunt is target and b.until>=b.turn else 'Nenhuma provocação ativa'))
            sep(); add('### Formação da equipe')
            for uid,p in self.players.items():
                text=f'{icons[p.role]} **{short(p)}** · {p.role}'
                if b:
                    effects=[label for key,label in {'bleed':'Sangramento','poison':'☠️ Veneno','fort':'🛡️ Fortaleza','focus':'🎯 Concentração','recovery':'⏳ Recuperação'}.items() if p.effects.get(key,0)>=b.turn]
                    if p.shield: effects.append(f'Escudo: {p.shield}')
                    effects.extend(b.potions.labels(p,b.turn))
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
                else:
                    c.add_item(discord.ui.ActionRow(button('Encerrar',self.cancel,discord.ButtonStyle.danger)))
            add('-# Guild Manager • RPG v1.2'+('' if self.boss else ' · Sem recompensas')); return v
        async def join(self,i):
            async with self.lock:
                if self.closed or self.battle or len(self.players)>=10 or room_active(members.get(i.user.id)) or training_active(training,i.user.id): return await i.response.send_message('Grupo indisponível ou você já está em combate.',ephemeral=True)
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
                self.arm(30); await i.response.defer(); await self.refresh(); await self.send_turn_dms()
        async def cancel(self,i):
            async with self.lock:
                if self.closed or i.user.id!=self.owner: return await i.response.send_message('Somente o líder pode encerrar.',ephemeral=True)
                self.release(); await i.response.defer(); await self.refresh()
        async def send_turn_dms(self):
            b=self.battle; turn=b.turn
            async def send(uid,p):
                if not p.hp or self.closed or self.battle is not b or b.turn!=turn or time.monotonic()>=self.turn_deadline: return
                view=discord.ui.View(timeout=max(.1,self.turn_deadline-time.monotonic()))
                options=b.available(p)
                u=get_ultimate(p.weapon,p.rarity)
                select=discord.ui.Select(placeholder='Selecionar habilidade',options=[discord.SelectOption(label=n,value=k,description=(u.description if k=='ultimate' and u else descriptions.get(k,''))[:100] or None) for k,n in options])
                async def selected(i):
                    if i.user.id!=uid:
                        return await i.response.send_message('Seleção inválida.',ephemeral=True)
                    values=(i.data or {}).get('values',[])
                    await self.choose(i,turn,values[0] if len(values)==1 else None)
                select.callback=selected; view.add_item(select); self.dm_views.append(view)
                item_button=discord.ui.Button(label='Consumíveis',style=discord.ButtonStyle.secondary,disabled=not b.potions.ready(p,turn))
                async def use_item(i):
                    async def refresh_items():
                        # Update this player's current DM options after an awakening, no new skill DM.
                        select.options=[discord.SelectOption(label=n,value=k,description=(u.description if k=='ultimate' and u else descriptions.get(k,''))[:100] or None) for k,n in b.available(p)]
                        item_button.disabled=not b.potions.ready(p,turn)
                        try: await i.message.edit(view=view)
                        except discord.HTTPException: pass
                        await self.refresh()
                    await open_menu(i,db=db,uid=uid,player=p,effects=b.potions,turn=turn,valid=lambda:not self.closed and self.battle is b and b.turn==turn and p.hp>0 and time.monotonic()<self.turn_deadline,lock=self.lock,target=lambda:b,refresh=refresh_items,drops=bool(self.boss),rewards=bool(self.boss),timeout=max(.1,self.turn_deadline-time.monotonic()))
                item_button.callback=use_item; view.add_item(item_button)
                try:
                    user=bot.get_user(uid) or await bot.fetch_user(uid)
                    if self.closed or self.battle is not b or b.turn!=turn or time.monotonic()>=self.turn_deadline:
                        view.stop(); return
                    await user.send(f'**Turno {turn} — {self.boss.name if self.boss else "Treinamento"}**\nEscolha sua habilidade. Prazo: 30 segundos.',view=view)
                except discord.HTTPException:
                    view.stop()
            await asyncio.gather(*(send(uid,p) for uid,p in self.players.items()))
        async def choose(self,i,turn,action):
            await i.response.defer(thinking=True)
            async with self.lock:
                uid=i.user.id; p=self.players.get(uid); b=self.battle
                def valid():
                    return not self.closed and b is not None and self.battle is b and b.turn==turn and p is not None and p.hp>0 and time.monotonic()<self.turn_deadline
                if not valid(): return await i.edit_original_response(content='Turno expirado ou você não pode agir.',view=None)
                available=dict(b.available(p))
                if action not in available:
                    waiting=[f'{n}: {p.cooldown[k]-turn}t' for k,n,_ in SKILLS[p.role] if p.cooldown.get(k,0)>turn]
                    return await i.edit_original_response(content='Habilidade indisponível para sua classe ou em recarga.\nDisponíveis: '+', '.join(available.values())+('\nRecargas: '+' · '.join(waiting) if waiting else ''),view=None)
                version=self.selection_versions.get(uid,0)+1; self.selection_versions[uid]=version
                async def commit(j,target=None):
                    if not valid() or self.selection_versions.get(uid)!=version or action not in dict(b.available(p)):
                        return await j.edit_original_response(content='Seleção expirada ou substituída.',view=None)
                    self.actions[p.name]=action
                    if target: self.targets[p.name]=target.name
                    else: self.targets.pop(p.name,None)
                    try:
                        await j.edit_original_response(content='Ação confirmada: '+available[action]+'. Você pode alterá-la até o fim do turno.',view=None)
                    finally:
                        if all(q.name in self.actions for q in b.team if q.hp): await self.advance()
                        else: await self.refresh()
                u=get_ultimate(p.weapon,p.rarity) if action=='ultimate' else None
                if action=='heal' or (u and u.kind=='revive'):
                    candidates=[q for q in b.team if q.hp]
                    if u: candidates=[q for q in b.team if not q.hp] or candidates
                    tv=discord.ui.View(timeout=max(0.1,self.turn_deadline-time.monotonic()))
                    ts=discord.ui.Select(placeholder='Escolher aliado',options=[discord.SelectOption(label=short(q),value=str(b.team.index(q)),description=f'{q.role} · {q.hp}/{q.maximum} HP') for q in candidates])
                    async def picked(j):
                        await j.response.defer(thinking=True)
                        async with self.lock:
                            values=(j.data or {}).get('values',[])
                            target=next((q for q in candidates if values==[str(b.team.index(q))]),None)
                            if j.user.id!=uid or target is None or not valid() or self.selection_versions.get(uid)!=version:
                                return await j.edit_original_response(content='Seleção expirada.',view=None)
                            tv.stop()
                            await commit(j,target)
                    ts.callback=picked; tv.add_item(ts)
                    return await i.edit_original_response(content=(u.name+': '+u.description+'\n' if u else '')+'Escolha o alvo:',view=tv)
                if u:
                    confirm=discord.ui.View(timeout=max(.1,self.turn_deadline-time.monotonic()))
                    btn=discord.ui.Button(label='Confirmar Ultimate',style=discord.ButtonStyle.primary)
                    async def confirmed(j):
                        await j.response.defer(thinking=True)
                        async with self.lock:
                            if j.user.id!=uid: return await j.edit_original_response(content='Seleção inválida.',view=None)
                            confirm.stop(); await commit(j)
                    btn.callback=confirmed; confirm.add_item(btn)
                    return await i.edit_original_response(content=u.name+': '+u.description+' · Uma vez por batalha.',view=confirm)
                await commit(i)
    async def open_room(ctx,boss=None):
        if not await ensure(ctx): return
        if boss and level_of(db,ctx.author.id)<unlock(boss): return await ctx.send(f'🔒 {boss.name}: nível {unlock(boss)} necessário para abrir a expedição. Você pode entrar em grupos de outros jogadores.')
        if room_active(rooms.get(ctx.channel.id)) or room_active(members.get(ctx.author.id)) or training_active(training,ctx.author.id): return await ctx.send('Já existe um grupo neste canal ou você está em combate.')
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
            level=level_of(db,ctx.author.id); language=lang.language(db,ctx.author.id); en=language=='en'
            v,c=panel('Expeditions · Bosses' if en else 'Expedições · Bosses')
            unlocked=sum(level>=unlock(b) for b in NORMAL)
            c.add_item(discord.ui.TextDisplay(f'**Your level: {level}** · {unlocked}/{len(NORMAL)} unlocked\nChoose with `#boss number`' if en else f'**Seu nível: {level}** · {unlocked}/{len(NORMAL)} desbloqueados\nEscolha com `#boss número`'))
            c.add_item(discord.ui.TextDisplay('\n'.join(f'{"🔓" if level>=unlock(b) else "🔒"} {i}. **{lang.boss_name(b,language)}** · {lang.difficulty(b,language)} · {"Lv." if en else "Nv."} {unlock(b)}' for i,b in enumerate(NORMAL,1))))
            c.add_item(discord.ui.TextDisplay('-# Any level can join open expeditions.' if en else '-# Qualquer nível pode entrar em expedições abertas.'))
            c.add_item(discord.ui.TextDisplay('-# Guild Manager • RPG v1.2'))
            await ctx.send(view=v); return
        await open_room(ctx,NORMAL[numero-1])
    return members
