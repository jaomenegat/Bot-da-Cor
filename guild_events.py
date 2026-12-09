"""Independent guild event scheduler. All times are Brasília."""
import asyncio, logging, re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import discord
from discord.ext import commands, tasks
TZ=ZoneInfo('America/Sao_Paulo')
PING=1453089191838875758
SIGNUP_GRACE=timedelta(minutes=15)
def signup_deadline(at): return datetime.fromisoformat(at)+SIGNUP_GRACE
DAYS=['Segunda','Terça','Quarta','Quinta','Sexta','Sábado','Domingo']
MONTHS=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro']
def now(): return datetime.now(TZ).replace(tzinfo=None)
def next_date(dt, freq, days):
    if freq=='once': return None
    dt+=timedelta(days=1)
    while freq=='weekly' and str(dt.weekday()) not in days: dt+=timedelta(days=1)
    return dt

def next_slot(value,freq,days,reference):
    if freq=='once':
        dt=datetime.strptime(value,'%d/%m/%Y %H:%M')
        if dt<=reference: raise ValueError('Data passada')
        return dt
    clock=datetime.strptime(value,'%H:%M').time()
    if freq=='weekly' and (not days or any(str(d) not in '0123456' or len(str(d))!=1 for d in days)): raise ValueError('Dias inválidos')
    dt=datetime.combine(reference.date(),clock)
    while dt<=reference or (freq=='weekly' and str(dt.weekday()) not in days): dt+=timedelta(days=1)
    return dt

def display_date(value):
    return datetime.fromisoformat(value).strftime('%d/%m/%Y - %H:%M') if value else 'Sem próximas datas'

def install_events(bot,db,guild_id):
    db.executescript('''CREATE TABLE IF NOT EXISTS ge_config(k TEXT PRIMARY KEY,v TEXT);
    CREATE TABLE IF NOT EXISTS ge_templates(id INTEGER PRIMARY KEY AUTOINCREMENT,owner TEXT,official INTEGER,title TEXT,description TEXT,freq TEXT,days TEXT,next_at TEXT,lead INTEGER,capacity INTEGER,channel TEXT,role TEXT,banner TEXT,paused INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS ge_occurrences(id INTEGER PRIMARY KEY AUTOINCREMENT,template INTEGER,at TEXT,message TEXT,channel TEXT,status TEXT DEFAULT 'pending', UNIQUE(template,at));
    CREATE TABLE IF NOT EXISTS ge_signups(occ INTEGER,user TEXT,PRIMARY KEY(occ,user));''')
    # 0 = active, 1 = paused, 2 = permanently deleted (history retained).
    # Older releases used paused=1 and NULL next_at for deleted recurring events.
    with db:
        db.execute("UPDATE ge_templates SET paused=2 WHERE paused=1 AND next_at IS NULL AND freq IN ('daily','weekly')")
    with db:
        if 'removed' not in {r[1] for r in db.execute('PRAGMA table_info(ge_occurrences)')}:
            db.execute('ALTER TABLE ge_occurrences ADD COLUMN removed INTEGER NOT NULL DEFAULT 0')
    with db: db.execute('CREATE TABLE IF NOT EXISTS ge_previews(message TEXT PRIMARY KEY,channel TEXT,expires TEXT)')
    with db: db.execute("CREATE TABLE IF NOT EXISTS ge_reserves(occ INTEGER,user TEXT,PRIMARY KEY(occ,user))")
    lock=asyncio.Lock()
    def get(k,default=''): 
        r=db.execute('SELECT v FROM ge_config WHERE k=?',(k,)).fetchone(); return r[0] if r else default
    def put(k,v):
        with db: db.execute('INSERT OR REPLACE INTO ge_config VALUES(?,?)',(k,str(v)))
    def admin(u): return u.guild_permissions.administrator
    def has(u,k): return any(str(r.id)==get(k) for r in u.roles)
    def official(u): return admin(u) or has(u,'official')
    def community(u): return official(u) or get('community','all')=='all' or has(u,'community')
    def template(t): return db.execute('SELECT * FROM ge_templates WHERE id=?',(t,)).fetchone()
    def occurrence(o): return db.execute('SELECT * FROM ge_occurrences WHERE id=?',(o,)).fetchone()
    def can_manage(u,t): return t['paused']!=2 and (official(u) or (not t['official'] and str(u.id)==t['owner'] and community(u)))
    def clean(s): return discord.utils.escape_markdown(discord.utils.escape_mentions(s))
    class Panel(discord.ui.LayoutView):
        def __init__(self,t,o,ping=False,preview=False):
            super().__init__(timeout=None)
            c=discord.ui.Container(accent_colour=0xbd303b)
            if preview: c.add_item(discord.ui.TextDisplay('**PRÉVIA — evento de teste**'))
            if t['role'] and not preview: c.add_item(discord.ui.TextDisplay(f"<@&{t['role']}>"))
            if t['official'] and t['banner']:
                c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(t['banner'].strip())))
            dt=datetime.fromisoformat(o['at']); closed=o['status'] in ('cancelled','ended') or signup_deadline(o['at'])<=now()
            heading='✦ AGENDA OFICIAL DA GUILDA' if t['official'] else '✦ EVENTO DA COMUNIDADE'
            c.add_item(discord.ui.TextDisplay('-# '+heading+'\n# '+clean(t['title'])+('\n'+clean(t['description']) if t['description'] else '')))
            c.add_item(discord.ui.Separator())
            frequency={'once':'Evento único','daily':'Evento diário','weekly':'Evento semanal'}[t['freq']]
            if t['capacity']:
                info=f"**📅 {DAYS[dt.weekday()]}, {dt:%d/%m} — {dt:%Hh%M}**\n-# Horário de Brasília · {frequency}"
            else:
                info=f"## {DAYS[dt.weekday()]} • {dt:%d/%m}\n### 🕒 {dt:%Hh%M}\n-# Horário de Brasília · {frequency}"
            if not t['official']: info+=f"\n-# Organizado por <@{t['owner']}>"
            c.add_item(discord.ui.TextDisplay(info))
            c.add_item(discord.ui.Separator())
            if o['status']=='cancelled': c.add_item(discord.ui.TextDisplay('**Evento cancelado**'))
            elif t['capacity']:
                ids=[r[0] for r in db.execute('SELECT user FROM ge_signups WHERE occ=? ORDER BY rowid',(o['id'],))]; n=len(ids); cap=t['capacity']
                remaining=max(0,cap-n)
                status='Inscrições encerradas' if closed else 'Evento lotado' if not remaining else f'{remaining} '+('vaga disponível' if remaining==1 else 'vagas disponíveis')
                segments=min(cap,10)
                filled=segments if n>=cap else min(segments-1,n*segments//cap)
                bar=' '.join(['🟩']*filled+['⬛']*(segments-filled))
                roster='\n'.join(f'• <@{u}>' for u in ids) or '*Aguardando participantes...*'
                c.add_item(discord.ui.TextDisplay(f"## Participantes — {n}/{cap}\n{bar}\n-# {status}\n{roster}"))
                if not t['official']:
                    reserves=[r[0] for r in db.execute('SELECT user FROM ge_reserves WHERE occ=? ORDER BY rowid',(o['id'],))]
                    if reserves: c.add_item(discord.ui.TextDisplay(f'-# Reservas — {len(reserves)}\n'+'\n'.join(f'• <@{u}>' for u in reserves)))
                row=discord.ui.ActionRow()
                buttons=[(1,'Participar',discord.ButtonStyle.success)]
                if not t['official']: buttons.append((2,'Reserva',discord.ButtonStyle.primary))
                buttons.append((0,'Sair do evento',discord.ButtonStyle.secondary))
                for join,label,style in buttons:
                    b=discord.ui.Button(label=label,style=style,custom_id=f'ge:{o["id"]}:{int(join)}',disabled=closed or preview)
                    async def cb(i,join=join,oid=o['id']):
                        await i.response.defer(ephemeral=True,thinking=True)
                        async with lock:
                            current=occurrence(oid); tt=template(current['template']) if current else None
                            if not tt or tt['paused']==2 or i.guild_id!=guild_id or current['status']!='published' or str(i.message.id)!=current['message'] or signup_deadline(current['at'])<=now(): return await i.followup.send('Inscrições encerradas.',ephemeral=True)
                            uid=str(i.user.id); exists=db.execute('SELECT 1 FROM ge_signups WHERE occ=? AND user=?',(oid,uid)).fetchone()
                            if join==1 and not exists and db.execute('SELECT COUNT(*) FROM ge_signups WHERE occ=?',(oid,)).fetchone()[0]>=tt['capacity']: return await i.followup.send('Evento lotado.',ephemeral=True)
                            with db:
                                if join==1:
                                    db.execute('INSERT OR IGNORE INTO ge_signups VALUES(?,?)',(oid,uid))
                                    db.execute('DELETE FROM ge_reserves WHERE occ=? AND user=?',(oid,uid))
                                elif join==2 and not tt['official']:
                                    db.execute('DELETE FROM ge_signups WHERE occ=? AND user=?',(oid,uid))
                                    db.execute('INSERT OR IGNORE INTO ge_reserves VALUES(?,?)',(oid,uid))
                                elif join==0:
                                    db.execute('DELETE FROM ge_signups WHERE occ=? AND user=?',(oid,uid))
                                    db.execute('DELETE FROM ge_reserves WHERE occ=? AND user=?',(oid,uid))
                            await i.followup.send({1:'Presença confirmada!',2:'Reserva confirmada!',0:'Inscrição cancelada.'}[join],ephemeral=True)
                            await i.message.edit(view=Panel(tt,current),allowed_mentions=discord.AllowedMentions.none())
                    b.callback=cb; row.add_item(b)
                c.add_item(row)
            else: c.add_item(discord.ui.TextDisplay('**Participação livre**'))
            c.add_item(discord.ui.TextDisplay("-# Guild Manager • "+("Agenda da Guilda" if t['official'] else "Eventos da comunidade"))); self.add_item(c)
    async def refresh(o):
        if o['message'] and not o['removed']:
            try:
                ch=bot.get_channel(int(o['channel'])) or await bot.fetch_channel(int(o['channel']))
                await ch.get_partial_message(int(o['message'])).edit(view=Panel(template(o['template']),o),allowed_mentions=discord.AllowedMentions.none())
            except discord.NotFound:
                # The announcement no longer exists; preserve the occurrence and signups.
                with db: db.execute('UPDATE ge_occurrences SET removed=1 WHERE id=?',(o['id'],))
    @tasks.loop(seconds=30)
    async def scheduler():
        await bot.wait_until_ready()
        async with lock:
            for t in db.execute('SELECT * FROM ge_templates WHERE paused=0 AND next_at IS NOT NULL').fetchall():
                try:
                    dt=datetime.fromisoformat(t['next_at']); n=now()
                    while dt and dt < n-timedelta(minutes=5): dt=next_date(dt,t['freq'],t['days'])
                    if dt and dt-timedelta(minutes=t['lead'])<=n:
                        with db:
                            db.execute('INSERT OR IGNORE INTO ge_occurrences(template,at,channel) VALUES(?,?,?)',(t['id'],dt.isoformat(),t['channel']))
                        o=db.execute('SELECT * FROM ge_occurrences WHERE template=? AND at=?',(t['id'],dt.isoformat())).fetchone()
                        if o['status']=='pending':
                            ch=bot.get_channel(int(t['channel'])) or await bot.fetch_channel(int(t['channel']))
                            view=Panel(t,o)
                            # Reserve before sending: uncertain sends are not retried automatically.
                            with db: db.execute("UPDATE ge_occurrences SET status='sending' WHERE id=?",(o['id'],))
                            try:
                                m=await ch.send(view=view,allowed_mentions=discord.AllowedMentions(everyone=False,users=False,roles=[discord.Object(id=int(t['role']))] if t['role'] else False))
                            except discord.HTTPException as exc:
                                if 400 <= exc.status < 500 and exc.status != 429:
                                    with db: db.execute("UPDATE ge_occurrences SET status='pending' WHERE id=?",(o['id'],))
                                logging.exception('Evento %s: falha HTTP na publicação',o['id']); continue
                            except Exception:
                                logging.exception('Evento %s: publicação incerta; verificar canal',o['id']); continue
                            with db: db.execute("UPDATE ge_occurrences SET status='published',message=? WHERE id=?",(str(m.id),o['id']))
                        if o['status']!='sending': dt=next_date(dt,t['freq'],t['days'])
                    with db: db.execute('UPDATE ge_templates SET next_at=? WHERE id=?',(dt.isoformat() if dt else None,t['id']))
                except Exception: logging.exception('Agendamento de evento %s',t['id'])
            for o in db.execute("SELECT * FROM ge_occurrences WHERE status='published' AND at<=?",(now().isoformat(),)).fetchall():
                if template(o['template'])['capacity'] and signup_deadline(o['at'])>now(): continue
                with db: db.execute("UPDATE ge_occurrences SET status='ended' WHERE id=?",(o['id'],))
                if template(o['template'])['capacity']:
                    try: await refresh(occurrence(o['id']))
                    except Exception: logging.exception('Encerramento de evento')
            for o in db.execute("SELECT * FROM ge_occurrences WHERE removed=0 AND message IS NOT NULL AND message<>'' AND at<=?",((now()-timedelta(hours=1)).isoformat(),)).fetchall():
                try:
                    if o['message']==get('community_panel'): continue
                    ch=bot.get_channel(int(o['channel'])) or await bot.fetch_channel(int(o['channel']))
                    await ch.get_partial_message(int(o['message'])).delete()
                except discord.NotFound:
                    pass
                except Exception:
                    logging.exception('Limpeza de evento %s',o['id']); continue
                with db: db.execute('UPDATE ge_occurrences SET removed=1 WHERE id=?',(o['id'],))
            for preview in db.execute('SELECT * FROM ge_previews WHERE expires<=?',(now().isoformat(),)).fetchall():
                try:
                    ch=bot.get_channel(int(preview['channel'])) or await bot.fetch_channel(int(preview['channel']))
                    await ch.get_partial_message(int(preview['message'])).delete()
                except discord.NotFound: pass
                except Exception:
                    logging.exception('Limpeza de prévia'); continue
                with db: db.execute('DELETE FROM ge_previews WHERE message=?',(preview['message'],))
    class CreateModal(discord.ui.Modal):
        def __init__(self,v):
            super().__init__(title='Configurar evento'); self.v=v
            self.name=discord.ui.TextInput(label='Nome',max_length=100); self.desc=discord.ui.TextInput(label='Descrição',style=discord.TextStyle.paragraph,max_length=700,required=False)
            self.freq=v.freq; self.days=list(v.days)
            self.when=discord.ui.TextInput(label='Horário (HH:MM)' if self.freq!='once' else 'Data e hora (DD/MM/AAAA HH:MM)',max_length=5 if self.freq!='once' else 16)
            self.lead=discord.ui.TextInput(label='Publicar quantos minutos antes?',placeholder='60 = 1h antes; '+('0 = agora' if self.freq=='once' else '0 = no horário'),default='0',max_length=5)
            self.cap=discord.ui.TextInput(label='Vagas (0 a 50)' if v.is_official else 'Vagas (1 a 50)',placeholder='0 = aviso sem inscrições' if v.is_official else 'Informe de 1 a 50 participantes',default='0' if v.is_official else '',max_length=2)
            for x in (self.name,self.desc,self.when,self.lead,self.cap): self.add_item(x)
        async def on_submit(self,i):
            await i.response.defer(ephemeral=True,thinking=True); v=self.v
            if v.is_finished() or not v.allowed(i): return await i.followup.send('Sem permissão.',ephemeral=True)
            try:
                dt=next_slot(self.when.value,self.freq,self.days,now()); lead=int(self.lead.value); cap=int(self.cap.value)
                if dt<=now() or not 0<=lead<=10080 or not (0 if v.is_official else 1)<=cap<=50: raise ValueError()
                if v.freq=='weekly' and str(dt.weekday()) not in v.days: raise ValueError()
                if v.freq=='daily' and lead>=1440 or v.freq=='weekly' and lead>=1440 and len(v.days)>1: raise ValueError()
            except ValueError: return await i.followup.send('Data, antecedência ou vagas inválidas. A data inicial deve coincidir com um dia selecionado. Eventos diários ou semanais com vários dias exigem antecedência menor que 24h.',ephemeral=True)
            async with lock:
                if v.is_finished() or v.freq!=self.freq or v.days!=self.days: return await i.followup.send('Formulário expirado ou opções alteradas.',ephemeral=True)
                if not v.allowed(i): return await i.followup.send('Sem permissão.',ephemeral=True)
                if not v.is_official and db.execute("SELECT COUNT(*) FROM ge_templates t WHERE owner=? AND official=0 AND paused=0 AND (next_at IS NOT NULL OR EXISTS(SELECT 1 FROM ge_occurrences o WHERE o.template=t.id AND o.status='published' AND o.at>?))",(str(i.user.id),(now()-SIGNUP_GRACE).isoformat())).fetchone()[0]>=2: return await i.followup.send('Limite de dois eventos ativos.',ephemeral=True)
                channel=v.channel if v.is_official else get('channel')
                if not channel: return await i.followup.send('Canal da comunidade ainda não configurado.',ephemeral=True)
                # zero means immediate first publication; subsequent occurrences publish at event time unless lead configured.
                with db:
                    cur=db.execute('INSERT INTO ge_templates(owner,official,title,description,freq,days,next_at,lead,capacity,channel,role,banner) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(str(i.user.id),int(v.is_official),self.name.value,self.desc.value,v.freq,','.join(v.days),dt.isoformat(),lead if lead else (max(1,int((dt-now()).total_seconds()/60)+1) if v.freq=='once' else 0),cap,channel,v.role if v.is_official else str(PING) if v.role else '',v.banner if v.is_official else ''))
                v.stop(); await i.followup.send(f'Evento #{cur.lastrowid} criado. Publicação automática conforme horário configurado.',ephemeral=True)
    class Wizard(discord.ui.View):
        def __init__(self,user,channel_id,is_official):
            super().__init__(timeout=300); self.owner=user.id; self.is_official=is_official; self.freq='once'; self.days=[]; self.channel=str(channel_id); self.role=''; self.banner=''
            if is_official:
                s=discord.ui.Select(placeholder='Frequência (padrão: único)',options=[discord.SelectOption(label=l,value=k) for k,l in [('once','Único'),('daily','Diário'),('weekly','Semanal')]],row=0)
                async def f(i): self.freq=s.values[0]; await i.response.defer()
                s.callback=f; self.add_item(s)
                d=discord.ui.Select(placeholder='Dias da semana (se semanal)',min_values=1,max_values=7,options=[discord.SelectOption(label=l,value=str(j)) for j,l in enumerate(DAYS)],row=1)
                async def dd(i): self.days=d.values; await i.response.defer()
                d.callback=dd; self.add_item(d)
                ch=discord.ui.ChannelSelect(placeholder='Canal (padrão: atual)',channel_types=[discord.ChannelType.text],row=2)
                async def cc(i): self.channel=str(ch.values[0].id); await i.response.defer()
                ch.callback=cc; self.add_item(ch)
                r=discord.ui.RoleSelect(placeholder='Cargo a mencionar (opcional)',min_values=0,max_values=1,row=3)
                async def rr(i): self.role=str(r.values[0].id) if r.values and r.values[0].id!=guild_id else ''; await i.response.defer()
                r.callback=rr; self.add_item(r)
                b=discord.ui.Button(label='Banner',row=4)
                async def bb(i):
                    class Banner(discord.ui.Modal,title='Banner opcional'):
                        url=discord.ui.TextInput(label='URL HTTPS',required=False,max_length=500)
                        async def on_submit(m,j):
                            if not self.allowed(j): return await j.response.send_message('Sem permissão.',ephemeral=True)
                            if m.url.value.strip() and not m.url.value.strip().startswith('https://'): return await j.response.send_message('URL inválida.',ephemeral=True)
                            self.banner=m.url.value.strip()
                            if self.banner:
                                await j.response.send_message('Banner salvo. Confira se a imagem aparece abaixo. Use um link direto de imagem, não uma página de site.',ephemeral=True,embed=discord.Embed().set_image(url=self.banner))
                            else: await j.response.send_message('Banner removido.',ephemeral=True)
                    await i.response.send_modal(Banner())
                b.callback=bb; self.add_item(b)
            else:
                b=discord.ui.Button(label='Notificar cargo: não',row=0)
                async def ping(i,button=b): self.role='' if self.role else str(PING); button.label='Notificar cargo: '+('sim' if self.role else 'não'); await i.response.edit_message(view=self)
                b.callback=ping; self.add_item(b)
            b=discord.ui.Button(label='Configurar detalhes',style=discord.ButtonStyle.success,row=4)
            async def details(i):
                if self.freq=='weekly' and not self.days: return await i.response.send_message('Selecione os dias.',ephemeral=True)
                await i.response.send_modal(CreateModal(self))
            b.callback=details; self.add_item(b)
        def allowed(self,i): return i.guild_id==guild_id and i.user.id==self.owner and (official(i.user) if self.is_official else community(i.user))
        async def interaction_check(self,i):
            if self.allowed(i): return True
            await i.response.send_message('Sem permissão.',ephemeral=True); return False
    def creation(user,channel_id,is_official):
        if not (official(user) if is_official else community(user)): return None
        return Wizard(user,channel_id,is_official)
    def creation_text(off):
        return '**Criar evento '+('oficial' if off else 'da comunidade')+'**\nConfigure as opções e abra os detalhes.'
    class CommunityPanel(discord.ui.LayoutView):
        def __init__(self,banner):
            super().__init__(timeout=None)
            c=discord.ui.Container(accent_colour=0xbd303b)
            if banner: c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(banner)))
            c.add_item(discord.ui.TextDisplay('-# ✦ CENTRAL DE EVENTOS\n# Eventos da Comunidade\nReúna seus companheiros de guilda, organize atividades e explore o Jianghu em grupo!'))
            c.add_item(discord.ui.Separator())
            c.add_item(discord.ui.TextDisplay('**Como criar um evento?**\nClique no botão abaixo, escolha a notificação e preencha os detalhes.\n\n• Até 2 eventos ativos por membro.\n• De 1 a 50 vagas por evento.\n• Anúncios removidos uma hora após o horário marcado.'))
            c.add_item(discord.ui.Separator())
            row=discord.ui.ActionRow()
            b=discord.ui.Button(label='Criar evento',style=discord.ButtonStyle.success,custom_id='ge:community:create')
            async def cb(i):
                if i.guild_id!=guild_id or str(i.message.id)!=get('community_panel') or str(i.channel_id)!=get('channel'):
                    return await i.response.send_message('Painel desatualizado.',ephemeral=True)
                v=creation(i.user,i.channel_id,False)
                if v is None: return await i.response.send_message('Sem permissão.',ephemeral=True)
                await i.response.send_message(creation_text(False),view=v,ephemeral=True)
            b.callback=cb; row.add_item(b); c.add_item(row)
            c.add_item(discord.ui.TextDisplay('-# Gerente da Guilda • Eventos da Comunidade')); self.add_item(c)
    @bot.group(name='evento' ,invoke_without_command=True)
    async def event_group(ctx): await ctx.send('**Eventos da guilda**\n`#evento criar` (comunidade) · `#evento criar oficial` · `#evento listar` · `#evento cancelar ID`\nAdministração: `#evento permissoes` · `#evento canal #canal` · `#evento canalcomunidade #canal [banner]` · `#evento canalcomunidade remover` · `#evento pausar ID` · `#evento retomar ID` · `#evento editar ID` · `#evento excluir ID` · `#evento teste ID`')
    @event_group.command(name='criar')
    async def create(ctx,tipo='comunidade'):
        off=tipo.lower()=='oficial'
        v=creation(ctx.author,ctx.channel.id,off)
        if v is None: return await ctx.send('Sem permissão.')
        await ctx.send(creation_text(off),view=v)
    @event_group.command(name='canal')
    async def channel(ctx,canal:discord.TextChannel):
        if not admin(ctx.author): return await ctx.send('Sem permissão.')
        if get('community_panel'): return await ctx.send('Use #evento canalcomunidade #canal [banner] para mover ou atualizar o painel.')
        put('channel',canal.id); await ctx.send('Canal da comunidade configurado.')
    @event_group.command(name='canalcomunidade')
    async def community_channel(ctx,canal:str,*,banner:str=''):
        if not admin(ctx.author) or not ctx.guild or ctx.guild.id!=guild_id: return await ctx.send('Sem permissão.')
        if canal.lower()=='remover':
            async with lock:
                old_id=get('community_panel'); old_channel=get('community_panel_channel')
                if not old_id: return await ctx.send('Nenhum painel configurado.')
                try:
                    ch=bot.get_channel(int(old_channel)) or await bot.fetch_channel(int(old_channel))
                    await ch.get_partial_message(int(old_id)).delete()
                except discord.NotFound: pass
                except discord.HTTPException: return await ctx.send('Não foi possível remover o painel. Confira as permissões.')
                previous=get('community_previous_channel') or old_channel
                with db:
                    db.execute("DELETE FROM ge_config WHERE k IN ('community_panel','community_panel_channel','community_banner','community_previous_channel')")
                    db.execute('INSERT OR REPLACE INTO ge_config VALUES(?,?)',('channel',previous))
                    db.execute('UPDATE ge_templates SET channel=? WHERE official=0 AND next_at IS NOT NULL AND paused<>2',(previous,))
                    db.execute("UPDATE ge_occurrences SET channel=? WHERE status='pending' AND message IS NULL AND template IN (SELECT id FROM ge_templates WHERE official=0)",(previous,))
            return await ctx.send('Painel removido. Eventos e inscrições preservados.')
        try: canal=await commands.TextChannelConverter().convert(ctx,canal)
        except commands.BadArgument: return await ctx.send('Informe um canal válido ou remover.')
        if canal.guild.id!=guild_id: return await ctx.send('Sem permissão.')
        banner=banner.strip().strip('<>')
        if banner and (len(banner)>500 or not re.fullmatch(r'https://\S+',banner)): return await ctx.send('Informe uma URL HTTPS de imagem válida.')
        async with lock:
            old_id=get('community_panel'); old_channel=get('community_panel_channel')
            view=CommunityPanel(banner)
            try:
                m=None
                if old_id and old_channel==str(canal.id):
                    try: m=await canal.get_partial_message(int(old_id)).edit(view=view,allowed_mentions=discord.AllowedMentions.none())
                    except discord.NotFound: pass
                if m is None:
                    m=await canal.send(view=view,allowed_mentions=discord.AllowedMentions.none())
                if old_id and old_channel and old_channel!=str(canal.id):
                    try:
                        ch=bot.get_channel(int(old_channel)) or await bot.fetch_channel(int(old_channel))
                        await ch.get_partial_message(int(old_id)).delete()
                    except discord.NotFound: pass
                    except discord.HTTPException:
                        try: await m.delete()
                        except discord.HTTPException: logging.exception('Falha ao desfazer novo painel')
                        return await ctx.send('Não foi possível remover o painel antigo. Confira as permissões.')
                with db:
                    if not old_id: db.execute('INSERT OR REPLACE INTO ge_config VALUES(?,?)',('community_previous_channel',get('channel')))
                    db.executemany('INSERT OR REPLACE INTO ge_config VALUES(?,?)', [('channel',str(canal.id)),('community_panel',str(m.id)),('community_panel_channel',str(canal.id)),('community_banner',banner)])
                    db.execute('UPDATE ge_templates SET channel=? WHERE official=0 AND next_at IS NOT NULL AND paused<>2',(str(canal.id),))
                    db.execute("UPDATE ge_occurrences SET channel=? WHERE status='pending' AND message IS NULL AND template IN (SELECT id FROM ge_templates WHERE official=0)",(str(canal.id),))
            except discord.HTTPException:
                logging.exception('Configuração do painel comunitário'); return await ctx.send('Não foi possível publicar ou atualizar o painel. Confira as permissões e o banner.')
        await ctx.send('Painel da comunidade configurado.',delete_after=15)
    @event_group.command(name='permissoes')
    async def permissions(ctx):
        if not admin(ctx.author): return await ctx.send('Sem permissão.')
        v=discord.ui.View(timeout=180)
        async def check(i):
            if i.user.id==ctx.author.id and admin(i.user): return True
            await i.response.send_message('Sem permissão.',ephemeral=True); return False
        v.interaction_check=check
        for key,label in [('official','Cargo extra oficial'),('community','Cargo da comunidade')]:
            s=discord.ui.RoleSelect(placeholder=label,min_values=0,max_values=1)
            async def cb(i,s=s,key=key): put(key,s.values[0].id if s.values and s.values[0].id!=guild_id else ('all' if key=='community' else '')); await i.response.send_message('Permissão atualizada.',ephemeral=True)
            s.callback=cb; v.add_item(s)
        b=discord.ui.Button(label='Comunidade: todos',style=discord.ButtonStyle.secondary)
        async def all_cb(i): put('community','all'); await i.response.send_message('Todos autorizados.',ephemeral=True)
        b.callback=all_cb; v.add_item(b)
        b=discord.ui.Button(label='Desativar comunidade',style=discord.ButtonStyle.danger)
        async def off_cb(i): put('community','disabled'); await i.response.send_message('Comunidade desativada para membros.',ephemeral=True)
        b.callback=off_cb; v.add_item(b); await ctx.send('**Permissões independentes**',view=v)
    @event_group.command(name='listar')
    async def listing(ctx):
        lines=[]
        for t in db.execute('SELECT * FROM ge_templates WHERE paused<>2 ORDER BY id DESC'):
            if can_manage(ctx.author,t):
                lines.append(f"#{t['id']} · {clean(t['title'])} · { {'weekly':'Semanal','daily':'Diário','once':'Único'}[t['freq']]} · "+('Pausado' if t['paused'] else display_date(t['next_at'])))
                for o in db.execute("SELECT * FROM ge_occurrences WHERE template=? AND status IN ('published','sending')",(t['id'],)): lines.append(f"  Ocorrência {o['id']} · {display_date(o['at'])} · { {'published':'Publicado','sending':'Enviando'}[o['status']]}")
        for start in range(0,len(lines),10): await ctx.send('\n'.join(lines[start:start+10]),allowed_mentions=discord.AllowedMentions.none())
        if not lines: await ctx.send('Nenhum evento gerenciável.')
    async def pause(ctx,tid,value):
        async with lock:
            t=template(tid)
            if not t or not can_manage(ctx.author,t): return await ctx.send('Sem permissão ou evento inexistente.')
            with db: db.execute('UPDATE ge_templates SET paused=? WHERE id=?',(value,tid))
        await ctx.send('Agendamento atualizado.')
    @event_group.command(name='pausar')
    async def pause_cmd(ctx,tid:int): await pause(ctx,tid,1)
    @event_group.command(name='retomar')
    async def resume_cmd(ctx,tid:int): await pause(ctx,tid,0)
    @event_group.command(name='cancelar')
    async def cancel(ctx,tid:int):
        async with lock:
            t=template(tid)
            if not t or not can_manage(ctx.author,t): return await ctx.send('Sem permissão ou evento inexistente.')
            n=now()
            o=db.execute("SELECT * FROM ge_occurrences WHERE template=? AND status IN ('published','pending','sending') AND at>=? ORDER BY at LIMIT 1",(tid,(n-SIGNUP_GRACE).isoformat())).fetchone()
            dt=datetime.fromisoformat(t['next_at']) if t['next_at'] else None
            while dt and dt<n-timedelta(minutes=5): dt=next_date(dt,t['freq'],t['days'])
            if o and (dt is None or datetime.fromisoformat(o['at'])<=dt):
                target=datetime.fromisoformat(o['at'])
            elif dt:
                target=dt; o=None
            else: return await ctx.send('Nenhuma ocorrência ativa ou futura para cancelar.')
            with db:
                db.execute("INSERT OR IGNORE INTO ge_occurrences(template,at,channel,status) VALUES(?,?,?,'cancelled')",(tid,target.isoformat(),t['channel']))
                db.execute("UPDATE ge_occurrences SET status='cancelled' WHERE template=? AND at=?",(tid,target.isoformat()))
                if t['next_at'] and datetime.fromisoformat(t['next_at'])<=target:
                    following=next_date(target,t['freq'],t['days'])
                    db.execute('UPDATE ge_templates SET next_at=? WHERE id=?',(following.isoformat() if following else None,tid))
            if o and o['message']:
                try: await refresh(occurrence(o['id']))
                except discord.HTTPException:
                    logging.exception('Cancelamento de evento: falha ao atualizar mensagem')
                    return await ctx.send('Ocorrência cancelada, mas não foi possível atualizar a mensagem original.')
        await ctx.send('Ocorrência de '+target.strftime('%d/%m às %Hh%M')+' cancelada. As demais datas foram preservadas.')
    @event_group.command(name='teste')
    async def test_event(ctx,tid:int):
        t=template(tid)
        if not t or not can_manage(ctx.author,t): return await ctx.send('Sem permissão ou evento inexistente.')
        o=db.execute("SELECT * FROM ge_occurrences WHERE template=? AND status='published' AND at>=? ORDER BY at LIMIT 1",(tid,now().isoformat())).fetchone()
        at=o['at'] if o else t['next_at']
        if not at: return await ctx.send('Evento sem data disponível para teste.')
        m=await ctx.send(view=Panel(t,{'id':-tid,'at':at,'status':'published'},preview=True),allowed_mentions=discord.AllowedMentions.none())
        with db: db.execute('INSERT INTO ge_previews VALUES(?,?,?)',(str(m.id),str(ctx.channel.id),(now()+timedelta(hours=1)).isoformat()))
    @event_group.command(name='editar')
    async def edit(ctx,tid:int):
        t=template(tid)
        if not t or not can_manage(ctx.author,t): return await ctx.send('Sem permissão ou evento inexistente.')
        class Edit(discord.ui.Modal,title='Editar evento'):
            def __init__(self,current):
                super().__init__(); self.original=dict(current)
                self.name=discord.ui.TextInput(label='Nome',default=current['title'],max_length=100)
                self.desc=discord.ui.TextInput(label='Descrição',default=current['description'],style=discord.TextStyle.paragraph,max_length=700,required=False)
                self.when=discord.ui.TextInput(label='Nova data e hora' if current['freq']=='once' else 'Novo horário (HH:MM)',placeholder='DD/MM/AAAA HH:MM' if current['freq']=='once' else 'HH:MM',required=False,max_length=16 if current['freq']=='once' else 5)
                for item in (self.name,self.desc,self.when): self.add_item(item)
                self.days=None; self.banner=None
                if current['freq']=='weekly':
                    self.days=discord.ui.TextInput(label='Dias (1=Seg, 2=Ter, ... 7=Dom)',default=','.join(str(int(d)+1) for d in current['days'].split(',') if d),max_length=13)
                    self.add_item(self.days)
                if current['official']:
                    self.banner=discord.ui.TextInput(label='Banner HTTPS (vazio remove)',default=current['banner'] or '',required=False,max_length=500)
                    self.add_item(self.banner)
            async def on_submit(self,i):
                await i.response.defer(ephemeral=True,thinking=True)
                async with lock:
                    current=template(tid)
                    if i.user.id!=ctx.author.id or not current or not can_manage(i.user,current): return await i.followup.send('Sem permissão.',ephemeral=True)
                    if any(current[k]!=self.original[k] for k in ('title','description','days','banner','next_at','paused','lead')): return await i.followup.send('Evento alterado. Abra a edição novamente.',ephemeral=True)
                    days=current['days']; banner=current['banner']; at=current['next_at']; changed=False
                    try:
                        if self.days is not None:
                            nums=[int(x.strip()) for x in self.days.value.split(',')]
                            if not nums or any(x<1 or x>7 for x in nums): raise ValueError()
                            days=','.join(str(x-1) for x in sorted(set(nums)))
                            if len(nums)>1 and current['lead']>=1440: raise ValueError()
                        if self.banner is not None:
                            banner=self.banner.value.strip()
                            if banner and not re.fullmatch(r'https://\S+',banner): raise ValueError()
                        changed=bool(self.when.value.strip()) or days!=current['days']
                        if changed:
                            if db.execute("SELECT 1 FROM ge_occurrences WHERE template=? AND status='sending'",(tid,)).fetchone(): return await i.followup.send('Publicação em andamento. Tente novamente depois.',ephemeral=True)
                            active=db.execute("SELECT * FROM ge_occurrences WHERE template=? AND status IN ('published','pending') AND at>? ORDER BY at",(tid,now().isoformat())).fetchall()
                            base=active[0]['at'] if active else at
                            value=self.when.value.strip() or (datetime.fromisoformat(base).strftime('%H:%M') if base else '')
                            dt=next_slot(value,current['freq'],days.split(','),now()); at=dt.isoformat()
                            if db.execute('SELECT 1 FROM ge_occurrences WHERE template=? AND at=?',(tid,at)).fetchone(): return await i.followup.send('Já existe uma ocorrência nessa data. Escolha outro horário.',ephemeral=True)
                    except ValueError: return await i.followup.send('Data, dias ou banner inválidos. Confira também a antecedência.',ephemeral=True)
                    with db:
                        db.execute('UPDATE ge_templates SET title=?,description=?,days=?,banner=?,next_at=? WHERE id=?',(self.name.value,self.desc.value,days,banner,at,tid))
                        if changed:
                            for o in active: db.execute("UPDATE ge_occurrences SET status='cancelled' WHERE id=?",(o['id'],))
                    failed=False
                    targets=active if changed else db.execute("SELECT * FROM ge_occurrences WHERE template=? AND status='published'",(tid,)).fetchall()
                    for o in targets:
                        try: await refresh(occurrence(o['id']))
                        except discord.HTTPException: failed=True; logging.exception('Edição: falha ao atualizar mensagem')
                await i.followup.send('Evento atualizado.'+(' Ocorrências futuras anteriores canceladas; nova data será publicada conforme agendamento.' if changed else '')+(' Não foi possível atualizar uma mensagem antiga.' if failed else ''),ephemeral=True)
        v=discord.ui.View(timeout=120); b=discord.ui.Button(label='Editar detalhes')
        async def cb(i):
            current=template(tid)
            if i.user.id!=ctx.author.id or not current or not can_manage(i.user,current): return await i.response.send_message('Sem permissão.',ephemeral=True)
            await i.response.send_modal(Edit(current))
        b.callback=cb; v.add_item(b)
        class Lead(discord.ui.Modal,title='Editar antecedência'):
            def __init__(self,current):
                super().__init__(); self.original=current['lead']
                self.value=discord.ui.TextInput(label='Publicar quantos minutos antes?',placeholder='60 = 1h antes; 0 = no horário',default=str(current['lead']),max_length=5)
                if current['freq']=='once': self.value.placeholder='60 = 1h antes; 0 = agora'
                self.add_item(self.value)
            async def on_submit(self,i):
                await i.response.defer(ephemeral=True,thinking=True)
                async with lock:
                    current=template(tid)
                    if i.user.id!=ctx.author.id or not current or not can_manage(i.user,current): return await i.followup.send('Sem permissão.',ephemeral=True)
                    if current['lead']!=self.original: return await i.followup.send('Antecedência alterada. Abra a edição novamente.',ephemeral=True)
                    try:
                        lead=int(self.value.value)
                        if not 0<=lead<=10080 or (current['freq']=='daily' or current['freq']=='weekly' and len(current['days'].split(','))>1) and lead>=1440: raise ValueError()
                    except ValueError: return await i.followup.send('Antecedência inválida. Use 0 a 10080 minutos; recorrências com vários dias exigem menos de 24h.',ephemeral=True)
                    if current['freq']=='once' and lead==0 and current['next_at']:
                        lead=max(1,int((datetime.fromisoformat(current['next_at'])-now()).total_seconds()/60)+1)
                    with db: db.execute('UPDATE ge_templates SET lead=? WHERE id=?',(lead,tid))
                await i.followup.send('Antecedência atualizada para próximas publicações. Anúncios já publicados permanecem intactos.',ephemeral=True)
        lb=discord.ui.Button(label='Editar antecedência')
        async def lead_cb(i):
            current=template(tid)
            if i.user.id!=ctx.author.id or not current or not can_manage(i.user,current): return await i.response.send_message('Sem permissão.',ephemeral=True)
            await i.response.send_modal(Lead(current))
        lb.callback=lead_cb; v.add_item(lb); await ctx.send('Editar evento',view=v)
    @event_group.command(name='excluir')
    async def delete(ctx,tid:int):
        async with lock:
            t=template(tid)
            if not t or not can_manage(ctx.author,t): return await ctx.send('Sem permissão ou evento inexistente.')
            with db:
                db.execute('UPDATE ge_templates SET paused=2,next_at=NULL WHERE id=?',(tid,))
                db.execute("UPDATE ge_occurrences SET status='cancelled' WHERE template=? AND status IN ('published','pending','sending')",(tid,))
            for o in db.execute("SELECT * FROM ge_occurrences WHERE template=? AND status='cancelled' AND at>?",(tid,(now()-SIGNUP_GRACE).isoformat())).fetchall():
                try: await refresh(o)
                except discord.HTTPException: logging.exception('Cancelamento de evento')
        await ctx.send('Evento excluído definitivamente; histórico preservado.')
    async def start():
        for o in db.execute("SELECT * FROM ge_occurrences WHERE status='published' AND at>?",((now()-SIGNUP_GRACE).isoformat(),)).fetchall():
            t=template(o['template'])
            if t['capacity'] and o['message']:
                bot.add_view(Panel(t,o),message_id=int(o['message']))
                if not t['official']:
                    try: await refresh(o)
                    except discord.HTTPException: logging.exception('Atualização do painel de reservas')
        if get('community_panel'): bot.add_view(CommunityPanel(get('community_banner')),message_id=int(get('community_panel')))
        scheduler.start()
    return start
