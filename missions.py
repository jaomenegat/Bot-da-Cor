import hashlib, random
from economy import today
TASKS={'win1':('Derrote 1 boss',1,50),'win3':('Derrote 3 bosses',3,100),'phantom':('Derrote um Phantom',1,150),'skills':('Use 10 habilidades especiais',10,50),'survive':('Vença uma expedição sem ser derrotado',1,75)}
def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS rpg_missions(user TEXT, day TEXT, task TEXT, progress INTEGER DEFAULT 0, claimed INTEGER DEFAULT 0, PRIMARY KEY(user,day,task))')
    db.commit()
def rows(db,uid,day=None):
    day=day or today().isoformat(); uid=str(uid)
    result=db.execute('SELECT task,progress,claimed FROM rpg_missions WHERE user=? AND day=? ORDER BY task',(uid,day)).fetchall()
    if not result:
        level=db.execute('SELECT level FROM rpg_profiles WHERE user=?',(uid,)).fetchone()[0]
        pool=['win1','win3','skills','survive']+(['phantom'] if level>=20 else [])
        rng=random.Random(int.from_bytes(hashlib.sha256(f'{uid}:{day}'.encode()).digest(),'big'))
        # Avoid two overlapping victory objectives on the same day.
        first=rng.choice(['win1','win3']); chosen=[first]+rng.sample([k for k in pool if k not in ('win1','win3')],2)
        db.execute('DELETE FROM rpg_missions WHERE user=? AND day<?',(uid,day))
        db.executemany('INSERT OR IGNORE INTO rpg_missions(user,day,task) VALUES(?,?,?)',[(uid,day,k) for k in chosen])
        result=db.execute('SELECT task,progress,claimed FROM rpg_missions WHERE user=? AND day=? ORDER BY task',(uid,day)).fetchall()
    return result
def record(db,uid,counts,day=None):
    day=day or today().isoformat(); uid=str(uid)
    for k,p,c in rows(db,uid,day):
        if not c and counts.get(k,0)>0: db.execute('UPDATE rpg_missions SET progress=MIN(?,progress+?) WHERE user=? AND day=? AND task=?',(TASKS[k][1],counts[k],uid,day,k))
def claim(db,uid,day=None):
    day=day or today().isoformat(); uid=str(uid); total=0
    with db:
        for k,p,c in rows(db,uid,day):
            if p>=TASKS[k][1] and not c and db.execute('UPDATE rpg_missions SET claimed=1 WHERE user=? AND day=? AND task=? AND claimed=0',(uid,day,k)).rowcount: total+=TASKS[k][2]
        if total: db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(total,uid))
    return total

def install(bot,db,ensure,panel,footer):
    import discord
    setup(db)
    def view(uid):
        day=today().isoformat()
        with db: data=rows(db,uid,day)
        v,c=panel('Missões diárias')
        c.add_item(discord.ui.TextDisplay('Renovação às 00h de Brasília. Apenas expedições vitoriosas contam, inclusive habilidades.'))
        for k,p,claimed in data:
            name,target,coins=TASKS[k]; c.add_item(discord.ui.TextDisplay(f'**{name}**\n{p}/{target} · {coins} moedas · '+('Resgatada' if claimed else 'Concluída' if p>=target else 'Em andamento')))
        b=discord.ui.Button(label='Resgatar recompensas',style=discord.ButtonStyle.success,disabled=not any(p>=TASKS[k][1] and not claimed for k,p,claimed in data))
        async def redeem(i):
            if str(i.user.id)!=uid: return await i.response.send_message('Use #missoes para abrir suas missões.',ephemeral=True)
            if today().isoformat()!=day: return await i.response.edit_message(view=view(uid))
            total=claim(db,uid,day); await i.response.edit_message(view=view(uid)); await i.followup.send(f'{total} moedas resgatadas.',ephemeral=True)
        b.callback=redeem; c.add_item(discord.ui.ActionRow(b)); footer(c); return v
    @bot.command(name='missoes')
    async def missoes(ctx):
        if await ensure(ctx): await ctx.send(view=view(str(ctx.author.id)))
