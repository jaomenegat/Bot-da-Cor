MAX_LEVEL=70

def required(level): return 100+(level-1)*25

def unlock(boss): return max(1,(boss.rank-1)*5)

def reward(boss): return round((50+(boss.rank-1)*15)*(1.5 if boss.phantom else 1))

def level_of(db,uid):
    row=db.execute('SELECT level FROM rpg_profiles WHERE user=?',(str(uid),)).fetchone()
    return row[0] if row else 1

def boost(p,level):
    n=max(0,min(MAX_LEVEL,level)-1)
    p.maximum+=5*n; p.hp=p.maximum; p.attack+=n; p.defense+=n; p.cure+=n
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
