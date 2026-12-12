# Clohessy-Wiltshire V-bar approach: hold x ~ 0, close along +y at a slowing rate.
def step(telem, mem):
    x = telem["rel_x_m"]
    y = telem["rel_y_m"]
    vx = telem["rel_vx_ms"]
    vy = telem["rel_vy_ms"]
    vy_des = clamp(-y * 0.01, 0.1, 0.8)
    ax = (-0.05 * x - 0.6 * vx) / 0.45
    ay = (vy_des - vy) / 0.45
    return {"thrust_x": clamp(ax, -1.0, 1.0), "thrust_y": clamp(ay, -1.0, 1.0)}
