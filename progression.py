MAX_LEVEL=70

def required(level): return 100+(level-1)*25

def unlock(boss): return max(1,(boss.rank-1)*5)

def reward(boss): return round((50+(boss.rank-1)*15)*(1.5 if boss.phantom else 1))

def level_of(db,uid):
    row=db.execute('SELECT level FROM rpg_profiles WHERE user=?',(str(uid),)).fetchone()
    return row[0] if row else 1

def boost(p,level):
    n=max(0,min(MAX_LEVEL,level)-1)
    p.maximum=round(p.maximum*1.08**n); p.hp=p.maximum
    p.attack=round(p.attack*1.04**n); p.defense=round(p.defense*1.04**n); p.cure=round(p.cure*1.04**n)
    return p

def grant_xp(db,uid,amount):
    row=db.execute('SELECT level,xp FROM rpg_profiles WHERE user=?',(str(uid),)).fetchone()
    if not row: raise ValueError('Perfil inexistente')
    old,xp=row; level=old; xp+=amount
    while level<MAX_LEVEL and xp>=required(level):
        xp-=required(level); level+=1
    if level>=MAX_LEVEL: xp=0
    db.execute('UPDATE rpg_profiles SET level=?,xp=? WHERE user=?',(level,xp,str(uid)))
    return old,level


def fighter_stats(role,a,d,level):
    n=max(0,min(MAX_LEVEL,level)-1)
    scale=1.04**n
    hp,attack,defense,cure={
        'Tank':(1200,180,65,70),
        'DPS':(800,260,20,60),
        'Healer':(700,150,25,150),
    }.get(role,(100,10,5,35))
    return (round(hp*1.08**n),round((attack+18*a)*scale),
            round((defense+4*d)*scale),round((cure+12*a)*scale))
