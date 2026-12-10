from ultimates import get_ultimate
import asyncio
import time
import logging
import missions
from progression import level_of, fighter_stats, unlock, reward, grant_xp
import discord
import gear
import rpg_language as lang
from bosses import NORMAL, roll
from combat import Battle,Fighter,SKILLS
from potion_ui import open_menu
import exploration as exp
import pets
import portraits
from exploration_combat import ExplorationBattle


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
    exp.setup(db)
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
            self.boss=boss; self.image_key=None; self.reward_text=""; self.owner=ctx.author.id; self.channel=ctx.channel; self.players={self.owner:p}; self.battle=None; self.actions={}; self.targets={}; self.lock=asyncio.Lock(); self.task=None; self.message=None; self.closed=False; self.view=None; self.deadline=0; self.turn_deadline=0; self.selection_versions={}; self.private_views={}; self.enemy_choices={}
        def release(self):
            self.closed=True
            if rooms.get(self.channel.id) is self: rooms.pop(self.channel.id,None)
            for uid in self.players:
                if members.get(uid) is self: members.pop(uid,None)
            if self.task and self.task is not asyncio.current_task(): self.task.cancel()
            for view in self.private_views.values(): view.stop()
            self.private_views.clear()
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
            if self.closed or self.battle is None or self.battle.done: return
            for view in self.private_views.values(): view.stop()
            self.private_views.clear()
            self.battle.resolve(self.actions,self.targets); self.actions={}; self.targets={}; self.selection_versions={}; self.enemy_choices={}
            if self.battle.done:
                if self.boss and (self.battle.result=='victory' if isinstance(self.battle,ExplorationBattle) else not self.battle.hp):
                    try:
                        with db:
                            for uid,p in self.players.items():
                                db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(self.boss.coins,str(uid)))
                                missions.record(db,uid,{'win1':1,'win3':1,'phantom':int(self.boss.phantom),'survive':int(not p.defeated),'skills':p.specials})
                                is_exp=isinstance(self.boss,exp.Exploration)
                                xp=self.battle.potions.xp(p,self.boss.xp if is_exp else reward(self.boss)); old,new=grant_xp(db,uid,xp)
                                suffix=f' · +{xp} XP'+(f' · Nível {old} → {new}' if new>old else '') if old<70 else ' · Nível máximo'
                                loot=exp.drops(db,uid,self.battle.potions.weights(p,self.boss.weights),5 if is_exp else 1)
                                if is_exp:
                                    labels=[f'{sum(r==rarity for _,r,_ in loot)}× {name}' for rarity,(_,name) in enumerate(gear.RARITIES) if any(r==rarity for _,r,_ in loot)]
                                    pending=sum(not delivered for _,_,delivered in loot)
                                    if pending: labels.append(f'{pending} [pendente]')
                                else:
                                    labels=[f'{gear.CATALOG[item][0]} ({gear.RARITIES[rarity][1]})'+(' [pendente]' if not delivered else '') for item,rarity,delivered in loot]
                                companion=pets.roll_drop(db,uid,is_exp)
                                if companion: labels.append(f'Pet: {companion.name}')
                                portrait=portraits.roll_drop(db,uid,self.boss) if not is_exp else None
                                if portrait: labels.append(f'Retrato: {portrait}')
                                self.reward_text+=f'\n**{short(p)}:** {self.boss.coins} moedas'+suffix+'\n'+', '.join(labels)
                    except Exception:
                        self.reward_text='\nFalha ao entregar recompensas; transação revertida.'
                self.release()
            else: self.arm(30)
            await self.refresh()
        def render(self):
            b=self.battle; v,c=panel(('Combate de exploração' if b else 'Exploração') if isinstance(self.boss,exp.Exploration) else ('Combate contra boss' if b else 'Expedição') if self.boss else ('Combate cooperativo' if b else 'Grupo de treinamento')); v.timeout=None
            text_used=100  # leave room for title and footer
            def units(s): return len(s.encode('utf-16-le'))//2
            def add(s):
                nonlocal text_used
                text_used+=units(s)
                c.add_item(discord.ui.TextDisplay(s))
            def sep(): c.add_item(discord.ui.Separator())
            def button(label,callback,style=discord.ButtonStyle.secondary):
                x=discord.ui.Button(label=label,style=style); x.callback=callback; return x
            if self.boss:
                url = self.boss.image
                c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(url)))
                add(f"### {self.boss.name} · {self.boss.difficulty}"+(" · Variante rara" if self.boss.phantom else ""))
            if isinstance(self.boss,exp.Exploration) and not b:
                add('**3 ondas · 5 armas por jogador · '+str(self.boss.coins)+' moedas · '+str(self.boss.xp)+' XP**\n-# Solo ou até 10 jogadores. Recarga de 12h ao iniciar. Prepare proteção, cura e consumíveis.')
            if not b:
                add(f'**{len(self.players)}/10 jogadores** · '+('Sala encerrada' if self.closed else f'Expira <t:{self.deadline}:R>'))
            else:
                if isinstance(b,ExplorationBattle):
                    status='Vitória!' if b.result=='victory' else 'Derrota' if b.result in ('defeat','timeout') else 'Combate encerrado'
                    add(f'**Onda {b.wave}/3 · '+(status+'**' if self.closed else f'Turno {b.turn}** · Encerra <t:{self.deadline}:R>'))
                    enemy_lines=[]
                    for e in b.enemies:
                        enemy_lines.append(f'**{e.name}**'+(f' · Nv. {unlock(e.boss)} · Fase {b.enemy_phase(e)}' if e.boss else '')+f' · {e.hp}/{e.maximum} HP\n{bar(e.hp,e.maximum,True)}')
                        if not e.hp: enemy_lines.append('-# Derrotado'); continue
                        debuffs=b.potions.enemy_labels(e,b.turn)
                        if debuffs: enemy_lines.append('-# '+' · '.join(debuffs))
                        if not self.closed:
                            move=b.enemy_intent(e); target=b.target(move.bypass)
                            enemy_lines.append('-# '+move.name+' → '+('Toda a equipe' if move.area else short(target) if target else '—')+(' · '+move.hint if move.hint else ''))
                    add('### Inimigos\n'+'\n'.join(enemy_lines))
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
                    if isinstance(b,ExplorationBattle):
                        effects=[] if self.closed else effects[:4]+(['…'] if len(effects)>4 else [])
                    text+=f'\n{bar(p.hp,p.maximum)} **{p.hp}/{p.maximum} HP**\n-# '+('💀 Derrotado' if not p.hp else ('✅ Pronto' if p.name in self.actions else '⏳ Aguardando')+(' · '+' · '.join(effects) if effects else ''))
                add(text)
            if b and b.log:
                sep(); add('### Registro do último turno')
                lines=[]
                for line in b.log:
                    if ': +0 HP' in line: continue
                    for p in self.players.values(): line=line.replace(p.name,short(p))
                    lines.append(line)
                limit=650 if self.reward_text else 1800
                if isinstance(b,ExplorationBattle):
                    # Large parties and several enemies must not exceed Discord's text budget.
                    limit=max(0,min(limit,(3750-text_used-units(self.reward_text)-150)//2))
                add(('\n'.join(lines) or 'Sem alterações de vida.')[:limit] or 'Registro resumido.')
            if self.reward_text:
                sep(); add('### Recompensas')
                text=self.reward_text
                # Keep each component below its text limit even for 50 drops.
                while text:
                    cut=min(1700,len(text))
                    if cut<len(text): cut=text.rfind(' ',0,cut) or cut
                    if cut<=0: cut=min(1700,len(text))
                    add(text[:cut]); text=text[cut:].lstrip()
                if '[pendente]' in self.reward_text: add('-# Arsenal cheio? Libere espaço e use #resgatarloot.')
            if not self.closed:
                if not b: c.add_item(discord.ui.ActionRow(button('Entrar',self.join,discord.ButtonStyle.success),button('Sair',self.leave),button('Iniciar',self.start,discord.ButtonStyle.primary),button('Cancelar',self.cancel,discord.ButtonStyle.danger)))
                else:
                    c.add_item(discord.ui.ActionRow(button('Selecionar habilidade',self.open_turn,discord.ButtonStyle.primary),button('Encerrar',self.cancel,discord.ButtonStyle.danger)))
            add('-# Guild Manager • RPG v1.4.1'+('' if self.boss else ' · Sem recompensas')); return v
        async def join(self,i):
            async with self.lock:
                if self.closed or self.battle or len(self.players)>=10 or room_active(members.get(i.user.id)) or training_active(training,i.user.id): return await i.response.send_message('Grupo indisponível ou você já está em combate.',ephemeral=True)
                if isinstance(self.boss,exp.Exploration) and exp.ready_at(db,i.user.id)>int(time.time()): return await i.response.send_message(f'Exploração disponível <t:{exp.ready_at(db,i.user.id)}:R>.',ephemeral=True)
                p=fighter(i.user)
                if not p: return await i.response.send_message('Crie seu perfil e equipe uma arma primária.',ephemeral=True)
                self.players[i.user.id]=p; members[i.user.id]=self; await i.response.defer(); await self.refresh()
        async def leave(self,i):
            async with self.lock:
                if self.closed or self.battle or i.user.id not in self.players or i.user.id==self.owner: return await i.response.send_message('Apenas membros podem sair antes do início; o líder pode cancelar.',ephemeral=True)
                self.players.pop(i.user.id); members.pop(i.user.id,None); await i.response.defer(); await self.refresh()
        async def start(self,i):
            async with self.lock:
                minimum=1 if isinstance(self.boss,exp.Exploration) else 2
                if self.closed or self.battle or i.user.id!=self.owner or len(self.players)<minimum: return await i.response.send_message('Somente o líder pode iniciar.' if minimum==1 else 'Somente o líder pode iniciar, com pelo menos dois jogadores.',ephemeral=True)
                if isinstance(self.boss,exp.Exploration):
                    if not exp.reserve(db,self.players): return await i.response.send_message('Um participante ainda está em recarga de exploração.',ephemeral=True)
                elif self.boss: self.boss=roll(self.boss)
                self.battle=(ExplorationBattle if isinstance(self.boss,exp.Exploration) else Battle)(list(self.players.values()),self.boss)
                if not self.boss: self.battle.maximum=self.battle.hp=400*len(self.players)
                self.arm(30); await i.response.defer(); await self.refresh()
        async def cancel(self,i):
            async with self.lock:
                if self.closed or i.user.id!=self.owner: return await i.response.send_message('Somente o líder pode encerrar.',ephemeral=True)
                self.release(); await i.response.defer(); await self.refresh()
        async def open_turn(self,i):
            # Ephemeral messages require an interaction; never send true DMs.
            async with self.lock:
                b=self.battle; uid=i.user.id; p=self.players.get(uid)
                if self.closed or b is None or not p or not p.hp or time.monotonic()>=self.turn_deadline:
                    return await i.response.send_message('Turno expirado ou você não pode agir.',ephemeral=True)
                turn=b.turn
                view=discord.ui.View(timeout=max(.1,self.turn_deadline-time.monotonic()))
                u=get_ultimate(p.weapon,p.rarity)
                def options():
                    return [discord.SelectOption(label=n,value=k,description=(u.description if k=='ultimate' and u else descriptions.get(k,''))[:100] or None) for k,n in b.available(p)]
                select=discord.ui.Select(placeholder='Selecionar habilidade',options=options())
                def valid():
                    return not self.closed and self.battle is b and b.turn==turn and p.hp>0 and time.monotonic()<self.turn_deadline and self.private_views.get(uid) is view
                async def selected(j):
                    if j.user.id!=uid or not valid(): return await j.response.send_message('Seleção expirada.',ephemeral=True)
                    values=(j.data or {}).get('values',[])
                    await self.choose(j,turn,values[0] if len(values)==1 else None,view)
                select.callback=selected; view.add_item(select)
                if isinstance(b,ExplorationBattle) and len(b.alive)>1:
                    enemy_select=discord.ui.Select(placeholder='Selecionar inimigo (ataques / venenos)',options=[discord.SelectOption(label=e.name,value=e.id,description=f'{e.hp}/{e.maximum} HP',default=self.enemy_choices.get(uid)==e.id) for e in b.alive])
                    async def enemy_selected(j):
                        async with self.lock:
                            if j.user.id!=uid or not valid(): return await j.response.send_message('Seleção expirada.',ephemeral=True)
                            values=(j.data or {}).get('values',[])
                            e=next((e for e in b.alive if values==[e.id]),None)
                            if e is None: return await j.response.send_message('Inimigo indisponível.',ephemeral=True)
                            self.enemy_choices[uid]=e.id
                            for option in enemy_select.options: option.default=option.value==e.id
                            await j.response.edit_message(view=view)
                    enemy_select.callback=enemy_selected; view.add_item(enemy_select)
                def potion_target():
                    if not isinstance(b,ExplorationBattle): return b
                    if len(b.alive)==1: return b.alive[0]
                    return next((e for e in b.alive if e.id==self.enemy_choices.get(uid)),None)
                item_button=discord.ui.Button(label='Consumíveis',style=discord.ButtonStyle.secondary,disabled=not b.potions.ready(p,turn))
                async def use_item(j):
                    async def refresh_items():
                        select.options=options(); item_button.disabled=not b.potions.ready(p,turn)
                        try: await i.edit_original_response(view=view)
                        except discord.HTTPException: pass
                        await self.refresh()
                    await open_menu(j,db=db,uid=uid,player=p,effects=b.potions,turn=turn,valid=valid,lock=self.lock,target=potion_target,refresh=refresh_items,drops=bool(self.boss),rewards=bool(self.boss),timeout=max(.1,self.turn_deadline-time.monotonic()),ephemeral=True)
                item_button.callback=use_item; view.add_item(item_button)
                old=self.private_views.get(uid)
                if old: old.stop()
                self.private_views[uid]=view
                self.selection_versions[uid]=self.selection_versions.get(uid,0)+1
                await i.response.send_message(f'**Turno {turn} — {self.boss.name if self.boss else "Treinamento"}**\nEscolha sua habilidade até <t:{self.deadline}:R>.',view=view,ephemeral=True)
        async def choose(self,i,turn,action,source_view):
            await i.response.defer(thinking=False)
            async with self.lock:
                uid=i.user.id; p=self.players.get(uid); b=self.battle
                def valid():
                    return not self.closed and b is not None and self.battle is b and b.turn==turn and p is not None and p.hp>0 and time.monotonic()<self.turn_deadline
                if not valid() or self.private_views.get(uid) is not source_view: return await i.edit_original_response(content='Turno expirado ou você não pode agir.',view=None)
                available=dict(b.available(p))
                if action not in available:
                    waiting=[f'{n}: {p.cooldown[k]-turn}t' for k,n,_ in SKILLS[p.role] if p.cooldown.get(k,0)>turn]
                    return await i.edit_original_response(content='Habilidade indisponível para sua classe ou em recarga.\nDisponíveis: '+', '.join(available.values())+('\nRecargas: '+' · '.join(waiting) if waiting else ''),view=None)
                version=self.selection_versions.get(uid,0)+1; self.selection_versions[uid]=version
                async def commit(j,target=None):
                    # A superseded callback must not overwrite a newer menu on the same message.
                    if self.selection_versions.get(uid)!=version: return
                    if not valid() or action not in dict(b.available(p)):
                        return await j.edit_original_response(content='Seleção expirada ou substituída.',view=None)
                    self.actions[p.name]=action
                    if target: self.targets[p.name]=target.id if isinstance(b,ExplorationBattle) and hasattr(target,'id') else target.name
                    else: self.targets.pop(p.name,None)
                    # A component deferred with thinking=False edits the existing
                    # ephemeral message instead of creating another confirmation.
                    ready=all(q.name in self.actions for q in b.team if q.hp)
                    self.selection_versions[uid]=version+1  # invalidate old target/confirmation callbacks
                    if not ready:
                        for option in source_view.children[0].options:
                            option.default=option.value==action
                        if isinstance(b,ExplorationBattle) and len(b.alive)>1:
                            for option in source_view.children[1].options:
                                option.default=option.value==self.enemy_choices.get(uid)
                    title=f'**Turno {turn} — {self.boss.name if self.boss else "Treinamento"}**'
                    text=title+'\nAção confirmada: **'+available[action]+'**.'
                    if not ready: text+=' Você pode alterá-la até <t:'+str(self.deadline)+':R>.'
                    try:
                        await j.edit_original_response(content=text,view=None if ready else source_view)
                    finally:
                        if ready: await self.advance()
                        else: await self.refresh()
                u=get_ultimate(p.weapon,p.rarity) if action=='ultimate' else None
                if action=='heal' or (u and u.kind=='revive'):
                    candidates=[q for q in b.team if q.hp]
                    if u: candidates=[q for q in b.team if not q.hp] or candidates
                    tv=discord.ui.View(timeout=max(0.1,self.turn_deadline-time.monotonic()))
                    ts=discord.ui.Select(placeholder='Escolher aliado',options=[discord.SelectOption(label=short(q),value=str(b.team.index(q)),description=f'{q.role} · {q.hp}/{q.maximum} HP') for q in candidates])
                    async def picked(j):
                        await j.response.defer(thinking=False)
                        async with self.lock:
                            values=(j.data or {}).get('values',[])
                            target=next((q for q in candidates if values==[str(b.team.index(q))]),None)
                            if self.selection_versions.get(uid)!=version: return
                            if j.user.id!=uid or target is None or not valid():
                                return await j.edit_original_response(content='Seleção expirada.',view=None)
                            tv.stop()
                            await commit(j,target)
                    ts.callback=picked; tv.add_item(ts)
                    return await i.edit_original_response(content=(u.name+': '+u.description+'\n' if u else '')+'Escolha o alvo:',view=tv)
                if isinstance(b,ExplorationBattle) and b.needs_target(p,action):
                    candidates=b.alive
                    preferred=next((e for e in candidates if e.id==self.enemy_choices.get(uid)),None)
                    if len(candidates)==1 and not u: return await commit(i,candidates[0])
                    if preferred is not None and not u: return await commit(i,preferred)
                    tv=discord.ui.View(timeout=max(.1,self.turn_deadline-time.monotonic()))
                    ts=discord.ui.Select(placeholder='Escolher inimigo' if not u else 'Confirmar Ultimate e alvo',options=[discord.SelectOption(label=e.name,value=e.id,description=f'{e.hp}/{e.maximum} HP') for e in candidates])
                    async def enemy_picked(j):
                        await j.response.defer(thinking=False)
                        async with self.lock:
                            values=(j.data or {}).get('values',[])
                            target=next((e for e in b.alive if values==[e.id]),None)
                            if self.selection_versions.get(uid)!=version: return
                            if j.user.id!=uid or target is None or not valid():
                                return await j.edit_original_response(content='Seleção expirada.',view=None)
                            self.enemy_choices[uid]=target.id
                            tv.stop(); await commit(j,target)
                    ts.callback=enemy_picked; tv.add_item(ts)
                    return await i.edit_original_response(content=(u.name+': '+u.description+'\n' if u else '')+'Escolha o inimigo:',view=tv)
                if u:
                    confirm=discord.ui.View(timeout=max(.1,self.turn_deadline-time.monotonic()))
                    btn=discord.ui.Button(label='Confirmar Ultimate',style=discord.ButtonStyle.primary)
                    async def confirmed(j):
                        await j.response.defer(thinking=False)
                        async with self.lock:
                            if j.user.id!=uid: return await j.edit_original_response(content='Seleção inválida.',view=None)
                            confirm.stop(); await commit(j)
                    btn.callback=confirmed; confirm.add_item(btn)
                    return await i.edit_original_response(content=u.name+': '+u.description+' · Uma vez por batalha.',view=confirm)
                await commit(i)
    async def open_room(ctx,boss=None):
        if not await ensure(ctx): return
        required=boss.level if isinstance(boss,exp.Exploration) else unlock(boss) if boss else 1
        if boss and level_of(db,ctx.author.id)<required: return await ctx.send(f'🔒 {boss.name}: nível {required} necessário para abrir. Você pode entrar em grupos de outros jogadores.')
        if isinstance(boss,exp.Exploration) and exp.ready_at(db,ctx.author.id)>int(time.time()): return await ctx.send(f'Exploração disponível <t:{exp.ready_at(db,ctx.author.id)}:R>.')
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
            c.add_item(discord.ui.TextDisplay('-# Guild Manager • RPG v1.4.1'))
            await ctx.send(view=v); return
        await open_room(ctx,NORMAL[numero-1])
    @bot.command(name='exploracao',aliases=['exploração'])
    async def exploracao(ctx,numero:int=0):
        if not await ensure(ctx): return
        if 1<=numero<=3: return await open_room(ctx,exp.TIERS[numero-1])
        v,c=panel('Exploração · Desafio extremo')
        ready=exp.ready_at(db,ctx.author.id)
        c.add_item(discord.ui.TextDisplay(f'Recarga: <t:{ready}:R>' if ready>int(time.time()) else 'Exploração disponível'))
        c.add_item(discord.ui.TextDisplay('\n'.join(f'**{t.tier}. {t.name}** · Nv. {t.level} para criar\n3 ondas · 5 armas · {t.coins} moedas · {t.xp} XP por vitória e jogador' for t in exp.TIERS)))
        c.add_item(discord.ui.TextDisplay('Use `#exploracao 1`, `2` ou `3`. Solo ou grupos de até 10. Qualquer nível pode entrar; todos precisam estar fora da recarga. Recarga de 12h ao iniciar, mesmo em derrota. Cada onda sorteia 4–5 inimigos ou um boss até o nível da região. Prepare seus consumíveis.'))
        c.add_item(discord.ui.TextDisplay('-# Guild Manager • RPG v1.4.1'))
        await ctx.send(view=v)
    @bot.command(name='resgatarloot')
    async def resgatarloot(ctx):
        if not await ensure(ctx): return
        claimed,left=exp.claim(db,ctx.author.id)
        await ctx.send(f'{len(claimed)} armas resgatadas. {left} pendentes.'+(' Libere espaço no arsenal para resgatar as restantes.' if left else ''))
    return members
