"""小狗游戏引擎 GUI：2D 场景编辑器 + 一键运行 + 3D 演示。tkinter，标准库。"""
import os, subprocess, sys, tempfile, time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from .core import (VERSION, EXAMPLES, Entity, Scene, GameSession, Camera,
                   default_3d_scene, render_3d, sfx_wav, export_package,
                   verify_package, import_sprite, export_html, rule_text,
                   check_resources, resource_manifest, attach_script, SaveSlots)

DARK = {"bg": "#1e2430", "panel": "#262e3f", "fg": "#e8ecf4", "accent": "#ffb84d"}
LIGHT = {"bg": "#f2f4f8", "panel": "#ffffff", "fg": "#222222", "accent": "#e07b1f"}
ADD_KINDS = [("平台", "platform", "#8a6d4b"), ("金币", "coin", "#ffd94d"), ("小怪", "enemy", "#e85454"),
             ("终点", "goal", "#54c46a"), ("形状", "shape", "#4da3ff"), ("文字", "text", "#ffffff"),
             ("玩家", "player", "#ffb84d")]


def play_sfx(name):
    """尽力播放合成音效，失败静默（无声卡环境不报错）。"""
    try:
        data = sfx_wav(name)
        fd, path = tempfile.mkstemp(suffix=".wav"); os.write(fd, data); os.close(fd)
        if sys.platform.startswith("win"):
            import winsound; winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        elif sys.platform == "darwin":
            subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["aplay", "-q", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


class EngineApp:
    def __init__(self, root, scene=None, play=False):
        self.root = root
        self.theme = DARK
        self.scene = scene or EXAMPLES["platformer"]()
        self.session = None
        self.keys = set()
        self.selected = None
        self._drag = None
        self._images = {}        # 精灵 PhotoImage 缓存（防 GC）
        self._last = time.time()
        root.title(f"小狗游戏引擎 v{VERSION}")
        root.geometry("1240x810")
        self._build()
        self._refresh_list()
        self._draw()
        root.bind("<KeyPress>", self._key_down)
        root.bind("<KeyRelease>", self._key_up)
        if play:
            self.start_play()
        self.root.after(16, self._tick)

    # ---------- 界面 ----------
    def _build(self):
        t = self.theme
        self.root.configure(bg=t["bg"])
        top = tk.Frame(self.root, bg=t["panel"]); top.pack(fill="x")
        for label, fn in [("示例：跳跃", lambda: self.load_example("platformer")),
                          ("示例：接苹果", lambda: self.load_example("catch")),
                          ("示例：瓦片", lambda: self.load_example("tilemap")),
                          ("示例：信号", lambda: self.load_example("signals")),
                          ("示例：图集", lambda: self.load_example("spritesheet")),
                          ("打开关卡", self.open_level), ("保存关卡", self.save_level),
                          ("深/浅色", self.toggle_theme)]:
            tk.Button(top, text=label, command=fn, bg=t["panel"], fg=t["fg"],
                      relief="flat", padx=10, pady=6).pack(side="left")
        top2 = tk.Frame(self.root, bg=t["panel"]); top2.pack(fill="x")
        for label, fn in [("🌳 场景树", self.show_tree),
                          ("⚡ 信号/脚本", self.show_script),
                          ("🗂 资源清单", self.show_resources),
                          ("⏸ 暂停/继续", self.toggle_pause),
                          ("💾 存档槽", self.show_saves),
                          ("导入精灵图", self.import_sprite_img),
                          ("事件规则", self.show_rules),
                          ("像素模式", self.toggle_pixel),
                          ("导出游戏包", self.export_game), ("导出网页", self.export_web),
                          ("3D 演示", self.open_3d)]:
            tk.Button(top2, text=label, command=fn, bg=t["panel"], fg=t["fg"],
                      relief="flat", padx=10, pady=6).pack(side="left")
        self.play_btn = tk.Button(top, text="▶ 运行游戏", command=self.toggle_play,
                                  bg=t["accent"], fg="#222222", relief="flat", padx=16, pady=6,
                                  font=("", 11, "bold"))
        self.play_btn.pack(side="right", padx=8)

        self.status = tk.Label(self.root, text="编辑模式：拖动实体摆位置，点「运行游戏」开玩。方向键/WASD 移动，空格跳。",
                               bg=t["panel"], fg=t["fg"], anchor="w", padx=10, pady=6)
        self.status.pack(fill="x", side="bottom")
        body = tk.Frame(self.root, bg=t["bg"]); body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=t["panel"], width=230); left.pack(side="left", fill="y")
        tk.Label(left, text="添加实体", bg=t["panel"], fg=t["fg"], font=("", 11, "bold")).pack(pady=6)
        for label, kind, color in ADD_KINDS:
            tk.Button(left, text=f"+ {label}", bg=t["panel"], fg=t["fg"], relief="flat",
                      command=lambda k=kind, c=color, l=label: self.add_entity(k, c, l)).pack(fill="x", padx=8, pady=1)
        tk.Label(left, text="实体列表（点击选中，画布拖动）", bg=t["panel"], fg=t["fg"]).pack(pady=(10, 2))
        self.listbox = tk.Listbox(left, height=9, bg=t["bg"], fg=t["fg"], relief="flat")
        self.listbox.pack(fill="x", padx=8)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)
        tk.Button(left, text="删除选中", command=self.delete_selected, bg=t["panel"],
                  fg="#e85454", relief="flat").pack(fill="x", padx=8, pady=4)
        # 属性编辑
        self.props = {}
        for key, label in [("x", "X"), ("y", "Y"), ("w", "宽"), ("h", "高"), ("color", "颜色"), ("text", "文字")]:
            row = tk.Frame(left, bg=t["panel"]); row.pack(fill="x", padx=8, pady=1)
            tk.Label(row, text=label, width=5, bg=t["panel"], fg=t["fg"]).pack(side="left")
            e = tk.Entry(row, bg=t["bg"], fg=t["fg"], relief="flat"); e.pack(side="left", fill="x", expand=True)
            self.props[key] = e
        tk.Button(left, text="应用属性", command=self.apply_props, bg=t["accent"],
                  fg="#222222", relief="flat").pack(fill="x", padx=8, pady=6)

        self.canvas = tk.Canvas(body, width=960, height=540, bg=self.scene.bg, highlightthickness=0)
        self.canvas.pack(side="left", padx=10, pady=10)
        self.canvas.bind("<Button-1>", self._canvas_down)
        self.canvas.bind("<B1-Motion>", self._canvas_drag)
    def toggle_theme(self):
        self.theme = LIGHT if self.theme is DARK else DARK
        for w in self.root.winfo_children():
            w.destroy()
        self._build(); self._refresh_list(); self._draw()

    # ---------- 编辑 ----------
    def load_example(self, name):
        self.stop_play(); self.scene = EXAMPLES[name](); self.selected = None
        self._refresh_list(); self._draw(); self.status.config(text=f"已载入示例：{self.scene.name}")

    def add_entity(self, kind, color, label):
        n = len(self.scene.entities) + 1
        eid = f"{kind}{n}"
        while self.scene.get(eid):
            n += 1; eid = f"{kind}{n}"
        e = Entity(eid, label, kind, 420, 220, 90 if kind == "platform" else 40,
                   20 if kind == "platform" else 40, color=color,
                   text="★" if kind == "coin" else "文字" if kind == "text" else "",
                   patrol=80 if kind == "enemy" else 0)
        self.scene.add(e); self.selected = eid
        self._refresh_list(); self._draw()

    def delete_selected(self):
        if self.selected:
            self.scene.remove(self.selected); self.selected = None
            self._refresh_list(); self._draw()

    def _refresh_list(self):
        self.listbox.delete(0, "end")
        for e in self.scene.entities:
            self.listbox.insert("end", f"{e.name} [{e.kind}] {e.id}")

    def _on_select(self, _ev):
        sel = self.listbox.curselection()
        if not sel: return
        e = self.scene.entities[sel[0]]; self.selected = e.id
        for k, entry in self.props.items():
            entry.delete(0, "end"); entry.insert(0, str(getattr(e, k)))
        self._draw()

    def apply_props(self):
        e = self.scene.get(self.selected or "")
        if not e: return
        try:
            for k in ("x", "y", "w", "h"):
                setattr(e, k, float(self.props[k].get()))
            e.color = self.props["color"].get() or e.color
            e.text = self.props["text"].get()
        except ValueError:
            messagebox.showerror("属性错误", "X/Y/宽/高必须是数字"); return
        self._draw()

    def _canvas_down(self, ev):
        if self.session: return
        for e in reversed(self.scene.entities):
            if e.x <= ev.x <= e.x + e.w and e.y <= ev.y <= e.y + e.h:
                self.selected = e.id; self._drag = (ev.x - e.x, ev.y - e.y)
                idx = self.scene.entities.index(e)
                self.listbox.selection_clear(0, "end"); self.listbox.selection_set(idx)
                self._on_select(None); return
        self.selected = None; self._draw()

    def _canvas_drag(self, ev):
        if self.session or not self._drag or not self.selected: return
        e = self.scene.get(self.selected)
        if e:
            e.x, e.y = ev.x - self._drag[0], ev.y - self._drag[1]
            self._draw()

    def open_level(self):
        path = filedialog.askopenfilename(filetypes=[("关卡 JSON", "*.json")])
        if path:
            try:
                self.stop_play(); self.scene = Scene.load(path); self._refresh_list(); self._draw()
            except Exception as ex:
                messagebox.showerror("打开失败", str(ex))

    def save_level(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("关卡 JSON", "*.json")])
        if path:
            self.scene.save(path); self.status.config(text=f"已保存 {path}")

    def import_sprite_img(self):
        path = filedialog.askopenfilename(
            filetypes=[("图片 PNG/GIF/PPM", "*.png *.gif *.ppm")])
        if not path:
            return
        try:
            name = import_sprite(self.scene, path)
        except Exception as ex:
            messagebox.showerror("导入失败", str(ex)); return
        e = self.scene.get(self.selected or "")
        if e:
            e.image = name
            self.status.config(text=f"精灵「{name}」已贴到 {e.name}")
        else:
            n = len(self.scene.entities) + 1
            e = Entity(f"sprite{n}", name, "sprite", 420, 220, 64, 64, image=name)
            self.scene.add(e); self.selected = e.id
            self.status.config(text=f"精灵「{name}」已导入为新实体")
        self._images.clear(); self._refresh_list(); self._draw()

    def show_rules(self):
        win = tk.Toplevel(self.root); win.title("零代码事件规则（当…就…）")
        txt = tk.Text(win, width=64, height=14)
        txt.pack(padx=10, pady=10)
        if self.scene.rules:
            txt.insert("end", "\n".join(f"{i+1}. {rule_text(r)}"
                                         for i, r in enumerate(self.scene.rules)))
        else:
            txt.insert("end", "本关卡还没有规则。\n示例（写进关卡 JSON 的 rules）：\n"
                              '当 分数≥30 就 生命+1、粒子爆发\n'
                              '当 玩家碰到小怪 就 销毁它、加20分')
        txt.config(state="disabled")

    def show_tree(self):
        """场景树窗口（Godot Scene dock 式）：层级展示，双击选中节点。"""
        win = tk.Toplevel(self.root); win.title(f"场景树：{self.scene.name}")
        tree = ttk.Treeview(win, columns=("kind", "marks"), height=18)
        tree.heading("#0", text="节点"); tree.heading("kind", text="类型")
        tree.heading("marks", text="脚本/信号")
        tree.column("#0", width=260); tree.column("kind", width=90)
        tree.column("marks", width=180)
        items = {}
        for e, _depth in self.scene.walk():
            marks = ("📜脚本 " if (e.script or e.script_path) else "") + \
                    "⚡" + ",".join(e.signal_names())
            items[e.id] = tree.insert(items.get(e.parent_id, ""), "end", iid=e.id,
                                      text=f"{e.name} ({e.id})",
                                      values=(e.kind, marks), open=True)
        tree.pack(padx=10, pady=10, fill="both", expand=True)
        conns = "\n".join(f"{c['from']}.{c['signal']} -> {c['to']}.{c['method']}()"
                          for c in self.scene.connections) or "（无声明式信号连接）"
        tk.Label(win, text=f"信号连接：\n{conns}", justify="left").pack(padx=10, pady=6)
        def pick(_ev):
            sel = tree.selection()
            if sel:
                self.selected = sel[0]; self._refresh_list(); self._draw()
                self.status.config(text=f"已选中节点 {sel[0]}"
                                        f"（路径 {self.scene.node_path(sel[0])}）")
        tree.bind("<Double-1>", pick)
        self._tree_win = win

    def show_resources(self):
        """资源清单窗口：登记表 + 缺失/变更检查。"""
        win = tk.Toplevel(self.root); win.title("资源清单")
        txt = tk.Text(win, width=76, height=18); txt.pack(padx=10, pady=10)
        lines = [f"{r['name']}: {r['type']} {r['size']}B sha256={r['sha256'][:12]}… "
                 f"{'内嵌' if r['embedded'] else r['path']}"
                 for r in resource_manifest(self.scene)]
        chk = check_resources(self.scene)
        txt.insert("end", ("\n".join(lines) or "（还没有登记资源，CLI: import-resource）")
                   + f"\n\n检查：正常 {chk['ok']}  缺失 {chk['missing']}  "
                     f"已变更 {chk['changed']}")
        txt.config(state="disabled")

    def show_script(self):
        """节点脚本窗口：查看/编辑选中节点的 Python 脚本（ready/process/exit_tree）。
        注意：脚本在本进程运行、不是沙箱，只运行自己信任的代码。"""
        e = self.scene.get(self.selected or "")
        if not e:
            messagebox.showinfo("节点脚本", "先在实体列表/场景树里选中一个节点")
            return
        win = tk.Toplevel(self.root)
        win.title(f"脚本：{e.name} ({e.id}) 信号 {', '.join(e.signal_names())}")
        tk.Label(win, text="钩子 ready() / process(delta) / exit_tree()；可用 node/scene/"
                           "session/get_node/emit/log/math。脚本不是沙箱，只跑信任的代码。",
                 wraplength=560, justify="left").pack(padx=10, pady=6)
        txt = tk.Text(win, width=72, height=16); txt.pack(padx=10, pady=6)
        txt.insert("end", e.script or
                   "def ready():\n    log('hello from ' + node.id)\n\n"
                   "def process(delta):\n    pass\n")
        def save():
            try:
                attach_script(e, code=txt.get("1.0", "end").rstrip() + "\n")
            except SyntaxError as ex:
                messagebox.showerror("脚本语法错误", str(ex)); return
            self.status.config(text=f"脚本已挂到 {e.name}，点「运行游戏」生效")
            win.destroy()
        tk.Button(win, text="挂载脚本到节点", command=save).pack(pady=6)

    def toggle_pause(self):
        """暂停/继续（Godot 式状态机）：世界冻结，编辑器与按键仍响应。"""
        if not self.session:
            self.status.config(text="先点「▶ 运行游戏」，游戏中按 P/Esc 或此按钮暂停")
            return
        self.session.toggle_pause()
        self.status.config(text="⏸ 已暂停（P/Esc 继续）" if self.session.paused
                           else "▶ 继续游戏")
        self._draw()

    def show_saves(self):
        """存档槽窗口（RPG Maker 式）：0=自动存档，1-8 手动槽，显示分数/时间。"""
        slots = SaveSlots(os.path.join(os.getcwd(), "saves"))
        win = tk.Toplevel(self.root); win.title("存档槽（saves/ 目录）")
        tk.Label(win, text="游戏中可存入任意槽；读档会恢复分数/生命/位置/已吃金币。",
                 wraplength=520, justify="left").pack(padx=10, pady=6)
        body = tk.Frame(win); body.pack(padx=10, pady=6, fill="both", expand=True)
        def refresh():
            for w in body.winfo_children():
                w.destroy()
            for info in slots.list_slots():
                n = info["slot"]
                text = (f"槽{n}{'（自动）' if n == 0 else ''}："
                        + (f"{info.get('scene_name','')} 分数{info.get('score')} "
                           f"生命{info.get('lives')} 时间{info.get('time')}s "
                           f"{info.get('saved_at','')}" if info["exists"]
                           and not info.get("corrupt") else
                           "⚠️ 存档损坏" if info.get("corrupt") else "（空）"))
                row = tk.Frame(body); row.pack(fill="x", pady=1)
                tk.Label(row, text=text, anchor="w", width=58).pack(side="left")
                tk.Button(row, text="存入", command=lambda n=n: do_save(n)).pack(side="left")
                tk.Button(row, text="读档", command=lambda n=n: do_load(n),
                          state="normal" if info["exists"] else "disabled").pack(side="left")
                tk.Button(row, text="删除", command=lambda n=n: do_delete(n),
                          state="normal" if info["exists"] else "disabled").pack(side="left")
        def do_save(n):
            if not self.session:
                messagebox.showinfo("存档", "先运行游戏再存档"); return
            slots.save(n, self.session)
            self.status.config(text=f"已存入槽 {n}")
            refresh()
        def do_load(n):
            try:
                self.session = slots.load(n)
            except Exception as ex:
                messagebox.showerror("读档失败", str(ex)); return
            self.play_btn.config(text="■ 停止")
            self.status.config(text=f"已读槽 {n}：分数 {self.session.score}，继续游戏")
            self._draw(); refresh()
        def do_delete(n):
            slots.delete(n); refresh()
        refresh()

    def toggle_pixel(self):
        self.scene.pixel_mode = not self.scene.pixel_mode
        self.status.config(text=f"像素模式：{'开' if self.scene.pixel_mode else '关'}")
        self._draw()

    def export_web(self):
        path = filedialog.asksaveasfilename(defaultextension=".html",
                                            filetypes=[("网页游戏 HTML", "*.html")])
        if path:
            export_html(self.scene, path)
            self.status.config(text=f"已导出网页游戏 {path}（双击用浏览器打开就能玩）")

    def export_game(self):
        path = filedialog.asksaveasfilename(defaultextension=".zip", filetypes=[("游戏包 zip", "*.zip")])
        if path:
            export_package(self.scene, path)
            v = verify_package(path)
            self.status.config(text=f"已导出独立游戏包 {path}，校验"
                                    f"{'OK' if v['ok'] else '有问题：' + '; '.join(v['errors'])}"
                                    "（解压后 python puppy_engine.py play level.json）")

    # ---------- 运行 ----------
    def toggle_play(self):
        self.stop_play() if self.session else self.start_play()

    def start_play(self):
        self.session = GameSession(self.scene)
        self.play_btn.config(text="■ 停止")
        self.canvas.focus_set()
        self.status.config(text="游戏中：方向键/WASD 移动，空格跳跃。")

    def stop_play(self):
        if self.session:
            self.session.finish()      # 触发脚本 exit_tree 钩子
        self.session = None; self.keys.clear()
        if hasattr(self, "play_btn"):
            self.play_btn.config(text="▶ 运行游戏")
        self._draw()

    def _key_down(self, ev):
        k = ev.keysym.lower()
        mapped = {"left": "left", "right": "right", "up": "up", "down": "down",
                  "space": "jump"}.get(k, k)
        if self.session and k in ("p", "escape") and mapped not in self.keys:
            self.toggle_pause()          # 边沿触发，按住不连跳
        self.keys.add(mapped)

    def _key_up(self, ev):
        k = ev.keysym.lower()
        self.keys.discard({"left": "left", "right": "right", "up": "up", "down": "down",
                           "space": "jump"}.get(k, k))

    def _tick(self):
        now = time.time(); dt = now - self._last; self._last = now
        if self.session:
            for ev in self.session.step(dt, frozenset(self.keys)):
                if ev in ("jump", "coin", "hurt", "stomp", "win", "catch"):
                    play_sfx(ev)
            self._draw()
            s = self.session
            msg = f"　💬 {s.messages[-1]}" if s.messages else ""
            self.status.config(text=f"分数 {s.score}　生命 {'❤' * max(0, s.lives)}{msg}　"
                                    + {"playing": "游戏中（P/Esc 暂停）",
                                       "paused": "⏸ 已暂停（P/Esc 继续）",
                                       "win": "🎉 通关！点停止回编辑器",
                                       "lose": "💀 游戏结束，点停止回编辑器"}[s.state])
        self.root.after(16, self._tick)

    def _photo(self, scene, name):
        if name in self._images:
            return self._images[name]
        asset = scene.assets.get(name)
        if not asset:
            return None
        try:
            img = tk.PhotoImage(data=asset["data"])  # PNG/GIF base64
        except Exception:
            return None
        self._images[name] = img
        return img

    def _photo_frame(self, scene, e):
        """图集动画当前帧裁剪图（Tk PhotoImage copy -from），失败回退整图。"""
        rect = e.current_animation_rect(scene)
        img = self._photo(scene, e.image) if e.image else None
        if not img or not rect:
            return img
        key = (e.image, rect["index"], rect["x"], rect["y"])
        if key in self._images:
            return self._images[key]
        try:
            frame = tk.PhotoImage(width=rect["w"], height=rect["h"])
            frame.tk.call(frame.name, "copy", img.name, "-from",
                          rect["x"], rect["y"], rect["x"] + rect["w"],
                          rect["y"] + rect["h"], "-to", 0, 0)
        except Exception:
            return img
        self._images[key] = frame
        return frame

    def _draw(self):
        scene = self.session.scene if self.session else self.scene
        t = self.session.time if self.session else time.time()
        cam_x = self.session.camera.x if self.session else 0.0
        cam_y = self.session.camera.y if self.session else 0.0
        c = self.canvas
        c.delete("all"); c.config(bg=scene.bg)
        # 编辑模式也画瓦片（运行时瓦片已展开进 entities，避免重复）
        entities = scene.entities if self.session else scene.tile_entities() + scene.entities
        for e in entities:
            if not e.visible:      # 合并碰撞体等只参与物理，不绘制
                continue
            x, y = e.x - cam_x, e.y - cam_y
            if x + e.w < 0 or x > scene.width or y + e.h < 0 or y > scene.height:
                continue
            frame = e.current_frame(t)
            color = frame if frame and str(frame).startswith("#") else e.color
            label = frame if frame and not str(frame).startswith("#") else e.text
            img = self._photo_frame(scene, e) if e.current_animation else \
                (self._photo(scene, e.image) if e.image else None)
            if img:
                c.create_image(x + e.w / 2, y + e.h / 2, image=img)
            elif e.pixels:
                rows, cols = len(e.pixels), max(len(r) for r in e.pixels)
                pw, ph = e.w / cols, e.h / rows
                for ry, row in enumerate(e.pixels):
                    for rx, ch in enumerate(row):
                        col = e.palette.get(ch)
                        if col:
                            c.create_rectangle(x + rx * pw, y + ry * ph,
                                               x + (rx + 1) * pw, y + (ry + 1) * ph,
                                               fill=col, outline="")
            elif e.shape == "oval":
                c.create_oval(x, y, x + e.w, y + e.h, fill=color, outline="")
            elif e.shape == "triangle":
                c.create_polygon(x + e.w/2, y, x, y + e.h, x + e.w, y + e.h, fill=color, outline="")
            elif e.kind != "text":
                c.create_rectangle(x, y, x + e.w, y + e.h, fill=color, outline="")
            if label and not e.pixels:
                c.create_text(x + e.w / 2, y + e.h / 2, text=label,
                              fill="#222222" if e.kind != "text" else color,
                              font=("", 13 if e.kind == "text" else 16, "bold"))
            if not self.session and e.id == self.selected:
                c.create_rectangle(x - 3, y - 3, x + e.w + 3, y + e.h + 3,
                                   outline="#ff5252", width=2, dash=(4, 2))
        if self.session and self.session.paused:
            c.create_rectangle(0, 0, scene.width, scene.height,
                               fill="#000000", stipple="gray50", outline="")
            c.create_text(scene.width / 2, scene.height / 2, text="⏸ 已暂停",
                          fill="#ffffff", font=("", 34, "bold"))
            c.create_text(scene.width / 2, scene.height / 2 + 44,
                          text="按 P / Esc 继续 · 💾 存档槽可存读档",
                          fill="#ffffff", font=("", 15))
        if self.session:
            for p in self.session.particles.particles:
                px, py = p.x - cam_x, p.y - cam_y
                c.create_oval(px - p.size, py - p.size, px + p.size, py + p.size,
                              fill=p.color, outline="")

    # ---------- 3D ----------
    def open_3d(self):
        win = tk.Toplevel(self.root); win.title("小狗引擎 3D 演示（软件渲染）")
        canvas = tk.Canvas(win, width=960, height=540, bg="#87b7e8", highlightthickness=0)
        canvas.pack()
        tk.Label(win, text="WASD/方向键移动，Q/E 转向，空格上升，Shift 下降").pack()
        cam, cubes, keys = Camera(), default_3d_scene(), set()
        win.bind("<KeyPress>", lambda e: keys.add(e.keysym.lower()))
        win.bind("<KeyRelease>", lambda e: keys.discard(e.keysym.lower()))
        canvas.focus_set()
        last = [time.time()]
        def frame():
            if not win.winfo_exists(): return
            now = time.time(); dt = min(now - last[0], 0.05); last[0] = now
            cam.move(keys, dt)
            canvas.delete("all")
            canvas.create_rectangle(0, 270, 960, 540, fill="#5da85d", outline="")
            for _depth, pts, color in render_3d(cam, cubes):
                canvas.create_polygon([v for p in pts for v in p], fill=color, outline="#333333")
            win.after(16, frame)
        frame()


def run_gui(scene=None, play=False):
    root = tk.Tk()
    EngineApp(root, scene, play)
    root.mainloop()
