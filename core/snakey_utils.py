import colorsys


from snakey_content import (

    ACCENT,
    BG,
    FOOD_BY_ID,
    GRADIENTS,
    TEXT,
    THEMES,
    THEME_BY_ID,
)


_BLEND_CACHE = {}
def blend(c1, c2, t):
    key = (c1, c2, round(t, 3))
    hit = _BLEND_CACHE.get(key)
    if hit is not None:
        return hit
    try:
        r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
        r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    except (ValueError, TypeError, IndexError):
        return c1
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    res = f"#{r:02x}{g:02x}{b:02x}"
    if len(_BLEND_CACHE) > 8192:
        _BLEND_CACHE.clear()
    _BLEND_CACHE[key] = res
    return res
_HSV_CACHE = {}
def hsv_hex(h, s, v):
    key = (round(h % 1.0, 3), round(s, 3), round(v, 3))
    hit = _HSV_CACHE.get(key)
    if hit is not None:
        return hit
    r, g, b = colorsys.hsv_to_rgb(*key)
    res = f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"
    if len(_HSV_CACHE) > 4096:
        _HSV_CACHE.clear()
    _HSV_CACHE[key] = res
    return res
# ---------- единая палитра интерфейса (1.1.1) ----------

_UI_BASE = "#0d1117"      # тёмная база для приглушения светлых тем
_PAL_CACHE = {}


def _hsl_parts(col):
    """(светлота 0..1, насыщенность 0..1) — для анализа темы."""
    try:
        r = int(col[1:3], 16) / 255.0
        g = int(col[3:5], 16) / 255.0
        b = int(col[5:7], 16) / 255.0
    except (ValueError, TypeError, IndexError):
        return 0.0, 0.0
    _h, l, s = colorsys.rgb_to_hls(r, g, b)
    return l, s


def _fit_dark(col, max_l=0.34):
    """Светлые темы (зима/сакура/пустыня) приглушает к тёмной базе, чтобы белый
    текст оставался читаемым; тёмные темы не трогает."""
    l, _s = _hsl_parts(col)
    if l <= max_l:
        return col
    lb = _hsl_parts(_UI_BASE)[0]
    t = (l - max_l) / max(0.001, l - lb)
    return blend(col, _UI_BASE, min(0.85, max(0.15, t)))


def ui_palette(save):
    """Единая палитра всех экранов, выводимая из выбранного фона (темы) змейки —
    той же, что рисуется на экранчике предпросмотра в настройках.

    Возвращает dict с ключами:
      bg1/bg2        — верх/низ градиентного фона экрана;
      mid/bot        — подложки панелей и нижних зон;
      panel/panel2   — карточки/секции (чуть светлее и темнее фона);
      border         — рамки в цвете границы темы;
      accent/accent_bright/accent_dark — акценты от темы (для малонасыщенных
      тем — фирменный зелёный игры);
      text/dim       — текст;
      btn1/btn2/btn_fg — единая градиентная пара основных кнопок.
    """
    tid = save.get("theme") if isinstance(save, dict) else None
    pal = _PAL_CACHE.get(tid)
    if pal is not None:
        return pal
    theme = THEME_BY_ID.get(tid) or THEMES[0]
    grad = theme.get("grad") or (theme["grid_a"], theme["grid_b"])
    bg1 = _fit_dark(grad[0])
    bg2 = _fit_dark(grad[1])
    border = blend(theme["border"], "#ffffff", 0.06)
    # акцент — от границы темы; почти серые границы (ночь/космос/туман)
    # заменяем фирменным зелёным, чтобы интерфейс не выцветал
    _l, sat = _hsl_parts(theme["border"])
    acc_base = theme["border"] if sat >= 0.15 else ACCENT
    accent = blend(acc_base, "#ffffff", 0.22)
    accent_bright = blend(acc_base, "#ffffff", 0.55)
    accent_dark = acc_base
    panel = blend(bg1, "#ffffff", 0.08)
    pal = {
        "bg1": bg1,
        "bg2": bg2,
        "mid": blend(bg1, _UI_BASE, 0.45),
        "bot": blend(bg2, _UI_BASE, 0.78),
        "panel": panel,
        "panel2": blend(panel, _UI_BASE, 0.38),
        "border": border,
        "accent": accent,
        "accent_bright": accent_bright,
        "accent_dark": accent_dark,
        "text": TEXT,
        "dim": "#8b949e",
        "btn1": accent,
        "btn2": blend(acc_base, "#000000", 0.5),
        "btn_fg": "#ffffff",
    }
    if len(_PAL_CACHE) > 64:
        _PAL_CACHE.clear()
    _PAL_CACHE[tid] = pal
    return pal


def round_pts(x1, y1, x2, y2, radius):
    return (
        x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
        x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
        x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
    )
def round_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    return canvas.create_polygon(round_pts(x1, y1, x2, y2, radius),
                                 smooth=True, **kwargs)
def gradient_bands(c, x1, y1, x2, y2, c1, c2, steps=22, tags=""):
    bh = (y2 - y1) / steps
    for i in range(steps):
        col = blend(c1, c2, i / max(1, steps - 1))
        c.create_rectangle(x1, y1 + i * bh - 1, x2, y1 + (i + 1) * bh + 1,
                           fill=col, outline="", tags=tags)
def seg_color(sel, i, need, tick):
    if sel == "rainbow":
        # квантование тика: цвет обновляется каждые 2 тика вместо каждого —
        # вдвое меньше itemconfig на длинной змейке, для глаза неотличимо
        tick -= tick % 2
        return hsv_hex((i * 14 + tick * 8) / 360, 0.85, 0.95)
    g = GRADIENTS.get(sel)
    if g:
        return blend(g[0], g[1], i / max(1, need - 1))
    if i == 0:
        return blend(sel, "#ffffff", 0.25)
    return blend(sel, BG, min(0.55, 0.06 * i))
def info_text(kind, item, save):
    lines = []
    if kind == "color":
        if item["id"] == "rainbow":
            lines.append("Переливающийся скин змейки")
        elif item["id"] in GRADIENTS:
            lines.append("Градиентный скин змейки")
        else:
            lines.append("Цвет змейки")
    elif kind == "theme":
        t = THEME_BY_ID[item["id"]]
        lines.append("Фон игрового поля")
        lines.append(f"Множитель монет и опыта: ×{t['bonus']:g}")
    elif kind == "food":
        f = FOOD_BY_ID[item["id"]]
        lines.append(f"Еда: +{f['value']} очков")
        lines.append(f"Шанс появления: {f['chance']:g}")
        st = save.get("stats")
        if isinstance(st, dict):
            fc = st.get("food_counts") or {}
            if fc.get(f["id"]):
                lines.append(f"Съедено: {fc[f['id']]}")
    else:
        lines.append("Аксессуар для головы змейки")
    if item.get("price"):
        lines.append(f"Цена: {item['price']} монет")
    if item.get("level", 1) > 1:
        lines.append(f"Открывается на {item['level']} уровне")
    return "\n".join(lines)