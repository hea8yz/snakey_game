import math
import random
import time
import tkinter as tk


from snakey_assets import sfx
from snakey_content import (


    ACCENT,
    ACCENT_DARK,
    BG,
    BLUE,
    BORDER,
    CELL,
    COLS,
    DIFF_SLIDER,
    DIFFICULTIES,
    DIM,
    FOOD_BY_ID,
    FOOD_ITEMS,
    GOLD,
    GRADIENTS,
    KEY_ALIASES,
    LOCKED_BG,
    MG2_SPOTS,
    MG3_ZONE_R,
    MG_DIFF_ORDER,
    MINIGAMES,
    PANEL,
    RED,
    ROWS,
    TEXT,
    THEMES,
    THEME_BY_ID,
    WARN,
)
from snakey_drawing import draw_acc, draw_food
from snakey_save import check_achievements, level_from_exp
from snakey_utils import (
    blend,
    gradient_bands,
    hsv_hex,
    round_pts,
    round_rect,
    seg_color,
)
from snakey_minigames import MinigameMixin
from snakey_widgets import Screen

class GameScreen(MinigameMixin, Screen):
    def __init__(self, master, app):
        super().__init__(master, app)
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=14, pady=(10, 4))
        self.score_var = tk.StringVar(value="Счёт: 0")
        self.diff_var = tk.StringVar()
        self.coins_var = tk.StringVar()
        tk.Label(head, textvariable=self.score_var, bg=BG, fg=TEXT,
                 font=(app.font_ui, 13, "bold")).pack(side="left")
        tk.Label(head, textvariable=self.diff_var, bg=BG, fg=DIM,
                 font=(app.font_ui, 11, "bold")).pack(side="left", expand=True)
        tk.Label(head, textvariable=self.coins_var, bg=BG, fg=GOLD,
                 font=(app.font_ui, 12, "bold")).pack(side="right")

        self.canvas = tk.Canvas(self, width=COLS * CELL, height=ROWS * CELL,
                                bg="#0f1418", highlightthickness=1,
                                highlightbackground=BORDER)
        self.canvas.pack(padx=12, pady=4)

        self.slider = tk.Canvas(self, width=COLS * CELL, height=86, bg=BG,
                                highlightthickness=0)
        self.slider.pack()

        # стройка (mg8): биндинг клика ОДИН раз на жизнь канваса. Раньше биндинг
        # добавлялся в _mg8_setup при каждом new_game, и после нескольких
        # рестартов один клик ставил несколько блоков и списывал очки многократно
        self.canvas.bind("<Button-1>", self._mg8_canvas_click, add="+")

        tk.Label(self, text="Стрелки / WASD — движение    P — пауза    R — заново"
                 "    C — воскреситься    B — стройка    Esc — меню",
                 bg=BG, fg=DIM, font=(app.font_ui, 9)).pack(pady=(2, 8))

        self.job = None
        self.game_over = True
        self.mode = "classic"
        self.low = False
        self._foods_dirty = True
        self._seg_active = 0
        self._fx_active = 0
        self.mg = None
        self.mg_diff = "normal"
        self.diff_key = "normal"
        self._dir_queue = []
        self._mgsnake_items = []
        self._mgsnake_active = 0
        self._tunnel_items = []
        self._dark_items = []
        self._food_born = {}
        self.mg8_build = False
        self.mg8_walls = set()
        self._mg8_wall_dirty = True
        self.cfg = DIFFICULTIES["normal"]
        self.theme = THEMES[0]
        self.revive_used = False
        self.eaten_count = 0
        self.delivered = 0
        self.carrying = None
        self.mg3_coins = 0
        self.mg_phase = None
        self.target_color = None
        self.base_hue = 0.0
        self.fruit_colors = {}
        self.time_left = 0.0
        self._time_shown = -1
        self.snake = []
        self.direction = (0, 1)
        self.next_direction = (0, 1)
        self.score = 0
        self.tick_count = 0
        self.speed = 150
        self.obstacles = set()
        self.particles = []
        self.popups = []
        self.foods = []
        self._seg_items = []
        self._shadow_items = []
        self._seg_shown = []
        self._seg_shshown = []
        self._seg_cells = []
        self._seg_scells = []
        self._seg_fills = []
        self._fx_items = []
        self.paused = False
        # пулы головы змейки и индикаторов мини-игр (см. _draw/_mg_indicator)
        self._head_items = []
        self._tongue_shown = False
        self._ring_col = None
        self._head_shown = False
        self._mgind_items = []
        self._dark_dirty = True
        self._shimmer_shown = False
        # --- субтики: плавное движение между тиками ---
        # _prev_snake - снимок позиций сегментов ДО последнего хода (клетки или
        # дробные "виртуальные" позиции после раннего поворота), _prog - прогресс
        # текущего интервала 0..1 (координата змейки x.pp), _tick_start - время
        # последнего тика. _turn_early - параллельный _dir_queue флаг "нажатие
        # случилось в первой половине клетки => поворот исполняется ранним тиком
        # на субтике x.50"; при нажатии позже - поворот на границе следующей
        # клетки (x+1), обычным тиком.
        self._prev_snake = []
        self._prog = 0.0
        self._tick_start = 0.0
        self._turn_early = []
        self._virtual_prev = None
        self._render_job = None
        self._early_job = None
        self._pts_cache = {}
        # перф 1.1.2: номер последнего нарисованного тика (рендер-кадры между тиками
        # при строгой сетке пиксельно идентичны - см. _render_loop); тик шиммера слайдера;
        # кэш цветов частиц
        self._last_render_tick = None
        self._shim_tick = -1
        self._fx_fills = []

    def on_show(self):
        self._cancel()
        self.new_game()

    def on_hide(self):
        self._cancel()

    def _cancel(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        if self._render_job is not None:
            self.after_cancel(self._render_job)
            self._render_job = None
        if self._early_job is not None:
            self.after_cancel(self._early_job)
            self._early_job = None

    def _start_render(self):
        if self._render_job is None and not self.game_over and not self.paused:
            self._render_job = self.after(30, self._render_loop)

    def _render_loop(self):
        """Кадры между тиками: обновляет _prog (субтик-координату x.pp),
        рисует интерполированное движение и исполняет ранний поворот."""
        self._render_job = None
        if self.game_over or self.paused or self.job is None:
            return
        p = (time.monotonic() - self._tick_start) * 1000.0 / max(1, self.speed)
        if self._dir_queue and self._turn_early and self._turn_early[0]:
            if p >= 0.5:
                self._fire_early()
                return
            if self._early_job is None:
                # точный таймер на субтик x.50
                self._early_job = self.after(
                    max(1, int((0.5 - p) * self.speed)), self._fire_early)
        self._prog = min(1.0, p)
        # перф 1.1.2: при строгой поклеточной отрисовке всё содержимое кадра зависит
        # только от tick_count, поэтому повторный _draw с тем же тиком даёт
        # пиксельно тот же кадр - пропускаем (раньше кадры дублировались каждые 30 мс
        # до следующего тика, что давало постоянную фоновую нагрузку и фризы)
        if not self.low and self.tick_count != self._last_render_tick:
            self._draw()
        self._start_render()

    def _fire_early(self):
        """Ранний тик: нажатие в первой половине клетки (координата < x.50)
        исполняет поворот на субтике x.50, срезая угол плавно и без рывка."""
        self._early_job = None
        if (self.game_over or self.paused or self.job is None
                or not self._dir_queue or not self._turn_early
                or not self._turn_early[0]):
            return
        self._cancel()
        p = min(1.0, (time.monotonic() - self._tick_start) * 1000.0
                / max(1, self.speed))
        # виртуальные позиции на момент поворота - чтобы рендер продолжился
        # ровно с того места, где змейка была видна (без скачка)
        self._virtual_prev = self._virtual_positions(p)
        self._tick()
        self._start_render()

    def _virtual_positions(self, p):
        prev = self._prev_snake
        out = []
        for i, cell in enumerate(self.snake):
            if i < len(prev):
                pr, pc = prev[i]
                if abs(pr - cell[0]) <= 1 and abs(pc - cell[1]) <= 1:
                    out.append((pr + (cell[0] - pr) * p,
                                pc + (cell[1] - pc) * p))
                    continue
            out.append((float(cell[0]), float(cell[1])))
        return out

    def _head_pos(self):
        """Логическая (целая) позиция головы для отрисовки.

        1.1.1: отрисовка строго по клеткам - без межклеточного скольжения
        (сегменты наезжали друг на друга и поворот выглядел не по клеткам).
        Суб-тики задают только момент раннего поворота (см. _fire_early)."""
        return (float(self.snake[0][0]), float(self.snake[0][1]))

    def new_game(self, mode=None):
        if mode is None:
            mode = getattr(self.app, "next_mode", None) or getattr(self, "mode", "classic")
        if mode != "classic" and mode not in MINIGAMES:
            mode = "classic"
        self.mode = mode
        self.app.next_mode = None
        level = level_from_exp(self.app.save.get("exp", 0))
        self.mg = None
        if mode == "classic":
            cfg = DIFFICULTIES.get(self.app.save.get("speed"), DIFFICULTIES["normal"])
            if cfg["level"] > level:
                cfg = DIFFICULTIES["normal"]
            self.diff_key = next((k for k, v in DIFFICULTIES.items()
                                  if v is cfg), "normal")
            self.diff_var.set(f"Ур. {level} · {cfg['label']}"
                              + (f" · {cfg['note']}" if cfg["note"] else ""))
        else:
            mg = MINIGAMES[mode]
            self.mg = mode
            diff_key = (getattr(self.app, "next_diff", None)
                        or getattr(self, "mg_diff", "normal"))
            if diff_key not in mg["diffs"]:
                diff_key = "normal"
            dcfg = mg["diffs"][diff_key]
            if dcfg["level"] > level:
                diff_key = "normal"
                dcfg = mg["diffs"]["normal"]
            self.mg_diff = diff_key
            self.diff_key = diff_key
            cfg = dict(dcfg)
            cfg["label"] = mg["label"]
            self.diff_var.set(f"{mg['icon']} {mg['label']} · "
                              f"{DIFFICULTIES[diff_key]['label']}"
                              + (f" · {cfg['time']} сек" if cfg["time"] else ""))
        self.app.next_diff = None
        self.cfg = cfg
        self.theme = self._theme()
        deadly = not cfg["wrap"] and self.mg != "mg3"
        self.canvas.config(bg=self.theme["grad"][0] if self.theme.get("grad")
                           else self.theme["grid_a"],
                           highlightbackground=DIFF_SLIDER[self.diff_key][0]
                           if deadly else self.theme["border"])
        self.revive_used = False
        self.eaten_count = 0
        self.delivered = 0
        self.carrying = None
        self.mg3_coins = 0
        self.mg_phase = None
        self.target_color = None
        self.base_hue = 0.0
        self.fruit_colors = {}
        self._dir_queue = []
        self._turn_early = []
        self._virtual_prev = None
        self._food_born = {}
        self.mg8_build = False
        t = cfg.get("time", 0)
        self.time_left = float(t) if isinstance(t, (int, float)) else 0.0
        self._time_shown = -1

        mid_y = ROWS // 2
        self.snake = [(mid_y, COLS // 2), (mid_y, COLS // 2 - 1), (mid_y, COLS // 2 - 2)]
        self._prev_snake = list(self.snake)
        self._prog = 0.0
        self._pts_cache = {}
        self.direction = (0, 1)
        self.next_direction = self.direction
        self.score = 0
        self.tick_count = 0
        self.speed = cfg["speed"]
        self.score_var.set("Счёт: 0")
        self.coins_var.set(f"◎  {self.app.save['coins']}")
        self.obstacles = set()
        if cfg["obstacles"]:
            self._spawn_obstacles(cfg["obstacles"])
        self.particles = []
        self.popups = []
        self.foods = []
        self._seg_items = []
        self._shadow_items = []
        self._seg_shown = []
        self._seg_shshown = []
        self._seg_cells = []
        self._seg_scells = []
        self._seg_fills = []
        self._fx_items = []
        self._fx_fills = []
        self._seg_active = 0
        self._fx_active = 0
        self._last_render_tick = None
        self._shim_tick = -1
        if self.mg == "mg1":
            self._spawn_food("apple")
            self._spawn_food("apple")
            self._spawn_food("apple")
        elif self.mg == "mg2":
            self._mg2_spawn_base()
        elif self.mg == "mg3":
            self._mg3_fill_apples()
            if random.random() < 0.8:
                self._spawn_extra_food()
        elif self.mg is not None:
            self._mg_setup()
        else:
            self._spawn_food("apple")
            if random.random() < 0.8:
                self._spawn_extra_food()
            if cfg.get("poison") and random.random() < 0.6:
                self._spawn_food("poison")
        self.paused = False
        self.game_over = False
        self.low = bool(self.app.save.get("low_spec", False))
        self._foods_dirty = True
        self._slider_dirty = True
        # в mg6 большой таймер живёт в полотне ползунка — расширяем его вниз,
        # чтобы таймер был ПОД блоком сложности, а не поверх текстов
        try:
            self.slider.configure(height=118 if self.mg == "mg6" else 86)
        except Exception:
            pass
        self._mg6_timer_items = []
        self._mg6_timer_val = None
        self._redraw_static()
        self._draw()
        self._schedule()
        self._start_render()

    def _schedule(self):
        self._cancel()
        self._tick_start = time.monotonic()
        # noinspection PyArgumentList
        self.job = self.after(self.speed, self._tick)

    def _theme(self):
        return THEME_BY_ID.get(self.app.save.get("theme"), THEMES[0])

    def _spawn_obstacles(self, count):
        mid_y, mid_c = ROWS // 2, COLS // 2
        tries = 0
        while len(self.obstacles) < count and tries < 800:
            tries += 1
            roll = random.random()
            if roll < 0.5:
                length = random.randint(2, 4)
                if random.random() < 0.5:
                    r = random.randint(2, ROWS - 3)
                    c0 = random.randint(2, COLS - 2 - length)
                    cells = [(r, c0 + i) for i in range(length)]
                else:
                    r0 = random.randint(2, ROWS - 2 - length)
                    c = random.randint(2, COLS - 3)
                    cells = [(r0 + i, c) for i in range(length)]
            elif roll < 0.85:
                arm = random.randint(1, 2)
                r0 = random.randint(2, ROWS - 3 - arm)
                c0 = random.randint(2, COLS - 3 - arm)
                cells = [(r0, c0 + i) for i in range(arm + 1)]
                cells += [(r0 + i, c0) for i in range(1, arm + 1)]
            else:
                cells = [(random.randint(2, ROWS - 3),
                          random.randint(2, COLS - 3))]
            if any(abs(r - mid_y) <= 1 and mid_c - 6 <= c <= mid_c + 7
                   for r, c in cells):
                continue
            if any(cell in self.obstacles for cell in cells):
                continue
            if len(self.obstacles) + len(cells) > count:
                continue
            too_close = False
            for r, c in cells:
                for orow, ocol in self.obstacles:
                    if max(abs(r - orow), abs(c - ocol)) <= 2:
                        too_close = True
                        break
                if too_close:
                    break
            if too_close:
                continue
            self.obstacles.update(cells)

    def _spawn_food(self, kind):
        occupied = set(self.snake) | self.obstacles | {f[1] for f in self.foods}
        free = [(r, c) for r in range(ROWS) for c in range(COLS)
                if (r, c) not in occupied]
        if not free:
            return None
        pos = random.choice(free)
        # вся еда — стандартного размера яблока (видна и на слабых ПК)
        self.foods.append((kind, pos, 1.0))
        self._food_born[pos] = self.tick_count
        self._foods_dirty = True
        return pos

    def _spawn_extra_food(self):
        owned = [f for f in FOOD_ITEMS[1:]
                 if f["id"] in self.app.save["owned_foods"]
                 and not any(k == f["id"] for k, *_ in self.foods)]
        if not owned:
            return
        pick = random.choices(owned, weights=[f["chance"] for f in owned])[0]
        self._spawn_food(pick["id"])

    def _spawn_mg3_apple(self):
        occupied = set(self.snake) | {f[1] for f in self.foods}
        free = [(r, c) for r in range(ROWS // 2) for c in range(COLS)
                if (r, c) not in occupied]
        if free:
            pos = random.choice(free)
            self.foods.append(("apple", pos, 1.0))
            self._food_born[pos] = self.tick_count
            self._foods_dirty = True

    def _mg3_fill_apples(self):
        """Держим на поле 3 яблока: больше еды — чаще доставка."""
        while sum(1 for k, *_ in self.foods if k == "apple") < 3:
            before = len(self.foods)
            self._spawn_mg3_apple()
            if len(self.foods) == before:
                break

    def _mg2_spawn_base(self):
        self.base_hue = random.random()
        self.target_color = hsv_hex(self.base_hue, 0.8, 0.95)
        self.mg_phase = "base"
        occupied = set(self.snake) | set(MG2_SPOTS)
        free = [(r, c) for r in range(2, ROWS - 2) for c in range(2, COLS - 2)
                if (r, c) not in occupied]
        if free:
            pos = random.choice(free)
            self.foods.append(("mgfruit", pos, 1.0))
            self.fruit_colors[pos] = self.target_color
            self._foods_dirty = True

    def _mg2_spawn_shades(self):
        step = self.cfg.get("shade_step", 0.05)
        spots = [s for s in MG2_SPOTS if s not in self.snake]
        random.shuffle(spots)
        for k, spot in enumerate(spots[:8]):
            color = (self.target_color if k == 0
                     else hsv_hex(self.base_hue + k * step, 0.8, 0.95))
            self.foods.append(("mgfruit", spot, 1.0))
            self.fruit_colors[spot] = color
            self._foods_dirty = True

    def _mg2_pick(self, eaten):
        color = self.fruit_colors.pop(eaten[1], None)
        if self.mg_phase == "base":
            self.mg_phase = "pick"
            self.eaten_count += 1
            self._mg2_spawn_shades()
            px = eaten[1][1] * CELL + CELL / 2
            py = eaten[1][0] * CELL + CELL / 2
            self.popups.append([px, py - 12, "Ищи цвет!", 10, BLUE])
            self._draw()
            self._schedule()
            return
        self.fruit_colors.clear()
        if color == self.target_color:
            self._end_game("ПОБЕДА!", ok=True)
        else:
            self._end_game("НЕВЕРНЫЙ ЦВЕТ!")

    def _mg3_reset(self):
        hr, hc = self.snake[0]
        self.popups.append([hc * CELL + CELL / 2, hr * CELL + CELL / 2 - 12,
                            "В начало!", 10, WARN])
        mid_y = ROWS // 2
        self.snake = [(mid_y, COLS // 2), (mid_y, COLS // 2 - 1),
                      (mid_y, COLS // 2 - 2)]
        self._prev_snake = list(self.snake)
        self._prog = 0.0
        self._turn_early = []
        self._virtual_prev = None
        self.direction = (0, 1)
        self.next_direction = self.direction
        self.carrying = None
        self._draw()
        self._schedule()

    @staticmethod
    def _draw_shade_fruit(c, cx, cy, color, simple=False, tag="food"):
        if not simple:
            c.create_oval(cx - 14, cy - 14, cx + 14, cy + 14, fill=color,
                          stipple="gray25", outline="", tags=tag)
        c.create_oval(cx - 9, cy - 9, cx + 9, cy + 9, fill=color,
                      outline=blend(color, "#000000", 0.35), tags=tag)
        c.create_oval(cx - 5, cy - 6, cx - 1, cy - 2,
                      fill=blend(color, "#ffffff", 0.55), outline="", tags=tag)
        c.create_oval(cx - 1, cy - 13, cx + 4, cy - 8, fill=ACCENT,
                      outline="", tags=tag)

    def on_key(self, event):
        key = event.keysym.lower()
        key = KEY_ALIASES.get(key, KEY_ALIASES.get(event.char.lower(), key))
        if key == "escape":
            self.app.show("MenuScreen")
            return
        if key == "r":
            self.new_game()
            return
        if self.game_over:
            if key in ("c", "v") and self.mode == "classic":
                self._try_revive()
            elif key == "return":
                self.new_game()
            return
        if self.job is None and not self.paused:
            # страховка: если игровой цикл остановился (потерянный after),
            # любой ввод моментально его оживляет
            self._schedule()
            self._start_render()
        moves = {
            "up": (-1, 0), "w": (-1, 0),
            "down": (1, 0), "s": (1, 0),
            "left": (0, -1), "a": (0, -1),
            "right": (0, 1), "d": (0, 1),
        }
        if key in moves:
            dr, dc = moves[key]
            if self.mg == "mg6" and dc != 0:
                return
            if self.mg == "mg8" and self.mg8_build:
                self._mg8_place(dr, dc)
                return
            self._queue_dir(dr, dc)
        elif key == "b" and self.mg == "mg8" and not self.game_over:
            self.mg8_build = not self.mg8_build
            self._draw()
        elif key == "p":
            self.paused = not self.paused
            if self.paused:
                self._cancel()
            else:
                self._schedule()
                # продолжаем ровно с той субтик-фазы, на которой поставили паузу
                self._tick_start = (time.monotonic()
                                    - self._prog * self.speed / 1000.0)
                self._start_render()
            self._draw()

    def _queue_dir(self, dr, dc):
        last = self._dir_queue[-1] if self._dir_queue else self.direction
        if (dr, dc) == last:
            return
        if ((dr, dc) == (-last[0], -last[1])
                and self.mg != "mg6" and last != (0, 0)):
            return
        if len(self._dir_queue) < 2:
            self._dir_queue.append((dr, dc))
            # субтики: нажатие при координате < x.50 - ранний поворот на субтике
            # x.50; позже - поворот на границе следующей клетки (x+1)
            self._turn_early.append(self._prog < 0.5)

    def _tick(self):
        """Обёртка: любая ошибка не останавливает игровой цикл."""
        try:
            self._tick_inner()
        except tk.TclError:
            # окно уже закрыто/уничтожено — тихо останавливаем цикл
            self._cancel()
        except Exception:
            import traceback
            traceback.print_exc()
            if not self.paused and not self.game_over:
                self._schedule()

    def _tick_inner(self):
        if self.paused or self.game_over:
            return
        vp = self._virtual_prev
        self._virtual_prev = None
        # снимок позиций ДО хода - по нему субтики интерполируют движение
        self._prev_snake = vp if vp is not None else list(self.snake)
        self._prog = 0.0
        self.tick_count += 1
        if self.cfg.get("time"):
            self.time_left -= self.speed / 1000
            shown = max(0, int(math.ceil(self.time_left)))
            if shown != self._time_shown:
                self._time_shown = shown
                self.diff_var.set(f"⏱ {shown} сек")
            if self.time_left <= 0:
                self._end_game("ВРЕМЯ ВЫШЛО!" if self.mg != "mg9"
                               else "90 СЕКУНД!", ok=self.mg == "mg9")
                return

        for p in self.particles:
            p[0] += p[2]
            p[1] += p[3]
            p[2] *= 0.92
            p[3] *= 0.92
            p[4] -= 1
        self.particles = [p for p in self.particles if p[4] > 0]
        for p in self.popups:
            p[1] -= 2.5
            p[3] -= 1
        self.popups = [p for p in self.popups if p[3] > 0]

        if self._dir_queue:
            nd = self._dir_queue.pop(0)
            if self._turn_early:
                self._turn_early.pop(0)
            if (self.mg == "mg6"
                    or nd != (-self.direction[0], -self.direction[1])):
                self.next_direction = nd
        if self.mg == "mg6":
            self.direction = self.next_direction
            self._mg6_tick()
            return
        if self.mg == "mg8" and self.mg8_build:
            # режим стройки: змейка замирает (стрелки/клик ставят блоки),
            # ИИ-змейка продолжает двигаться — это цена стройки
            if not self._mg_after_tick():
                return
            self._draw()
            self._schedule()
            return
        self.direction = self.next_direction
        dr, dc = self.direction
        head_r, head_c = self.snake[0]
        new_r, new_c = head_r + dr, head_c + dc

        if self.cfg["wrap"]:
            new_r %= ROWS
            new_c %= COLS
        elif not (0 <= new_r < ROWS and 0 <= new_c < COLS):
            if self.mg == "mg3":
                self._mg3_reset()
                return
            self._end_game("ВЗРЫВ О СТЕНУ!")
            return
        new_head = (new_r, new_c)

        if new_head in self.snake or new_head in self.obstacles \
                or (self.mg == "mg8" and new_head in self.mg8_walls):
            self._end_game()
            return

        self.snake.insert(0, new_head)

        eaten = next((f for f in self.foods if f[1] == new_head), None)
        if eaten is not None:
            self.foods.remove(eaten)
            self._foods_dirty = True
            if eaten[0] == "poison":
                px = eaten[1][1] * CELL + CELL / 2
                py = eaten[1][0] * CELL + CELL / 2
                if not self.low:
                    for _ in range(10):
                        ang = random.uniform(0, 2 * math.pi)
                        spd = random.uniform(1.5, 3.5)
                        self.particles.append([px, py, math.cos(ang) * spd,
                                               math.sin(ang) * spd,
                                               random.randint(6, 10), "#7cb342"])
                self._end_game("ОТРАВЛЕНА!")
                return
            if self.mg == "mg2":
                self._mg2_pick(eaten)
                return
            if self.mg == "mg3":
                self.carrying = eaten[0]
                sfx("eat")
                self._mg3_fill_apples()
                # купленные фрукты появляются с теми же шансами, что в обычном режиме
                if eaten[0] == "apple":
                    if (not any(k not in ("apple", "poison")
                                for k, *_ in self.foods)
                            and random.random() < 0.8):
                        self._spawn_extra_food()
                elif random.random() < FOOD_BY_ID[eaten[0]]["chance"]:
                    self._spawn_extra_food()
            elif self.mg == "mg5" and eaten[0] == "golden":
                self.score += 5
                self.speed = self.cfg["speed"]
                sfx("coin")
                self.score_var.set(f"Счёт: {self.score}")
                px = eaten[1][1] * CELL + CELL / 2
                py = eaten[1][0] * CELL + CELL / 2
                self.popups.append([px, py - 10, "+5 ⚡", 10, GOLD])
                # золотая еда сбрасывает разгон — шанс респавна снижен
                if random.random() < 0.12:
                    self._spawn_food("golden")
            else:
                info = FOOD_BY_ID[eaten[0]]
                self.eaten_count += 1
                self.score += info["value"]
                sfx("eat")
                self.score_var.set(f"Счёт: {self.score}")
                # скорость меняется только там, где она вообще растёт от еды
                # (step > 0). В mg5 step=0, а min=базовая скорость — старый код
                # max(min, speed-step) СБРАСЫВАЛ разгон молнии любым яблоком.
                if self.cfg["step"] > 0:
                    self.speed = max(self.cfg["min"],
                                     self.speed - self.cfg["step"])
                px = eaten[1][1] * CELL + CELL / 2
                py = eaten[1][0] * CELL + CELL / 2
                self.popups.append([px, py - 10, f"+{info['value']}", 9, info["color"]])
                if not self.low:
                    for _ in range(8):
                        ang = random.uniform(0, 2 * math.pi)
                        spd = random.uniform(1.2, 3.2)
                        self.particles.append([px, py, math.cos(ang) * spd,
                                               math.sin(ang) * spd,
                                               random.randint(5, 9), info["color"]])
                    round_rect(self.canvas, px - 16, py - 16, px + 16,
                               py + 16, 8, fill=info["color"],
                               stipple="gray25", outline="", tags="fx")
                if self.mg == "mg1":
                    self._spawn_food("apple")
                elif eaten[0] == "apple":
                    self._spawn_food("apple")
                    if (not any(k not in ("apple", "poison")
                                for k, *_ in self.foods)
                            and random.random() < 0.8):
                        self._spawn_extra_food()
                elif random.random() < info["chance"]:
                    self._spawn_extra_food()
                if (self.cfg.get("poison")
                        and sum(1 for k, *_ in self.foods if k == "poison") < 2
                        and random.random() < 0.3):
                    self._spawn_food("poison")
                self._mg_eat_hook(eaten, info)
                if self.game_over:
                    return
        if eaten is None or self.mg in ("mg3", "mg8") \
                or (self.mg == "mg5" and eaten[0] == "golden"):
            self.snake.pop()

        if self.mg == "mg3" and self.carrying:
            hx = (new_c + 0.5) * CELL
            hy = (new_r + 0.5) * CELL
            zx = COLS * CELL / 2
            zy = ROWS * CELL
            if (hx - zx) ** 2 + (hy - zy) ** 2 <= MG3_ZONE_R ** 2:
                kind = self.carrying
                val = 12 if kind == "apple" else 12 + FOOD_BY_ID[kind]["value"] * 3
                self.mg3_coins += val
                self.carrying = None
                self.delivered += 1
                sfx("coin")
                self.score = self.delivered
                self.score_var.set(f"Яблоки: {self.delivered}")
                self.popups.append([hx, hy - 14, f"+{val} ◎", 10, GOLD])
                if not self.low:
                    for _ in range(8):
                        ang = random.uniform(0, 2 * math.pi)
                        spd = random.uniform(1.2, 3.0)
                        self.particles.append([hx, hy, math.cos(ang) * spd,
                                               math.sin(ang) * spd,
                                               random.randint(5, 9), GOLD])

        if self.mg not in (None, "mg1", "mg2", "mg3") \
                and not self._mg_after_tick():
            return

        self._draw()
        self._schedule()

    def _revive_cost(self):
        return min(500, 30 + self.score * 2)

    def _try_revive(self):
        if self.revive_used or not self.game_over or self.mode != "classic":
            return
        cost = self._revive_cost()
        if self.app.save.get("coins", 0) < cost:
            return
        self.app.save["coins"] -= cost
        self.app.commit()
        self.coins_var.set(f"◎  {self.app.save['coins']}")
        sfx("coin")
        self.revive_used = True
        st = self.app.save.get("stats")
        if isinstance(st, dict):
            st["revives"] = st.get("revives", 0) + 1
        mid_y = ROWS // 2
        self.snake = [(mid_y, COLS // 2), (mid_y, COLS // 2 - 1),
                      (mid_y, COLS // 2 - 2)]
        self._prev_snake = list(self.snake)
        self._prog = 0.0
        self._turn_early = []
        self._virtual_prev = None
        self.direction = (0, 1)
        self.next_direction = self.direction
        self.game_over = False
        self.paused = False
        self._draw()
        self._schedule()

    def _end_game(self, title="ИГРА ОКОНЧЕНА", ok=False):
        self.game_over = True
        mode = self.mode
        if ok:
            sfx("win")
        else:
            sfx("death" if mode == "classic" else "lose")
        reward = self.cfg["reward"] * self.theme.get("bonus", 1.0)
        exp_mult = self.cfg["exp_reward"] * self.theme.get("bonus", 1.0)
        if mode == "mg2":
            if ok:
                earned = round(10 * reward)
                exp_gain = round(18 * exp_mult)
            else:
                earned = 0
                exp_gain = round(3 * exp_mult)
        elif mode == "mg3":
            earned = round(self.mg3_coins * reward)
            exp_gain = round(self.delivered * 6 * exp_mult)
        elif mode == "mg4":
            if ok:
                earned = round(self.cfg["target"] * 5 * reward)
                exp_gain = round(self.cfg["target"] * 3 * exp_mult)
            else:
                earned = round(self.eaten_count * 1.5 * reward)
                exp_gain = round(self.eaten_count * exp_mult)
        elif mode == "mg5":
            earned = round(self.score * 0.5 * reward)
            exp_gain = round(self.score * exp_mult)
        elif mode == "mg6":
            secs = self.score if isinstance(self.score, (int, float)) else 0.0
            earned = round(secs * 1.2 * reward)
            exp_gain = round(secs * 0.8 * exp_mult)
        elif mode == "mg7":
            earned = round(self.score * 1.0 * reward)
            exp_gain = round(self.score * exp_mult)
        elif mode == "mg8":
            if ok:
                earned = round(35 * reward)
                exp_gain = round(40 * exp_mult)
            else:
                earned = round(self.eaten_count * reward)
                exp_gain = round(self.eaten_count * exp_mult)
        elif mode == "mg9":
            if ok:
                earned = round((25 + self.score) * reward)
                exp_gain = round((30 + self.score) * exp_mult)
            else:
                earned = round(self.score * 0.5 * reward)
                exp_gain = round(self.score * exp_mult)
        elif mode == "mg10":
            earned = round(self.score * 0.8 * reward)
            exp_gain = round(self.score * exp_mult)
        else:
            earned = round(self.score * 0.6 * reward)
            exp_gain = round(self.score * exp_mult)
        old_level = level_from_exp(self.app.save.get("exp", 0))
        self.app.save["exp"] = self.app.save.get("exp", 0) + exp_gain
        new_level = level_from_exp(self.app.save["exp"])
        if new_level > old_level:
            self.app.save["pending_level"] = new_level
        self.app.save["coins"] = self.app.save.get("coins", 0) + earned
        st = self.app.save.get("stats")
        if not isinstance(st, dict):
            st = {}
            self.app.save["stats"] = st
        for k in ("best_score", "coins_earned", "games", "apples",
                  "mg1_best", "mg2_wins", "mg3_best", "mg3_apples",
                  "mg4_best", "mg5_best", "mg6_best", "mg7_best",
                  "mg8_wins", "mg9_wins", "mg10_best",
                  "deaths", "wins", "mg_games", "score_total", "revives"):
            st.setdefault(k, 0)
        st["games"] += 1
        st["coins_earned"] += earned
        if mode != "classic":
            st["mg_games"] += 1
        if ok:
            st["wins"] += 1
        else:
            st["deaths"] += 1
        try:
            st["score_total"] += int(self.score)
        except (TypeError, ValueError):
            pass
        if mode == "mg1":
            st["apples"] += self.eaten_count
            st["mg1_best"] = max(st["mg1_best"], self.score)
        elif mode == "mg2":
            if ok:
                st["mg2_wins"] += 1
        elif mode == "mg3":
            st["apples"] += self.delivered
            st["mg3_apples"] += self.delivered
            st["mg3_best"] = max(st["mg3_best"], self.delivered)
        elif mode in ("mg4", "mg5", "mg6", "mg7", "mg10"):
            best_val = int(self.score) if mode == "mg6" else self.score
            st[mode + "_best"] = max(st[mode + "_best"], best_val)
            st["apples"] += self.eaten_count
        elif mode == "mg8":
            if ok:
                st["mg8_wins"] += 1
        elif mode == "mg9":
            if ok:
                st["mg9_wins"] += 1
        else:
            st["apples"] += self.eaten_count
            st["best_score"] = max(st["best_score"], self.score)
            if self.score > self.app.save["highscore"]:
                self.app.save["highscore"] = self.score
        check_achievements(self.app.save)
        self.app.commit()
        self.coins_var.set(f"◎  {self.app.save['coins']}")
        self._draw()
        c = self.canvas
        cxm = COLS * CELL / 2
        cy = ROWS * CELL / 2
        cost = self._revive_cost()
        is_mg = mode != "classic"
        can_revive = (not is_mg and not self.revive_used
                      and self.app.save.get("coins", 0) >= cost)
        if mode == "mg1":
            score_line = f"Яблоки: {self.score}      Рекорд: {st['mg1_best']}"
            coin_line = f"+{earned} монет"
            if reward != 1.0:
                coin_line += f"  (×{reward:g})"
        elif mode == "mg2":
            score_line = "Цвет найден!" if ok else "Это был другой оттенок…"
            if ok:
                coin_line = f"+{earned} монет"
                if reward != 1.0:
                    coin_line += f"  (×{reward:g})"
            else:
                coin_line = "Без награды"
        elif mode == "mg3":
            score_line = (f"Доставлено: {self.delivered}      "
                          f"Рекорд: {st['mg3_best']}")
            coin_line = f"+{earned} монет  ({self.mg3_coins} × {reward:g})"
        elif mode == "mg6":
            score_line = (f"Время: {self.score:.1f} с      "
                          f"Рекорд: {st['mg6_best']} с")
            coin_line = f"+{earned} монет  ({self.score:.0f} с × {reward:g})"
        elif mode in ("mg4", "mg5", "mg7", "mg10"):
            score_line = (f"Счёт: {self.score}      "
                          f"Рекорд: {st[mode + '_best']}")
            coin_line = f"+{earned} монет"
            if reward != 1.0:
                coin_line += f"  (×{reward:g})"
        elif mode == "mg8":
            score_line = "Змейка заперта!" if ok else "Она съела всю еду…"
            coin_line = f"+{earned} монет" if earned else "Без награды"
            if reward != 1.0 and earned:
                coin_line += f"  (×{reward:g})"
        elif mode == "mg9":
            score_line = ("90 секунд выдержаны!" if ok
                          else f"Счёт: {self.score}")
            coin_line = f"+{earned} монет"
            if reward != 1.0:
                coin_line += f"  (×{reward:g})"
        else:
            score_line = (f"Счёт: {self.score}      "
                          f"Рекорд: {self.app.save['highscore']}")
            coin_line = f"+{earned} монет"
            if reward != 1.0:
                coin_line += f"  (×{reward:g})"
        title_col = ACCENT if ok else RED
        icon = ("🏆" if ok else (MINIGAMES[mode]["icon"] if mode in MINIGAMES
                                 else "💀"))
        big_title = f"{icon} {title}"
        round_rect(c, cxm - 194, cy - 78, cxm + 194, cy + 86, 18,
                   fill="#000000", stipple="gray25", outline="",
                   tags="overlay")
        round_rect(c, cxm - 190, cy - 82, cxm + 190, cy + 82, 18,
                   fill=PANEL, outline=blend(title_col, "#000000", 0.3),
                   tags="overlay")
        gradient_bands(c, cxm - 189, cy - 81, cxm + 189, cy - 76,
                       title_col, PANEL, 3, tags="overlay")
        round_rect(c, cxm - 70, cy - 82, cxm + 70, cy - 75, 4,
                   fill=title_col, outline="", tags="overlay")
        c.create_text(cxm + 2, cy - 50, text=big_title,
                      font=(self.app.font_title, 17, "bold"),
                      fill="#000000", tags="overlay")
        c.create_text(cxm, cy - 52, text=big_title,
                      font=(self.app.font_title, 17, "bold"),
                      fill=title_col, tags="overlay")
        c.create_text(cxm, cy - 22, text=score_line,
                      font=(self.app.font_ui, 12, "bold"), fill=TEXT,
                      tags="overlay")
        round_rect(c, cxm - 150, cy - 9, cxm + 150, cy + 15, 10,
                   fill=LOCKED_BG, outline="", tags="overlay")
        c.create_text(cxm, cy + 3, text=coin_line,
                      font=(self.app.font_ui, 12, "bold"), fill=GOLD,
                      tags="overlay")
        c.create_text(cxm, cy + 30, text=f"+{exp_gain} EXP · уровень {new_level}",
                      font=(self.app.font_ui, 11, "bold"), fill=BLUE,
                      tags="overlay")
        if can_revive:
            round_rect(c, cxm - 168, cy + 42, cxm + 168, cy + 64, 10,
                       fill=blend(ACCENT_DARK, "#000000", 0.2),
                       outline=ACCENT_DARK, tags="overlay")
            c.create_text(cxm, cy + 53,
                          text=f"C — воскреситься ({cost} монет)",
                          font=(self.app.font_ui, 11, "bold"), fill=ACCENT,
                          tags="overlay")
            c.create_text(cxm, cy + 74,
                          text="R — заново      Esc — в меню",
                          font=(self.app.font_ui, 10), fill=DIM, tags="overlay")
        else:
            c.create_text(cxm, cy + 56,
                          text="R — заново      Esc — в меню",
                          font=(self.app.font_ui, 10), fill=DIM, tags="overlay")

    def _draw_decor(self, c):
        style = self.theme.get("decor")
        if not style:
            return
        rng = random.Random(7)
        w, h = COLS * CELL, ROWS * CELL
        if style == "stars":
            for _ in range(18):
                x, y = rng.uniform(4, w - 4), rng.uniform(4, h - 4)
                s = rng.uniform(0.6, 1.6)
                c.create_oval(x - s, y - s, x + s, y + s, fill="#cdd9e5",
                              outline="", stipple="gray50")
        elif style == "snow":
            for _ in range(20):
                x, y = rng.uniform(4, w - 4), rng.uniform(4, h - 4)
                s = rng.uniform(1.2, 2.4)
                c.create_oval(x - s, y - s, x + s, y + s, fill="#ffffff",
                              outline="", stipple="gray50")
        elif style == "flowers":
            for _ in range(10):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                col = rng.choice(("#ffffff", "#ffe14d", "#ffb3d9"))
                for a in range(4):
                    px = x + math.cos(a * 1.571) * 2.6
                    py = y + math.sin(a * 1.571) * 2.6
                    c.create_oval(px - 1.8, py - 1.8, px + 1.8, py + 1.8,
                                  fill=col, outline="")
                c.create_oval(x - 1.3, y - 1.3, x + 1.3, y + 1.3,
                              fill="#ffe14d", outline="")
        elif style == "bushes":
            for _ in range(10):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                s = rng.uniform(3, 6)
                c.create_oval(x - s, y - s * 0.7, x + s, y + s * 0.7,
                              fill="#1a2a1e", outline="", stipple="gray50")
        elif style == "stones":
            for _ in range(10):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                s = rng.uniform(2, 4.5)
                c.create_oval(x - s, y - s * 0.7, x + s, y + s * 0.7,
                              fill="#b08d4a", outline="", stipple="gray25")
        elif style == "glow":
            for _ in range(8):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                s = rng.uniform(4, 9)
                c.create_oval(x - s, y - s, x + s, y + s,
                              fill=rng.choice(("#7c3aed", "#00e5ff", "#f778ba")),
                              outline="", stipple="gray25")
        elif style == "petals":
            for _ in range(14):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                s = rng.uniform(1.5, 3)
                c.create_oval(x - s, y - s * 0.55, x + s, y + s * 0.55,
                              fill=rng.choice(("#ffb3d9", "#ffc2e0")),
                              outline="", stipple="gray50")
        elif style == "bubbles":
            for _ in range(10):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                s = rng.uniform(2, 5)
                c.create_oval(x - s, y - s, x + s, y + s, outline="#8fd4ff",
                              stipple="gray25")
        elif style == "leaves":
            for _ in range(12):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                s = rng.uniform(2, 4)
                c.create_oval(x - s, y - s * 0.5, x + s, y + s * 0.5,
                              fill=rng.choice(("#d98f2b", "#c2542b", "#e0b23e")),
                              outline="", stipple="gray50")
        elif style == "embers":
            for _ in range(10):
                x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
                s = rng.uniform(1, 2.5)
                c.create_oval(x - s, y - s, x + s, y + s,
                              fill=rng.choice(("#ff6b35", "#ff9f1c", "#d93a2b")),
                              outline="", stipple="gray50")
        elif style == "aurora":
            for i in range(4):
                x = 60 + i * (w - 120) / 3
                c.create_polygon(x - 20, 0, x + 20, 0, x + 70, h, x - 70, h,
                                 fill=("#3fff9e", "#3fd0ff", "#b03fff", "#3fff9e")[i],
                                 stipple="gray12", outline="")

    def _redraw_static(self):
        c = self.canvas
        c.delete("all")
        w, h = COLS * CELL, ROWS * CELL
        if self.low:
            c.create_rectangle(0, 0, w, h, fill=self.theme["grid_a"],
                               outline="")
        elif self.theme.get("grad"):
            gradient_bands(c, 0, 0, w, h, self.theme["grad"][0],
                           self.theme["grad"][1], 16)
            self._draw_decor(c)
        else:
            for r in range(ROWS):
                for col in range(COLS):
                    if (r + col) % 2:
                        c.create_rectangle(col * CELL, r * CELL,
                                           (col + 1) * CELL, (r + 1) * CELL,
                                           fill=self.theme["grid_b"],
                                           outline="")
            self._draw_decor(c)
        for r, col in self.obstacles:
            x1, y1 = col * CELL + 1, r * CELL + 1
            x2, y2 = (col + 1) * CELL - 1, (r + 1) * CELL - 1
            c.create_rectangle(x1, y1, x2, y2, fill="#7a828c", outline="#4a5158")
            c.create_line(x1 + 2, (y1 + y2) / 2, x2 - 2, (y1 + y2) / 2,
                          fill="#5d646d")
        if not self.cfg["wrap"] and self.mg != "mg3":
            for rect in ((0, 0, w, 12), (0, h - 12, w, h),
                         (0, 0, 12, h), (w - 12, 0, w, h)):
                c.create_rectangle(*rect, fill="#000000", stipple="gray25",
                                   outline="")
        if self.mg == "mg3":
            zx = w / 2
            c.create_arc(zx - MG3_ZONE_R, h - MG3_ZONE_R,
                         zx + MG3_ZONE_R, h + MG3_ZONE_R, start=0, extent=180,
                         style="pieslice", fill=GOLD, outline="#b8860b", width=3)
            c.create_arc(zx - MG3_ZONE_R + 9, h - MG3_ZONE_R + 9,
                         zx + MG3_ZONE_R - 9, h + MG3_ZONE_R - 9,
                         start=0, extent=180, style="arc",
                         outline="#fff3c4", width=2)
        self._seg_items = []
        self._shadow_items = []
        self._seg_shown = []
        self._seg_shshown = []
        self._seg_cells = []
        self._seg_scells = []
        self._seg_fills = []
        self._fx_items = []
        self._fx_fills = []
        self._seg_active = 0
        self._fx_active = 0
        self._mgsnake_items = []
        self._mgsnake_active = 0
        self._tunnel_items = []
        self._dark_items = []
        self._mg8_wall_dirty = True
        self._head_items = []
        self._tongue_shown = False
        self._ring_col = None
        self._head_shown = False
        self._mgind_items = []
        self._dark_dirty = True
        self._shimmer_shown = False

    def _draw_slider(self):
        c = self.slider
        w = COLS * CELL
        key = self.diff_key if self.diff_key in MG_DIFF_ORDER else "normal"
        idx = MG_DIFF_ORDER.index(key)
        seg_w = (w - 24 - 3 * 10) // 4
        y0, y1 = 4, 22
        if getattr(self, "_slider_dirty", True):
            # полная отрисовка только при смене режима/сложности,
            # дальше каждый тик двигается только полоска-блик
            self._slider_dirty = False
            self._mg6_timer_items = []
            self._shimmer_shown = False
            c.delete("all")
            self._slider_shimmer = []
            for i, dk in enumerate(MG_DIFF_ORDER):
                bright, dimc = DIFF_SLIDER[dk]
                x0 = 12 + i * (seg_w + 10)
                if i <= idx:
                    round_rect(c, x0, y0, x0 + seg_w, y1, 9, fill=bright,
                               outline="")
                else:
                    round_rect(c, x0, y0, x0 + seg_w, y1, 9,
                               fill=blend(dimc, BG, 0.35), outline="")
            if not self.low:
                for i in range(idx + 1):
                    x0 = 12 + i * (seg_w + 10)
                    self._slider_shimmer.append(
                        c.create_rectangle(x0, y0 + 3, x0 + 10, y1 - 3,
                                           fill="#ffffff", stipple="gray12",
                                           outline="", state="hidden"))
            # статические подписи: создаются один раз за игру (вместе с delete("all"))
            bright = DIFF_SLIDER[key][0]
            c.create_text(w / 2, 36,
                          text=f"СЛОЖНОСТЬ: {DIFFICULTIES[key]['label']}",
                          font=(self.app.font_title, 11, "bold"), fill=bright)
            c.create_text(w / 2, 55,
                          text=f"◎ ×{self.cfg['reward']:g}    ⭐ ×{self.cfg['exp_reward']:g}",
                          font=(self.app.font_ui, 10, "bold"), fill=GOLD)
            parts = ["проходимые границы" if self.cfg["wrap"]
                     else "смертельные стены"]
            if self.cfg.get("obstacles"):
                parts.append(f"препятствия: {self.cfg['obstacles']}")
            if self.cfg.get("poison"):
                parts.append("ядовитые фрукты")
            if self.cfg.get("time"):
                parts.append(f"таймер {self.cfg['time']} с")
            if self.mg and MINIGAMES[self.mg].get("goal"):
                parts.append(MINIGAMES[self.mg]["goal"])
            c.create_text(w / 2, 72, text=" · ".join(parts),
                          font=(self.app.font_ui, 9), fill=DIM)
        if not self.low:
            sh_items = getattr(self, "_slider_shimmer", [])
            if sh_items and not self._shimmer_shown:
                # перф: state переключается один раз, дальше каждый кадр только coords
                for it in sh_items:
                    c.itemconfig(it, state="normal")
                self._shimmer_shown = True
            if self._shim_tick != self.tick_count:
                # перф 1.1.2: смещение шиммера меняется только с тиком - не дёргаем
                # coords каждый кадр
                self._shim_tick = self.tick_count
                for i, it in enumerate(sh_items):
                    x0 = 12 + i * (seg_w + 10)
                    off = (self.tick_count * 3) % (seg_w + 24) - 12
                    c.coords(it, x0 + off, y0 + 3, x0 + off + 10, y1 - 3)

    def _draw_foods(self, phase, simple, only_pop=False):
        c = self.canvas
        for fd in self.foods:
            kind, (r, col) = fd[0], fd[1]
            born = self._food_born.get((r, col), 0)
            # перф 1.1.2: стабильная еда (анимация появления закончилась) рисуется
            # под тегом foodst и не пересоздаётся при анимации соседней еды;
            # еда без записи в _food_born (мг-фрукты) считается всегда «живой»
            popping = (born is not None and 0 <= self.tick_count - born < 4)
            if only_pop and not popping:
                continue
            fx = col * CELL + CELL / 2
            fy = r * CELL + CELL / 2
            tag = "food" if (popping or simple) else "foodst"
            if kind == "mgfruit":
                self._draw_shade_fruit(c, fx, fy,
                                       self.fruit_colors.get((r, col), RED),
                                       simple, tag)
            else:
                scale = (fd[2] if len(fd) > 2 else 1.0) \
                    * min(1.0, 0.35 + 0.22 * (self.tick_count - born))
                draw_food(c, fx, fy, kind, phase, simple=simple,
                          scale=scale, tags=tag)

    def _draw(self):
        c = self.canvas
        c.delete("headacc", "fx", "overlay", "mgfx")
        if self.mg == "mg6":
            self._mg6_draw()
        phase = self.tick_count * 0.35
        if self.low:
            if self._foods_dirty:
                c.delete("food", "foodst")
                self._draw_foods(0.0, True)
                self._foods_dirty = False
                self._dark_dirty = True
        else:
            # перерисовываем еду только когда она изменилась или играет
            # анимация появления — иначе оставляем как есть (перф);
            # 1.1.2: при анимации пересоздаются только «выезжающие» фрукты (тег food),
            # стабильные (foodst) не трогаются; окно анимации 4 тика - раньше
            # фрукт застывал на 79% размера, не дорисовываясь до полного
            pop_active = any(
                self.tick_count - self._food_born.get(f[1], 0) < 4
                for f in self.foods)
            if self._foods_dirty:
                c.delete("food", "foodst")
                self._draw_foods(phase, False)
                self._foods_dirty = False
                self._dark_dirty = True
            elif pop_active:
                c.delete("food")
                self._draw_foods(phase, False, only_pop=True)
                self._dark_dirty = True

        sel = self.app.save.get("selected", ACCENT)
        need = len(self.snake)
        pool = self._seg_items
        shadows = self._shadow_items
        while len(pool) < need:
            sh = c.create_polygon(-60, -60, -48, -60, -48, -48, -60, -48,
                                  smooth=True, fill="#000000", stipple="gray50",
                                  outline="", tags="shadow", state="hidden")
            seg = c.create_polygon(-60, -60, -48, -60, -48, -48, -60, -48,
                                   smooth=True, outline="", tags="seg",
                                   state="hidden")
            shadows.append(sh)
            pool.append(seg)
            self._seg_shown.append(False)
            self._seg_shshown.append(False)
            self._seg_cells.append(None)
            self._seg_scells.append(None)
            self._seg_fills.append(None)
            self._dark_dirty = True
        shown = self._seg_shown
        shshown = self._seg_shshown
        cells = self._seg_cells
        scells = self._seg_scells
        fills = self._seg_fills
        # тени со stipple очень дорогие: только у первых сегментов,
        # у длинной змейки дальше они всё равно не читаются
        shadow_need = 0 if self.low else min(need, 24)
        for i in range(max(self._seg_active, need)):
            want = i < need
            if shown[i] != want:
                c.itemconfig(pool[i], state="normal" if want else "hidden")
                shown[i] = want
            wsh = want and i < shadow_need
            if shshown[i] != wsh:
                c.itemconfig(shadows[i], state="normal" if wsh else "hidden")
                shshown[i] = wsh
        # субтики: каждый кадр сегменты рисуются между prev и текущей клеткой
        # (lerp по _prog). Позиция квантуется (20 шагов у головы, 5 дальше) и
        # полигоны берутся из кэша - round_pts не пересчитывается на каждый кадр
        # 1.1.1: строго по клеткам - сегменты рисуются в логических клетках,
        # без межклеточного лерпа (он давал наезды сегментов и "слишком
        # плавное/быстрое" движение). Суб-тики задают только момент поворота.
        pts_cache = self._pts_cache
        for i in range(need):
            r, col = self.snake[i]
            pad = 2 if i == 0 else 3
            key = (r, col, pad)
            if cells[i] != key:
                pts = pts_cache.get(key)
                if pts is None:
                    x1, y1 = col * CELL + pad, r * CELL + pad
                    x2, y2 = (col + 1) * CELL - pad, (r + 1) * CELL - pad
                    pts = round_pts(x1, y1, x2, y2, 7 if i == 0 else 5)
                    if len(pts_cache) > 8192:
                        pts_cache.clear()
                    pts_cache[key] = pts
                c.coords(pool[i], *pts)
                cells[i] = key
                if i < shadow_need and scells[i] != key:
                    c.coords(shadows[i], *(v + 4 for v in pts))
                    scells[i] = key
            color = seg_color(sel, i, need, self.tick_count)
            if fills[i] != color:
                c.itemconfig(pool[i], fill=color)
                fills[i] = color
        self._seg_active = need

        hr, hc = self._head_pos()
        cx, cy = hc * CELL + CELL / 2, hr * CELL + CELL / 2
        ring = (blend(GRADIENTS[sel][1], "#ffffff", 0.3) if sel in GRADIENTS
                else hsv_hex((self.tick_count * 8) / 360, 0.85, 0.95)
                if sel == "rainbow" else blend(sel, "#ffffff", 0.5))
        # голова — пул из 4 items (кольцо, 2 глаза, язычок): вместо create+delete
        # каждый тик только coords/itemconfig — меньше работы canvas на длинной
        # змейке и высоких скоростях
        hi = self._head_items
        if not hi:
            hi = self._head_items = [
                c.create_oval(-40, -40, -39, -39, outline=ring, width=2,
                              tags="headp", state="hidden"),
                c.create_oval(-40, -40, -39, -39, fill="#06220c", outline="",
                              tags="headp", state="hidden"),
                c.create_oval(-40, -40, -39, -39, fill="#06220c", outline="",
                              tags="headp", state="hidden"),
                c.create_line(-40, -40, -39, -39, fill=RED, width=2,
                              tags="headp", state="hidden"),
            ]
            self._tongue_shown = False
        if ring != self._ring_col:
            c.itemconfig(hi[0], outline=ring)
            self._ring_col = ring
        c.coords(hi[0], hc * CELL, hr * CELL, (hc + 1) * CELL, (hr + 1) * CELL)
        if not self._head_shown:
            # перф: state переключается один раз, а не каждый кадр
            c.itemconfig(hi[0], state="normal")
            self._head_shown = True
        dx, dy = self.direction[1], self.direction[0]
        px, py = -dy, dx
        show_tongue = not self.game_over and self.tick_count % 9 < 3
        if show_tongue:
            c.coords(hi[3], cx + dx * 9, cy + dy * 9, cx + dx * 14, cy + dy * 14)
        if show_tongue != self._tongue_shown:
            c.itemconfig(hi[3], state="normal" if show_tongue else "hidden")
            self._tongue_shown = show_tongue
        for k, sign in ((1, 1), (2, -1)):
            ex = cx + dx * 5 + px * 5 * sign
            ey = cy + dy * 5 + py * 5 * sign
            c.coords(hi[k], ex - 2.5, ey - 2.5, ex + 2.5, ey + 2.5)
        acc = self.app.save.get("accessory", "none")
        if acc != "none":
            draw_acc(c, cx, cy, acc, self.tick_count * 0.35, tags="headacc")
        if self.mg == "mg3" and self.carrying and not self.game_over:
            draw_food(c, cx, cy - 16, self.carrying, self.tick_count * 0.35,
                      simple=self.low, tags="headacc")
        if self.mg == "mg7":
            # тьма рисуется ПОСЛЕ еды и змейки: вне фонарика ничего не видно
            self._mg7_darkness()

        fxp = self._fx_items
        fxf = self._fx_fills
        nfx = len(self.particles)
        while len(fxp) < nfx:
            fxp.append(c.create_oval(-40, -40, -39, -39, fill="#ffffff",
                                     outline="", tags="particles",
                                     state="hidden"))
            fxf.append(None)
        if self._fx_active > nfx:
            for i in range(nfx, self._fx_active):
                c.itemconfig(fxp[i], state="hidden")
        prev_active = self._fx_active
        for i, (x, y, vx, vy, life, color) in enumerate(self.particles):
            rad = max(1.0, life * 0.45)
            it = fxp[i]
            c.coords(it, int(x - rad), int(y - rad),
                     int(x + rad), int(y + rad))
            if fxf[i] != color:
                # перф 1.1.2: itemconfig только при реальной смене цвета
                c.itemconfig(it, fill=color)
                fxf[i] = color
            if i >= prev_active:
                # перф: state — только для частиц, ставших видимыми в этом кадре
                c.itemconfig(it, state="normal")
        self._fx_active = nfx
        for x, y, text_, life, color in self.popups:
            c.create_text(x, y, text=text_, font=(self.app.font_ui, 11, "bold"),
                          fill=color, tags="fx")

        if self.mg not in (None, "mg1", "mg2", "mg3"):
            self._mg_draw_extras()
        self._draw_slider()

        if self.paused:
            round_rect(c, COLS * CELL / 2 - 134, ROWS * CELL / 2 - 38,
                       COLS * CELL / 2 + 134, ROWS * CELL / 2 + 38, 12,
                       fill="#000000", stipple="gray25", outline="",
                       tags="overlay")
            round_rect(c, COLS * CELL / 2 - 130, ROWS * CELL / 2 - 34,
                       COLS * CELL / 2 + 130, ROWS * CELL / 2 + 34, 12,
                       fill=PANEL, outline=BORDER, tags="overlay")
            c.create_text(COLS * CELL / 2, ROWS * CELL / 2,
                          text="ПАУЗА  —  P чтобы продолжить",
                          font=(self.app.font_ui, 13, "bold"), fill=TEXT,
                          tags="overlay")
        # перф 1.1.2: фиксируем отрисованный тик - рендер-кадры между тиками
        # с тем же tick_count пропускаются (см. _render_loop)
        self._last_render_tick = self.tick_count