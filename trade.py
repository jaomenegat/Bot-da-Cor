import gear

def exchange(db,a,b,x,y,coins):
    # Positive coins are paid by proposer; negative by recipient.
    if a==b or (not x and not y and not coins): return 'Troca inválida.'
    with db:
        for u,k in ((a,x),(b,y)):
            if not db.execute('SELECT 1 FROM rpg_profiles WHERE user=?',(u,)).fetchone(): return 'Perfil inexistente.'
            if k and (not gear.info(db,u,k) or gear.locked(db,k) or k in gear.loadout(db,u).values()): return 'Item indisponível.'
        if len(gear.items(db,a))-bool(x)+bool(y)>20 or len(gear.items(db,b))-bool(y)+bool(x)>20: return 'Inventário cheio.'
        payer,receiver=(a,b) if coins>=0 else (b,a)
        if not db.execute('UPDATE rpg_profiles SET coins=coins-? WHERE user=? AND coins>=?',(abs(coins),payer,abs(coins))).rowcount: return 'Saldo insuficiente.'
        db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(abs(coins),receiver))
        for u,k in ((b,x),(a,y)):
            if k: db.execute('UPDATE rpg_gear_instances SET user=? WHERE id=?',(u,k))
    return 'Troca concluída.'
