"""小狗游戏引擎核心：2D 场景/物理/精灵/瓦片/事件规则/粒子/镜头 + 场景树/信号/
节点脚本/资源导入/导出校验 + autotile/图集动画/存档槽/暂停状态机（v1.3）+ 3D。纯标准库。"""
from __future__ import annotations
import base64, datetime, hashlib, io, json, math, os, random, struct, traceback, wave, zipfile
from dataclasses import dataclass, field, asdict

VERSION = "1.3.0"
KINDS = ("player", "platform", "coin", "enemy", "goal", "shape", "text", "sprite", "catcher", "falling")


@dataclass
class Entity:
    id: str
    name: str = ""
    kind: str = "shape"          # player/platform/coin/enemy/goal/shape/text/sprite/catcher/falling
    x: float = 0.0
    y: float = 0.0
    w: float = 40.0
    h: float = 40.0
    vx: float = 0.0
    vy: float = 0.0
    color: str = "#4da3ff"
    text: str = ""
    shape: str = "rect"          # rect/oval/triangle/star
    gravity: bool = False
    solid: bool = False
    sensor: bool = False
    speed: float = 260.0
    jump: float = 620.0
    patrol: float = 0.0          # 巡逻半幅（px），0=不巡逻
    frames: list = field(default_factory=list)   # 动画帧：颜色或文字列表
    frame_ms: int = 200
    tags: list = field(default_factory=list)
    image: str = ""              # 精灵资产名（Scene.assets 键）或图片路径
    pixels: list = field(default_factory=list)   # 像素画：字符串行，如 [".XX.", "XXXX"]
    palette: dict = field(default_factory=dict)  # 像素画调色板：字符 -> 颜色
    components: list = field(default_factory=list)  # ECS-lite 组件名（Unity/Bevy 式组合）
    visible: bool = True         # False=只参与物理/逻辑不绘制（如合并碰撞体）
    tile_variant: str = ""       # autotile 变体名（运行时展开瓦片时填，见 autotile_variant）
    animations: dict = field(default_factory=dict)  # 图集动画 {名:{sheet,frames,fps,loop,frame_w,frame_h,cols}}
    current_animation: str = ""  # 当前播放的图集动画名
    parent_id: str = ""          # 场景树父节点 id（""=根级，Godot 式层级）
    script: str = ""             # 挂载的 Python 脚本代码（内嵌，随关卡 JSON 存档）
    script_path: str = ""        # 或脚本文件相对路径（导出时打包进 scripts/）
    # 运行时状态（不存档）
    on_ground: bool = field(default=False, repr=False)
    _home_x: float = field(default=0.0, repr=False)
    _dir: float = field(default=1.0, repr=False)

    def __post_init__(self):
        if not self.name:
            self.name = self.id
        self._home_x = self.x
        if self.kind in ("player", "catcher"):
            self.gravity = self.kind == "player"
        if self.kind == "platform":
            self.solid = True
        if self.kind in ("coin", "goal", "enemy", "falling"):
            self.sensor = True
        # 信号表（运行时，不存档；声明式连接存 Scene.connections）
        self._signals = {}
        self._signal_observer = None   # GameSession 注入，用于记录发射日志
        self._script_ns = None         # 脚本命名空间（运行时）
        self._anim_t = 0.0             # 图集动画播放时钟（运行时）
        self._anim_index = 0           # 当前动画帧序号（运行时）
        self._anim_playing = bool(self.current_animation)
        for sig, params in BUILTIN_SIGNALS.get(self.kind, ()):
            self.define_signal(sig, params)
        self.define_signal("ready", ())
        self.define_signal("exited", ())
        self.define_signal("animation_finished", ("name",))

    # ---- 信号（Godot 式：定义/连接/断开/发射，防重复、一次性） ----
    def define_signal(self, name, params=()):
        if name not in self._signals:
            self._signals[name] = Signal(name, tuple(params))
        return self._signals[name]

    def has_signal(self, name):
        return name in self._signals

    def signal_names(self):
        return sorted(self._signals)

    def connect_signal(self, name, callback, once=False):
        """连接信号；同一回调重复连接返回 False 不重复登记。未定义信号自动定义。"""
        return self.define_signal(name).connect(callback, once=once)

    def disconnect_signal(self, name, callback):
        sig = self._signals.get(name)
        return sig.disconnect(callback) if sig else False

    def is_connected(self, name, callback):
        sig = self._signals.get(name)
        return bool(sig and sig.is_connected(callback))

    def emit_signal(self, name, *args):
        """发射信号（带参数），返回各回调返回值列表。"""
        sig = self.define_signal(name)
        if self._signal_observer:
            self._signal_observer(self.id, name, args)
        return sig.emit(*args)

    @property
    def cx(self): return self.x + self.w / 2
    @property
    def cy(self): return self.y + self.h / 2

    def overlaps(self, o: "Entity") -> bool:
        return (self.x < o.x + o.w and self.x + self.w > o.x
                and self.y < o.y + o.h and self.y + self.h > o.y)

    def current_frame(self, t: float):
        """动画帧：按时间轮播 frames（颜色或文字），无帧返回 None。"""
        if not self.frames:
            return None
        idx = int(t * 1000 // max(1, self.frame_ms)) % len(self.frames)
        return self.frames[idx]

    # ---- 图集动画（Godot AnimatedSprite2D/SpriteFrames 式） ----
    def define_animation(self, name, sheet, frames, fps=8.0, loop=True,
                         frame_w=0, frame_h=0, cols=0):
        """定义命名动画：sheet=资产名，frames=图集帧索引列表，fps/loop 播放参数。"""
        frames = [int(f) for f in frames]
        if not name or not frames or any(f < 0 for f in frames):
            raise ValueError("动画需要名字和非空的非负帧索引列表")
        if float(fps) <= 0:
            raise ValueError("动画 fps 必须为正数")
        self.animations[name] = {"sheet": sheet, "frames": frames,
                                 "fps": float(fps), "loop": bool(loop),
                                 "frame_w": int(frame_w), "frame_h": int(frame_h),
                                 "cols": int(cols)}
        return self.animations[name]

    def play_animation(self, name, restart=False):
        if name not in self.animations:
            raise ValueError(f"节点 {self.id} 没有动画 {name}，可选 {sorted(self.animations)}")
        if restart or self.current_animation != name:
            self._anim_t = 0.0; self._anim_index = 0
        self.current_animation = name
        self._anim_playing = True
        spec = self.animations[name]
        if spec.get("sheet"):
            self.image = spec["sheet"]
        return name

    def stop_animation(self):
        self._anim_playing = False

    @property
    def animation_playing(self):
        return bool(self._anim_playing and self.current_animation in self.animations)

    def current_animation_frame(self):
        """当前帧的图集索引（无动画返回 None）。"""
        spec = self.animations.get(self.current_animation)
        if not spec or not spec["frames"]:
            return None
        return spec["frames"][min(self._anim_index, len(spec["frames"]) - 1)]

    def current_animation_rect(self, scene=None):
        """当前帧在图集中的源矩形 {x,y,w,h,index}；尺寸优先取动画定义，
        其次取 scene.assets[sheet] 的切分元数据。信息不足返回 None。"""
        spec = self.animations.get(self.current_animation)
        idx = self.current_animation_frame()
        if spec is None or idx is None:
            return None
        fw, fh, cols = spec.get("frame_w", 0), spec.get("frame_h", 0), spec.get("cols", 0)
        asset = (scene.assets.get(spec.get("sheet", "")) if scene else None) or {}
        fw = fw or asset.get("frame_w", 0); fh = fh or asset.get("frame_h", 0)
        cols = cols or asset.get("cols", 0)
        if asset.get("frames") and idx < len(asset["frames"]):
            return dict(asset["frames"][idx])
        if not (fw and fh and cols):
            return None
        return {"index": idx, "col": idx % cols, "row": idx // cols,
                "x": (idx % cols) * fw, "y": (idx // cols) * fh, "w": fw, "h": fh}

    def update_animation(self, dt):
        """推进动画时钟；非循环动画播完停在末帧并发 animation_finished。"""
        spec = self.animations.get(self.current_animation)
        if not spec or not self._anim_playing or dt <= 0:
            return self.current_animation_frame()
        frames = spec["frames"]
        self._anim_t += dt
        step = int(self._anim_t * spec["fps"])
        if spec["loop"]:
            self._anim_index = step % len(frames)
        elif step >= len(frames):
            self._anim_index = len(frames) - 1
            self._anim_playing = False
            self.emit_signal("animation_finished", self.current_animation)
        else:
            self._anim_index = step
        return self.current_animation_frame()

    def to_dict(self):
        d = asdict(self)
        for k in ("on_ground", "_home_x", "_dir"):
            d.pop(k, None)
        return d

    @classmethod
    def from_dict(cls, d):
        known = {f for f in cls.__dataclass_fields__ if not f.startswith("_") and f != "on_ground"}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class Scene:
    name: str = "未命名关卡"
    width: int = 960             # 视口宽
    height: int = 540            # 视口高
    gravity: float = 1600.0
    bg: str = "#87b7e8"
    mode: str = "platform"       # platform=跳跃闯关 / catch=接物
    entities: list = field(default_factory=list)
    world_width: int = 0         # 世界宽（0=等于视口）；大于视口时镜头跟随滚动
    world_height: int = 0
    tilemap: dict = field(default_factory=dict)  # {tile_size, legend:{字符:{...}}, rows:[字符串]}
    rules: list = field(default_factory=list)    # 零代码事件规则（Construct 式 当…就…）
    assets: dict = field(default_factory=dict)   # 精灵资产：名 -> {format,width,height,data(base64)}
    pixel_mode: bool = False     # 像素模式：坐标吸附网格 + 像素画
    pixel_size: int = 4
    camera_follow: bool = True
    resources: dict = field(default_factory=dict)    # 资源登记表：名->{path,type,size,sha256,...}
    connections: list = field(default_factory=list)  # 声明式信号连接 [{from,signal,to,method}]

    def __post_init__(self):
        self._base_dir = ""      # 关卡文件所在目录（运行时，解析相对资源/脚本路径）

    def add(self, e: Entity) -> Entity:
        if any(x.id == e.id for x in self.entities):
            raise ValueError(f"实体 id 重复：{e.id}")
        self.entities.append(e)
        return e

    def get(self, eid):
        return next((e for e in self.entities if e.id == eid), None)

    def remove(self, eid):
        self.entities = [e for e in self.entities if e.id != eid]

    def player(self):
        return next((e for e in self.entities if e.kind in ("player", "catcher")), None)

    # ---- 场景树（Godot 式节点层级；实体仍扁平存储，parent_id 构成树） ----
    def children_of(self, parent_id=""):
        return [e for e in self.entities if e.parent_id == parent_id]

    def roots(self):
        return self.children_of("")

    def add_child(self, parent_id, e: Entity) -> Entity:
        if parent_id and not self.get(parent_id):
            raise ValueError(f"父节点不存在：{parent_id}")
        e.parent_id = parent_id
        return self.add(e)

    def parent_of(self, e):
        return self.get(e.parent_id) if e and e.parent_id else None

    def ancestors(self, e):
        out, seen = [], set()
        cur = self.parent_of(e)
        while cur and cur.id not in seen:
            seen.add(cur.id); out.append(cur); cur = self.parent_of(cur)
        return out

    def descendants(self, eid):
        out = []
        for c in self.children_of(eid):
            out.append(c); out.extend(self.descendants(c.id))
        return out

    def reparent(self, eid, new_parent_id):
        """改挂父节点；防环（不能挂到自己或自己的子孙下）。"""
        e = self.get(eid)
        if not e:
            raise ValueError(f"节点不存在：{eid}")
        if new_parent_id:
            if not self.get(new_parent_id):
                raise ValueError(f"父节点不存在：{new_parent_id}")
            if new_parent_id == eid or new_parent_id in {d.id for d in self.descendants(eid)}:
                raise ValueError("不能把节点挂到自己或自己的子孙下（会成环）")
        e.parent_id = new_parent_id
        return e

    def remove_subtree(self, eid):
        """删除节点及其全部子孙，返回删除数量。"""
        ids = {eid} | {d.id for d in self.descendants(eid)}
        before = len(self.entities)
        self.entities = [e for e in self.entities if e.id not in ids]
        self.connections = [c for c in self.connections
                            if c.get("from") not in ids and c.get("to") not in ids]
        return before - len(self.entities)

    def walk(self):
        """前序遍历场景树，产出 (entity, depth)。父节点缺失的孤儿按根级处理。"""
        known = {e.id for e in self.entities}
        def rec(parent_id, depth, seen):
            for e in self.entities:
                pid = e.parent_id if e.parent_id in known else ""
                if pid == parent_id and e.id not in seen:
                    seen.add(e.id)
                    yield e, depth
                    yield from rec(e.id, depth + 1, seen)
        yield from rec("", 0, set())

    def node_path(self, eid):
        """Godot 式节点路径：/根id/子id/...（用 id 保证唯一）。"""
        e = self.get(eid)
        if not e:
            raise ValueError(f"节点不存在：{eid}")
        parts = [e.id] + [a.id for a in self.ancestors(e)]
        return "/" + "/".join(reversed(parts))

    def get_node(self, path, from_id=""):
        """按路径找节点：/a/b 绝对、a/b 相对根、../x 相对 from_id 的父级、. 本身。
        路径段可用 id，或唯一 name。找不到返回 None。"""
        if path in (".", ""):
            return self.get(from_id) if from_id else None
        cur = None
        parts = [p for p in str(path).split("/") if p not in ("", ".")]
        if str(path).startswith("/"):
            cur = None
        elif from_id:
            cur = self.get(from_id)
        for part in parts:
            if part == "..":
                cur = self.parent_of(cur) if cur else None
                if cur is None and part != parts[-1]:
                    return None
                continue
            pool = self.children_of(cur.id if cur else "")
            nxt = next((e for e in pool if e.id == part), None) or \
                next((e for e in pool if e.name == part), None)
            if nxt is None:
                return None
            cur = nxt
        return cur

    def global_position(self, e):
        """世界坐标 = 自身 + 全部祖先偏移（父级变换的平移部分）。"""
        x, y = e.x, e.y
        for a in self.ancestors(e):
            x += a.x; y += a.y
        return x, y

    def tree_text(self):
        lines = []
        for e, depth in self.walk():
            marks = (" 📜" if (e.script or e.script_path) else "") + \
                    (f" ⚡{len(e.signal_names())}" if e.signal_names() else "")
            lines.append(f"{'  ' * depth}{'└─ ' if depth else ''}{e.name} [{e.kind}] "
                         f"id={e.id}{marks}")
        return "\n".join(lines)

    def validate_tree(self):
        known = {e.id for e in self.entities}
        problems = []
        for e in self.entities:
            if e.parent_id and e.parent_id not in known:
                problems.append(f"节点 {e.id} 的父节点 {e.parent_id} 不存在")
            seen, cur = set(), e
            while cur and cur.parent_id:
                if cur.parent_id in seen:
                    problems.append(f"节点 {e.id} 的祖先链成环"); break
                seen.add(cur.parent_id); cur = self.get(cur.parent_id)
        return problems

    # ---- 声明式信号连接（随关卡 JSON 存档，运行时 GameSession 接线） ----
    def connect_nodes(self, from_id, signal, to_id, method):
        if not self.get(from_id):
            raise ValueError(f"信号源节点不存在：{from_id}")
        if not self.get(to_id):
            raise ValueError(f"信号目标节点不存在：{to_id}")
        conn = {"from": from_id, "signal": signal, "to": to_id, "method": method}
        if conn in self.connections:
            return False     # 防重复连接
        self.connections.append(conn)
        return True

    def disconnect_nodes(self, from_id, signal, to_id, method):
        conn = {"from": from_id, "signal": signal, "to": to_id, "method": method}
        if conn in self.connections:
            self.connections.remove(conn)
            return True
        return False

    @property
    def world_w(self): return self.world_width or self.width
    @property
    def world_h(self): return self.world_height or self.height

    def query(self, kind=None, tag=None, component=None):
        """ECS-lite 查询（Bevy/Unity 式）：按类型/标签/组件找实体。"""
        out = self.entities
        if kind: out = [e for e in out if e.kind == kind]
        if tag: out = [e for e in out if tag in e.tags]
        if component: out = [e for e in out if component in e.components]
        return list(out)

    # ---- 瓦片地图 + autotile 自动拼接（Godot Terrain/Construct auto-tile 式） ----
    def tile_at(self, col, row):
        rows = (self.tilemap or {}).get("rows", [])
        if 0 <= row < len(rows) and 0 <= col < len(rows[row]):
            return rows[row][col]
        return "."

    def _autotile_group(self, ch):
        spec = (self.tilemap or {}).get("legend", {}).get(ch) or {}
        at = spec.get("autotile")
        if at is True:
            return ch
        return str(at) if at else None

    def autotile_mask(self, col, row):
        """四邻连接掩码：N=1 E=2 S=4 W=8，邻居与本瓦片同 autotile 组才算连接。"""
        group = self._autotile_group(self.tile_at(col, row))
        if group is None:
            return 0
        mask = 0
        for bit, (dc, dr) in ((1, (0, -1)), (2, (1, 0)), (4, (0, 1)), (8, (-1, 0))):
            if self._autotile_group(self.tile_at(col + dc, row + dr)) == group:
                mask |= bit
        return mask

    def autotile_map(self):
        """全部 autotile 瓦片的拼接结果 [{col,row,char,group,mask,variant}]。"""
        out = []
        for ry, row in enumerate((self.tilemap or {}).get("rows", [])):
            for rx, ch in enumerate(row):
                group = self._autotile_group(ch)
                if group is None:
                    continue
                mask = self.autotile_mask(rx, ry)
                out.append({"col": rx, "row": ry, "char": ch, "group": group,
                            "mask": mask, "variant": autotile_variant(mask)})
        return out

    def tile_entities(self):
        """瓦片地图展开为实体（Godot TileMap 式）：legend 字符定义每种瓦片。
        legend 里写 "autotile": true（或组名）后按四邻自动选变体，
        "variants": {变体名或别名: {color/text/shape/image 覆盖}} 决定每种拼法的外观。"""
        tm = self.tilemap or {}
        rows, legend = tm.get("rows", []), tm.get("legend", {})
        size = int(tm.get("tile_size", 40))
        out = []
        for ry, row in enumerate(rows):
            for rx, ch in enumerate(row):
                spec = legend.get(ch)
                if not spec:
                    continue
                kind = spec.get("kind", "platform")
                variant, over = "", {}
                if self._autotile_group(ch) is not None:
                    variant = autotile_variant(self.autotile_mask(rx, ry))
                    variants = spec.get("variants") or {}
                    over = variants.get(variant) or \
                        variants.get(AUTOTILE_ALIASES.get(variant, "")) or {}
                tags = ["tile"] + ([f"autotile:{variant}"] if variant else [])
                out.append(Entity(
                    id=f"tile_{rx}_{ry}", name=spec.get("name", f"瓦片{ch}"), kind=kind,
                    x=rx * size, y=ry * size, w=size, h=size,
                    color=over.get("color", spec.get("color", "#8a6d4b")),
                    text=over.get("text", spec.get("text", "")),
                    shape=over.get("shape", spec.get("shape", "rect")),
                    image=over.get("image", spec.get("image", "")),
                    solid=bool(spec.get("solid", kind == "platform")),
                    sensor=bool(spec.get("sensor", kind in ("coin", "goal", "enemy"))),
                    tags=tags, tile_variant=variant))
        return out

    def merged_tile_colliders(self):
        """把横向连续的实心瓦片合并成大碰撞矩形（Godot 4.5 chunk 物理思路）：
        物理只跑合并体，瓦片实体只负责绘制，实体数不变、碰撞体大减。"""
        size = int((self.tilemap or {}).get("tile_size", 40))
        solid = {(t.x // size, t.y // size) for t in self.tile_entities() if t.solid}
        out, used = [], set()
        for (cx, cy) in sorted(solid, key=lambda c: (c[1], c[0])):
            if (cx, cy) in used:
                continue
            run = 1
            while (cx + run, cy) in solid and (cx + run, cy) not in used:
                run += 1
            for i in range(run):
                used.add((cx + i, cy))
            out.append(Entity(id=f"tilecol_{int(cx)}_{int(cy)}", name="瓦片合并碰撞体",
                              kind="platform", x=cx * size, y=cy * size,
                              w=run * size, h=size, solid=True, visible=False,
                              tags=["tile", "merged_collider"]))
        return out

    def set_tile(self, col: int, row: int, ch: str):
        """编辑瓦片（画笔）：ch 为空或 '.' 表示擦除。autotile 变体是派生计算，
        改一格后邻居变体下次展开自动更新，不会存过期拼接。"""
        tm = self.tilemap.setdefault("rows", [])
        while len(tm) <= row:
            tm.append("")
        r = list(tm[row].ljust(col + 1, "."))
        r[col] = ch or "."
        tm[row] = "".join(r)

    def to_dict(self):
        return {"name": self.name, "width": self.width, "height": self.height,
                "gravity": self.gravity, "bg": self.bg, "mode": self.mode,
                "world_width": self.world_width, "world_height": self.world_height,
                "tilemap": self.tilemap, "rules": self.rules, "assets": self.assets,
                "pixel_mode": self.pixel_mode, "pixel_size": self.pixel_size,
                "camera_follow": self.camera_follow,
                "resources": self.resources, "connections": self.connections,
                "entities": [e.to_dict() for e in self.entities]}

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict) or "entities" not in d:
            raise ValueError("关卡文件格式不对：缺少 entities")
        s = cls(name=d.get("name", "未命名关卡"), width=int(d.get("width", 960)),
                height=int(d.get("height", 540)), gravity=float(d.get("gravity", 1600)),
                bg=d.get("bg", "#87b7e8"), mode=d.get("mode", "platform"),
                world_width=int(d.get("world_width", 0) or 0),
                world_height=int(d.get("world_height", 0) or 0),
                tilemap=d.get("tilemap") or {}, rules=d.get("rules") or [],
                assets=d.get("assets") or {}, pixel_mode=bool(d.get("pixel_mode", False)),
                pixel_size=int(d.get("pixel_size", 4) or 4),
                camera_follow=bool(d.get("camera_follow", True)),
                resources=d.get("resources") or {},
                connections=d.get("connections") or [])
        validate_rules(s.rules)
        for ed in d["entities"]:
            if ed.get("kind") not in KINDS:
                raise ValueError(f"未知实体类型：{ed.get('kind')}")
            s.add(Entity.from_dict(ed))
        return s

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            s = cls.from_dict(json.load(f))
        s._base_dir = os.path.dirname(os.path.abspath(path))
        return s


# autotile 变体名：按四邻连接命名（join_nesw=四面都连的内部块），
# 另有语义别名（top=上边缘…）可在 legend variants 里用别名写外观。
AUTOTILE_VARIANTS = {
    0: "single", 1: "join_n", 2: "join_e", 3: "join_ne", 4: "join_s",
    5: "join_ns", 6: "join_es", 7: "join_nes", 8: "join_w", 9: "join_nw",
    10: "join_ew", 11: "join_new", 12: "join_sw", 13: "join_nsw",
    14: "join_esw", 15: "join_nesw",
}
AUTOTILE_ALIASES = {  # 变体 -> 语义别名（暴露面命名）
    "join_nesw": "center", "join_esw": "top", "join_new": "bottom",
    "join_nes": "left", "join_nsw": "right", "join_es": "top_left",
    "join_sw": "top_right", "join_ne": "bottom_left", "join_nw": "bottom_right",
    "join_ew": "horizontal", "join_ns": "vertical",
}


def autotile_variant(mask: int) -> str:
    """连接掩码（N=1 E=2 S=4 W=8）-> 变体名。"""
    return AUTOTILE_VARIANTS[int(mask) & 15]


# ---------------- 图片精灵导入（GameMaker/Godot 式） ----------------
def sprite_info(data: bytes) -> dict:
    """识别 PNG/GIF/PPM 并读尺寸（纯标准库解析文件头）。"""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        w, h = struct.unpack(">II", data[16:24])
        return {"format": "png", "width": w, "height": h}
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) > 10:
        w, h = struct.unpack("<HH", data[6:10])
        return {"format": "gif", "width": w, "height": h}
    if data[:2] in (b"P6", b"P3"):
        parts = data.split(None, 4)
        return {"format": "ppm", "width": int(parts[1]), "height": int(parts[2])}
    raise ValueError("不支持的图片格式：只支持 PNG/GIF/PPM（tkinter 可直接显示）")


def import_sprite(scene: Scene, path: str, name: str = "") -> str:
    """把图片导入关卡资产库（base64 内嵌，关卡 JSON 自包含、导出包不丢图）。"""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("精灵图片超过 2MB，请先压缩（小包体优先，学 Defold/Cocos）")
    info = sprite_info(data)
    name = name or os.path.splitext(os.path.basename(path))[0]
    scene.assets[name] = {**info, "data": base64.b64encode(data).decode()}
    return name


def slice_spritesheet(width, height, frame_w, frame_h, margin=0, spacing=0):
    """把图集按网格切成帧矩形列表 [{index,col,row,x,y,w,h}]（行优先）。
    margin=图集边缘留白，spacing=帧间间隔；切不下/参数非法直接报错，不静默裁剪。"""
    width, height = int(width), int(height)
    frame_w, frame_h = int(frame_w), int(frame_h)
    margin, spacing = int(margin), int(spacing)
    if frame_w <= 0 or frame_h <= 0 or margin < 0 or spacing < 0:
        raise ValueError("帧宽高必须为正，margin/spacing 不能为负")
    cols = (width - 2 * margin + spacing) // (frame_w + spacing)
    rows = (height - 2 * margin + spacing) // (frame_h + spacing)
    if cols <= 0 or rows <= 0:
        raise ValueError(f"图集 {width}x{height} 切不出 {frame_w}x{frame_h} 的帧")
    return [{"index": r * cols + c, "col": c, "row": r,
             "x": margin + c * (frame_w + spacing),
             "y": margin + r * (frame_h + spacing), "w": frame_w, "h": frame_h}
            for r in range(rows) for c in range(cols)]


def import_spritesheet(scene: Scene, path: str, frame_w: int, frame_h: int,
                       name: str = "", animations: dict = None,
                       margin: int = 0, spacing: int = 0) -> str:
    """导入图集并切分：资产里存帧矩形表；animations={名:{frames,fps,loop}} 一并登记。
    之后 entity.define_animation(name, sheet, frames...) / play_animation 播放。"""
    name = import_sprite(scene, path, name)
    _finish_spritesheet(scene, name, frame_w, frame_h, animations, margin, spacing)
    return name


def register_spritesheet_data(scene: Scene, name: str, data: bytes,
                              frame_w: int, frame_h: int,
                              animations: dict = None) -> str:
    """登记内存中的图集字节（示例/程序生成），切分规则同 import_spritesheet。"""
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("精灵图片超过 2MB，请先压缩（小包体优先，学 Defold/Cocos）")
    info = sprite_info(data)
    scene.assets[name] = {**info, "data": base64.b64encode(data).decode()}
    _finish_spritesheet(scene, name, frame_w, frame_h, animations, 0, 0)
    return name


def _finish_spritesheet(scene, name, frame_w, frame_h, animations, margin, spacing):
    asset = scene.assets[name]
    frames = slice_spritesheet(asset["width"], asset["height"],
                               frame_w, frame_h, margin, spacing)
    asset.update({"frame_w": int(frame_w), "frame_h": int(frame_h),
                  "cols": max(f["col"] for f in frames) + 1,
                  "rows": max(f["row"] for f in frames) + 1, "frames": frames,
                  "animations": {}})
    for aname, spec in (animations or {}).items():
        idx = [int(i) for i in spec.get("frames", [])]
        if not idx or any(i < 0 or i >= len(frames) for i in idx):
            raise ValueError(f"动画 {aname} 的帧索引超出图集帧数 {len(frames)}")
        asset["animations"][aname] = {"frames": idx,
                                      "fps": float(spec.get("fps", 8)),
                                      "loop": bool(spec.get("loop", True))}


def attach_sheet_animation(scene: Scene, entity: Entity, anim_name: str,
                           sheet: str = ""):
    """把图集资产里登记的动画挂到实体并开始播放（切分参数自动带入）。"""
    sheet = sheet or entity.image
    asset = scene.assets.get(sheet) or {}
    spec = (asset.get("animations") or {}).get(anim_name)
    if spec is None:
        raise ValueError(f"图集 {sheet} 里没有动画 {anim_name}，"
                         f"可选 {sorted(asset.get('animations') or {})}")
    entity.define_animation(anim_name, sheet, spec["frames"], spec["fps"],
                            spec["loop"], asset.get("frame_w", 0),
                            asset.get("frame_h", 0), asset.get("cols", 0))
    entity.play_animation(anim_name, restart=True)
    return entity


def make_spritesheet_ppm(frame_w, frame_h, colors):
    """生成一排纯色帧的 PPM 图集字节（示例/测试用，无需外部图片文件）。"""
    def rgb(c):
        c = c.lstrip("#")
        return bytes(int(c[i:i + 2], 16) for i in (0, 2, 4))
    row = b"".join(rgb(c) * frame_w for c in colors)
    return (f"P6\n{frame_w * len(colors)} {frame_h}\n255\n".encode()
            + row * frame_h)


def make_pixel_sprite(rows, palette=None):
    """像素画精灵（GameMaker 像素风）：字符串行 + 调色板，返回 (pixels, palette)。"""
    return list(rows), dict(palette or {"X": "#ffb84d", "O": "#222222", "W": "#ffffff"})


def snap(value: float, grid: int) -> float:
    """像素模式坐标吸附。"""
    return round(value / max(1, grid)) * max(1, grid)


# ---------------- 粒子效果（Godot/Unity 式） ----------------
@dataclass
class Particle:
    x: float; y: float; vx: float; vy: float
    life: float = 0.6; age: float = 0.0
    color: str = "#ffd94d"; size: float = 4.0; gravity: float = 500.0

    @property
    def alive(self): return self.age < self.life
    @property
    def alpha(self): return max(0.0, 1.0 - self.age / max(0.01, self.life))


class ParticleSystem:
    def __init__(self, seed=11):
        self.particles = []
        self.rng = random.Random(seed)

    def burst(self, x, y, count=14, color="#ffd94d", speed=220.0, life=0.6, size=4.0):
        for _ in range(count):
            a = self.rng.uniform(0, 2 * math.pi)
            v = self.rng.uniform(speed * 0.3, speed)
            self.particles.append(Particle(x, y, math.cos(a) * v, math.sin(a) * v - 80,
                                           life=self.rng.uniform(life * 0.5, life),
                                           color=color, size=size))
        return count

    def update(self, dt):
        for p in self.particles:
            p.age += dt; p.vy += p.gravity * dt; p.x += p.vx * dt; p.y += p.vy * dt
        self.particles = [p for p in self.particles if p.alive]
        return len(self.particles)


# ---------------- 2D 镜头跟随（Godot Camera2D / Construct ScrollTo 式） ----------------
@dataclass
class Camera2D:
    x: float = 0.0; y: float = 0.0
    view_w: int = 960; view_h: int = 540
    smoothing: float = 8.0       # 越大跟得越紧
    deadzone: float = 60.0

    def follow(self, tx, ty, world_w, world_h, dt=1/60):
        goal_x = tx - self.view_w / 2
        goal_y = ty - self.view_h / 2
        if abs(goal_x - self.x) > self.deadzone:
            goal_x += self.deadzone if goal_x < self.x else -self.deadzone
            k = min(1.0, self.smoothing * dt)
            self.x += (goal_x - self.x) * k
        if abs(goal_y - self.y) > self.deadzone:
            k = min(1.0, self.smoothing * dt)
            self.y += (goal_y - self.y) * k
        self.x = max(0.0, min(self.x, max(0.0, world_w - self.view_w)))
        self.y = max(0.0, min(self.y, max(0.0, world_h - self.view_h)))
        return self.x, self.y

    def to_screen(self, x, y):
        return x - self.x, y - self.y


# ---------------- 零代码事件规则（Construct 式：当…就…） ----------------
RULE_CONDITIONS = ("on_start", "overlap", "score_at_least", "lives_at_most",
                   "every_seconds", "key_pressed", "no_enemies", "player_falling")
RULE_ACTIONS = ("add_score", "add_lives", "destroy", "spawn", "message", "win", "lose",
                "set_gravity", "teleport_player", "burst", "heal_full",
                "pause", "checkpoint", "play_animation")


def validate_rules(rules):
    for i, r in enumerate(rules or []):
        if not isinstance(r, dict) or "when" not in r or "then" not in r:
            raise ValueError(f"规则 {i} 格式不对：需要 when/then")
        ctype = (r["when"] or {}).get("type")
        if ctype not in RULE_CONDITIONS:
            raise ValueError(f"规则 {i} 未知条件：{ctype}，可选 {RULE_CONDITIONS}")
        for a in r["then"]:
            if (a or {}).get("type") not in RULE_ACTIONS:
                raise ValueError(f"规则 {i} 未知动作：{(a or {}).get('type')}，可选 {RULE_ACTIONS}")
    return True


def rule_text(rule) -> str:
    """把规则读成人话：当 玩家碰到金币 就 加10分、销毁它。"""
    w = rule.get("when", {})
    cond = {"on_start": "游戏开始", "overlap": f"{w.get('a','玩家')}碰到{w.get('b','')}",
            "score_at_least": f"分数≥{w.get('value')}", "lives_at_most": f"生命≤{w.get('value')}",
            "every_seconds": f"每{w.get('seconds')}秒", "key_pressed": f"按下{w.get('key')}键",
            "no_enemies": "敌人全灭", "player_falling": "玩家下落中"}.get(w.get("type"), str(w))
    acts = []
    for a in rule.get("then", []):
        acts.append({"add_score": f"加{a.get('value',0)}分", "add_lives": f"生命{a.get('value',0):+}",
                     "destroy": f"销毁{a.get('target','它')}", "spawn": f"生成{a.get('kind','')}",
                     "message": f"提示「{a.get('text','')}」", "win": "通关", "lose": "失败",
                     "set_gravity": f"重力={a.get('value')}", "teleport_player": "传送玩家",
                     "burst": "粒子爆发", "heal_full": "生命回满", "pause": "暂停游戏",
                     "checkpoint": "设检查点（重生点）",
                     "play_animation": f"播放动画{a.get('animation','')}"}.get(a.get("type"), str(a)))
    return f"当 {cond} 就 " + "、".join(acts)


class GameSession:
    """一局游戏：物理步进 + 玩法规则。keys 为按下的键名集合（left/right/up/down/jump）。"""

    def __init__(self, scene: Scene, seed: int = 7, _run_ready: bool = True):
        # 深拷贝，避免污染编辑器里的场景
        self.scene = Scene.from_dict(scene.to_dict())
        # 瓦片展开进实体（金币/终点瓦片也能被规则与玩法处理）；
        # 实心瓦片只绘制，物理跑横向合并的大碰撞体（Godot 4.5 chunk 思路）
        existing = {e.id for e in self.scene.entities}
        tiles = self.scene.tile_entities()
        self.tile_count = len(tiles)
        for te in tiles:
            if te.id not in existing:
                if te.solid:
                    te.solid = False
                    te.tags = te.tags + ["visual_tile"]
                self.scene.entities.append(te)
        colliders = self.scene.merged_tile_colliders()
        self.tile_collider_count = len(colliders)
        for col in colliders:
            if col.id not in existing:
                self.scene.entities.append(col)
        self.score = 0
        self.lives = 3
        self.time = 0.0
        self.state = "playing"   # playing/paused/win/lose（暂停状态机，Godot 式）
        self._pause_key_down = False
        self.events = []
        self.messages = []
        self.particles = ParticleSystem(seed)
        self.camera = Camera2D(view_w=self.scene.width, view_h=self.scene.height)
        self.rng = random.Random(seed)
        self._spawn_t = 0.0
        self._hurt_cd = 0.0
        self._rule_done = set()
        self._rule_timers = {}
        self._started = False
        self.script_log = []       # 脚本 log() 输出
        self.script_errors = []    # 脚本错误（不崩游戏，记录在此）
        self.signal_log = []       # [(node_id, signal, args)] 发射记录
        self._finished = False
        p = self.scene.player()
        self._spawn = (p.x, p.y) if p else (0, 0)
        if p:
            self.camera.follow(p.cx, p.cy, self.scene.world_w, self.scene.world_h, dt=1.0)
        # 节点脚本 + 声明式信号接线（v1.2）：先装脚本、接线，再 ready（子先父后）
        for e in self.scene.entities:
            e._signal_observer = lambda nid, name, args: \
                self.signal_log.append((nid, name, list(args)))
        load_node_scripts(self, scene)
        wire_connections(self)
        self._scripted = [e for e, _d in self.scene.walk() if e._script_ns]
        if _run_ready:   # 读档恢复时不重跑 ready（脚本顶层仍会重新装载）
            for e, _depth in reversed(list(self.scene.walk())):
                call_script_hook(self, e, "ready")
                e.emit_signal("ready")

    # ---- 暂停/状态机（Godot get_tree().paused 式：世界冻结，菜单/按键仍响应） ----
    @property
    def paused(self):
        return self.state == "paused"

    def pause(self):
        if self.state == "playing":
            self.state = "paused"
            return True
        return False

    def resume(self):
        if self.state == "paused":
            self.state = "playing"
            return True
        return False

    def toggle_pause(self):
        return self.resume() if self.paused else self.pause()

    def finish(self):
        """结束一局：调用脚本 exit_tree（父先子后逆序），只执行一次。"""
        if self._finished:
            return
        self._finished = True
        for e, _depth in reversed(list(self.scene.walk())):
            call_script_hook(self, e, "exit_tree")
            e.emit_signal("exited")

    def step(self, dt: float, keys=frozenset(), mouse=None):
        """推进 dt 秒，返回本步事件列表。"""
        ev = []
        # 暂停键边沿触发（按住不连跳）；暂停中世界/脚本/粒子全冻结，只听恢复键
        pause_key = bool(set(keys) & {"pause", "escape", "esc", "p"})
        if pause_key and not self._pause_key_down and self.state in ("playing", "paused"):
            self.toggle_pause()
            ev.append("paused" if self.paused else "resumed")
            self.events.extend(ev)
            if self.paused:
                self._pause_key_down = pause_key
                return ev
        self._pause_key_down = pause_key
        if self.state != "playing":
            return ev
        dt = min(dt, 0.05)
        self.time += dt
        self._hurt_cd = max(0.0, self._hurt_cd - dt)
        s = self.scene
        p = s.player()

        # --- 玩家输入 ---
        if p:
            left = "left" in keys or "a" in keys
            right = "right" in keys or "d" in keys
            if p.kind == "player":
                p.vx = (right - left) * p.speed
                if ("jump" in keys or "up" in keys or "w" in keys or "space" in keys) and p.on_ground:
                    p.vy = -p.jump
                    p.on_ground = False
                    ev.append("jump")
            else:  # catcher 只左右
                p.vx = (right - left) * p.speed
                p.vy = 0.0

        # --- 接物模式：生成掉落物 ---
        if s.mode == "catch":
            self._spawn_t -= dt
            if self._spawn_t <= 0:
                self._spawn_t = 0.9
                x = self.rng.uniform(20, s.width - 60)
                s.entities.append(Entity(id=f"fall{int(self.time*1000)}_{self.rng.randint(0,9999)}",
                                         kind="falling", x=x, y=-40, w=34, h=34,
                                         color="#ffb84d", shape="oval", text="🍎", vy=230))

        # --- 巡逻 ---
        for e in s.entities:
            if e.patrol > 0:
                e.x += e._dir * e.speed * 0.45 * dt
                if e.x > e._home_x + e.patrol:
                    e.x = e._home_x + e.patrol; e._dir = -1
                elif e.x < e._home_x - e.patrol:
                    e.x = e._home_x - e.patrol; e._dir = 1

        # --- 物理积分 + 碰撞 ---
        solids = [e for e in s.entities if e.solid]
        for e in s.entities:
            if e.kind in ("platform", "text") or e.sensor and e.kind != "falling":
                continue
            if e.gravity:
                e.vy += s.gravity * dt
            # X 轴（传感器如掉落物不与地面碰撞，掉出屏幕算漏接）
            e.x += e.vx * dt
            for sol in ([] if e.sensor else solids):
                if e.overlaps(sol):
                    if e.vx > 0: e.x = sol.x - e.w
                    elif e.vx < 0: e.x = sol.x + sol.w
            # Y 轴
            e.y += e.vy * dt
            e.on_ground = False
            for sol in ([] if e.sensor else solids):
                if e.overlaps(sol):
                    if e.vy > 0:
                        e.y = sol.y - e.h; e.vy = 0; e.on_ground = True
                    elif e.vy < 0:
                        e.y = sol.y + sol.h; e.vy = 0
            e.x = max(0.0, min(e.x, s.world_w - e.w))
            if s.pixel_mode and e.kind in ("player", "catcher"):
                e.x = snap(e.x, s.pixel_size)

        # --- 传感器 / 玩法 ---
        if p:
            for e in list(s.entities):
                if e is p or not e.sensor:
                    continue
                if e.kind == "falling":
                    if e.overlaps(p):
                        e.emit_signal("caught", 10)
                        s.remove(e.id); self.score += 10; ev.append("catch")
                    elif e.y > s.height:
                        s.remove(e.id); self.lives -= 1; ev.append("miss")
                        if self.lives <= 0:
                            self.state = "lose"; ev.append("lose")
                    continue
                if not e.overlaps(p):
                    continue
                if e.kind == "coin":
                    e.emit_signal("collected", 10)
                    s.remove(e.id); self.score += 10; ev.append("coin")
                    p.emit_signal("score_changed", self.score)
                elif e.kind == "goal":
                    e.emit_signal("reached")
                    self.state = "win"; self.score += 100; ev.append("win")
                elif e.kind == "enemy" and self._hurt_cd <= 0:
                    # 踩头消灭，否则受伤
                    if p.vy > 60 and p.y + p.h - e.y < e.h * 0.6:
                        e.emit_signal("stomped")
                        s.remove(e.id); p.vy = -p.jump * 0.7; self.score += 20; ev.append("stomp")
                    else:
                        self.lives -= 1; self._hurt_cd = 1.0; ev.append("hurt")
                        p.emit_signal("hurt", self.lives)
                        if self.lives <= 0:
                            p.emit_signal("died")
                        p.x, p.y = self._spawn; p.vx = p.vy = 0
                        if self.lives <= 0:
                            self.state = "lose"; ev.append("lose")
            if p.kind == "player" and p.y > s.world_h + 80:
                self.lives -= 1; ev.append("fall")
                p.x, p.y = self._spawn; p.vx = p.vy = 0
                if self.lives <= 0:
                    self.state = "lose"; ev.append("lose")
        # --- 粒子 / 镜头 / 事件规则 ---
        if p:
            burst_colors = {"coin": "#ffd94d", "stomp": "#e85454", "hurt": "#ff5252",
                            "win": "#54c46a", "catch": "#ffb84d"}
            for name in ev:
                if name in burst_colors:
                    self.particles.burst(p.cx, p.cy, 18 if name == "win" else 12,
                                         color=burst_colors[name])
            if s.camera_follow:
                self.camera.follow(p.cx, p.cy, s.world_w, s.world_h, dt)
        self.particles.update(dt)
        ev.extend(self._run_rules(dt, keys))
        for e in s.entities:      # 图集动画推进（暂停时已在上方返回，不推进）
            e.update_animation(dt)
        # 节点脚本 process 钩子（Godot _process 式，场景树前序）
        for e in self._scripted:
            if e in s.entities:
                call_script_hook(self, e, "process", dt)
        self.events.extend(ev)
        return ev

    # --- 零代码规则引擎 ---
    def _find(self, ref):
        """规则里引用实体：id、kind 名、player、a/b（重叠双方）。"""
        if ref in ("player", "hero", "玩家"):
            return self.scene.player()
        e = self.scene.get(ref)
        if e:
            return e
        hits = self.scene.query(kind=ref)
        return hits[0] if hits else None

    def _run_rules(self, dt, keys):
        ev = []
        s = self.scene
        for i, rule in enumerate(s.rules):
            w = rule.get("when", {})
            ctype = w.get("type")
            once = rule.get("once", ctype in ("on_start", "score_at_least", "no_enemies"))
            if once and i in self._rule_done:
                continue
            hit, ctx = False, {}
            if ctype == "on_start":
                hit = not self._started
            elif ctype == "overlap":
                a, b = self._find(w.get("a", "player")), self._find(w.get("b", ""))
                # b 是 kind 时逐个找重叠的那个
                if b is not None and w.get("b") in KINDS:
                    b = next((e for e in s.query(kind=w["b"]) if a and e.overlaps(a)), None)
                hit = bool(a and b and a.overlaps(b))
                ctx = {"a": a, "b": b}
            elif ctype == "score_at_least":
                hit = self.score >= float(w.get("value", 0))
            elif ctype == "lives_at_most":
                hit = self.lives <= int(w.get("value", 1))
            elif ctype == "every_seconds":
                self._rule_timers[i] = self._rule_timers.get(i, 0.0) + dt
                if self._rule_timers[i] >= float(w.get("seconds", 5)):
                    self._rule_timers[i] = 0.0; hit = True
            elif ctype == "key_pressed":
                hit = str(w.get("key", "")).lower() in keys
            elif ctype == "no_enemies":
                hit = not s.query(kind="enemy")
            elif ctype == "player_falling":
                p = s.player(); hit = bool(p and p.vy > 300)
            if not hit:
                continue
            if once:
                self._rule_done.add(i)
            for a in rule.get("then", []):
                ev.extend(self._do_action(a, ctx))
        self._started = True
        return ev

    def _do_action(self, a, ctx):
        s, p = self.scene, self.scene.player()
        t = a.get("type")
        if t == "add_score":
            self.score += int(a.get("value", 0)); return ["rule_score"]
        if t == "add_lives":
            self.lives = max(0, self.lives + int(a.get("value", 0))); return ["rule_lives"]
        if t == "heal_full":
            self.lives = 3; return ["rule_heal"]
        if t == "destroy":
            target = ctx.get(a.get("target", "b")) or self._find(a.get("target", ""))
            if target:
                s.remove(target.id)
            return ["rule_destroy"]
        if t == "spawn":
            kind = a.get("kind", "coin")
            x = float(a.get("x", (p.x + 120) if p else 200)); y = float(a.get("y", 300))
            eid = f"spawn{int(self.time*1000)}_{self.rng.randint(0, 9999)}"
            s.entities.append(Entity(eid, kind, kind, x, y, 30, 30,
                                     color=a.get("color", "#ffd94d"), shape="oval",
                                     text=a.get("text", "★" if kind == "coin" else "")))
            return ["rule_spawn"]
        if t == "message":
            self.messages.append(str(a.get("text", ""))); return ["rule_message"]
        if t == "win":
            self.state = "win"; return ["win"]
        if t == "lose":
            self.state = "lose"; return ["lose"]
        if t == "set_gravity":
            s.gravity = float(a.get("value", 1600)); return ["rule_gravity"]
        if t == "teleport_player" and p:
            p.x, p.y = float(a.get("x", p.x)), float(a.get("y", p.y)); p.vx = p.vy = 0
            return ["rule_teleport"]
        if t == "pause":
            return ["paused"] if self.pause() else []
        if t == "checkpoint" and p:
            self._spawn = (p.x, p.y); return ["checkpoint"]
        if t == "play_animation":
            target = ctx.get(a.get("target", "b")) or self._find(a.get("target", "player"))
            if target and a.get("animation"):
                try:
                    if a["animation"] in target.animations:
                        target.play_animation(a["animation"], restart=True)
                    else:   # 图集里登记了但还没挂到实体：现挂现播
                        attach_sheet_animation(s, target, a["animation"])
                    return ["rule_animation"]
                except ValueError:
                    return []
            return []
        if t == "burst":
            x = float(a.get("x", p.cx if p else 480)); y = float(a.get("y", p.cy if p else 270))
            self.particles.burst(x, y, int(a.get("count", 20)), color=a.get("color", "#ffd94d"))
            return ["rule_burst"]
        return []

    # ---- 存档快照（GDevelop Save State / RPG Maker 存档槽式） ----
    def snapshot(self, label: str = "") -> dict:
        """整局快照：场景（含已吃金币的缺席/实体位置速度）+ 分数/生命/时间/
        状态/检查点/规则进度/镜头。脚本内部变量不存（读档时脚本顶层重新装载）。"""
        return {"format": "puppy-save", "version": 1, "engine_version": VERSION,
                "label": label, "scene_name": self.scene.name,
                "saved_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "score": self.score, "lives": self.lives,
                "time": round(self.time, 3), "state": self.state,
                "messages": list(self.messages), "spawn": list(self._spawn),
                "rule_done": sorted(self._rule_done),
                "rule_timers": {str(k): v for k, v in self._rule_timers.items()},
                "camera": {"x": self.camera.x, "y": self.camera.y},
                "homes": {e.id: [e._home_x, e._dir] for e in self.scene.entities},
                # 瓦片已展开进 entities，存档不再带 tilemap，
                # 否则读档会把已吃掉的金币瓦片重新展开回来
                "scene": {**self.scene.to_dict(), "tilemap": {}}}

    @classmethod
    def from_snapshot(cls, data: dict) -> "GameSession":
        if not isinstance(data, dict) or data.get("format") != "puppy-save":
            raise ValueError("不是小狗引擎存档（format 不对）")
        if int(data.get("version", 0)) != 1:
            raise ValueError(f"存档版本 {data.get('version')} 不支持（本引擎读 v1）")
        sess = cls(Scene.from_dict(data["scene"]), _run_ready=False)
        sess.score = int(data.get("score", 0)); sess.lives = int(data.get("lives", 3))
        sess.time = float(data.get("time", 0.0))
        sess.state = data.get("state", "playing")
        if sess.state not in ("playing", "paused", "win", "lose"):
            sess.state = "playing"
        sess.messages = list(data.get("messages") or [])
        spawn = data.get("spawn") or [0, 0]
        sess._spawn = (float(spawn[0]), float(spawn[1]))
        sess._rule_done = set(data.get("rule_done") or [])
        sess._rule_timers = {int(k): float(v)
                             for k, v in (data.get("rule_timers") or {}).items()}
        sess._started = sess.time > 0
        cam = data.get("camera") or {}
        sess.camera.x, sess.camera.y = float(cam.get("x", 0)), float(cam.get("y", 0))
        for eid, (hx, d) in (data.get("homes") or {}).items():
            e = sess.scene.get(eid)
            if e:
                e._home_x, e._dir = float(hx), float(d)
        sess.signal_log.clear(); sess.events.clear()
        return sess

    def run_script(self, seconds: float, script=None, fps: int = 60):
        """无头模拟：script(t)->keys。自我使用/测试用。"""
        script = script or (lambda t: frozenset())
        steps = int(seconds * fps)
        for i in range(steps):
            self.step(1.0 / fps, script(i / fps))
            if self.state != "playing":
                break
        self.finish()
        return {"score": self.score, "lives": self.lives, "state": self.state,
                "time": round(self.time, 2), "events": self.events,
                "script_log": self.script_log, "script_errors": self.script_errors,
                "signals": [list(x) for x in self.signal_log]}


class SaveSlots:
    """存档槽（RPG Maker 式）：目录下 slot_1..N.json + slot_0 自动存档。
    文件带 sha256 校验和，篡改/损坏读档直接报错；写入走临时文件+原子替换。"""

    def __init__(self, directory: str, max_slots: int = 8):
        self.directory = directory
        self.max_slots = int(max_slots)

    def _path(self, slot):
        slot = int(slot)
        if slot < 0 or slot > self.max_slots:
            raise ValueError(f"存档槽须在 0（自动存档）..{self.max_slots} 之间")
        return os.path.join(self.directory,
                            "autosave.json" if slot == 0 else f"slot_{slot}.json")

    def save(self, slot, session: GameSession, label: str = "") -> dict:
        path = self._path(slot)
        os.makedirs(self.directory, exist_ok=True)
        payload = session.snapshot(label or ("自动存档" if int(slot) == 0 else ""))
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        doc = {"checksum": hashlib.sha256(body.encode("utf-8")).hexdigest(),
               "payload": payload}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return self.info(slot)

    def _read(self, slot):
        path = self._path(slot)
        if not os.path.exists(path):
            raise ValueError(f"存档槽 {slot} 是空的")
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        payload = doc.get("payload") or {}
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        if hashlib.sha256(body.encode("utf-8")).hexdigest() != doc.get("checksum"):
            raise ValueError(f"存档槽 {slot} 校验和不对（文件已损坏或被改过）")
        return payload

    def load(self, slot) -> GameSession:
        return GameSession.from_snapshot(self._read(slot))

    def info(self, slot) -> dict:
        path = self._path(slot)
        base = {"slot": int(slot), "exists": os.path.exists(path)}
        if not base["exists"]:
            return base
        try:
            d = self._read(slot)
            base.update({k: d.get(k) for k in
                         ("label", "scene_name", "score", "lives", "time",
                          "state", "saved_at", "engine_version")})
        except Exception as ex:
            base.update({"corrupt": True, "error": str(ex)})
        return base

    def list_slots(self):
        return [self.info(i) for i in range(0, self.max_slots + 1)]

    def delete(self, slot) -> bool:
        path = self._path(slot)
        if os.path.exists(path):
            os.remove(path)
            return True
        return False


# ---------------- 音效合成（标准库 WAV） ----------------
def tone_wav(freq=440.0, dur=0.15, kind="sine", volume=0.5, rate=22050, slide=0.0) -> bytes:
    buf = io.BytesIO()
    n = int(rate * dur)
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            t = i / rate
            f = freq * (1 + slide * t / max(dur, 1e-6))
            ph = 2 * math.pi * f * t
            if kind == "square":
                v = 1.0 if math.sin(ph) >= 0 else -1.0
            elif kind == "noise":
                v = random.Random(i).uniform(-1, 1)
            else:
                v = math.sin(ph)
            env = 1.0 - i / n
            frames += struct.pack("<h", int(max(-1, min(1, v * volume * env)) * 32767))
        w.writeframes(bytes(frames))
    return buf.getvalue()


SFX = {
    "jump": lambda: tone_wav(380, 0.16, "sine", 0.5, slide=1.2),
    "coin": lambda: tone_wav(990, 0.14, "square", 0.35, slide=0.5),
    "hurt": lambda: tone_wav(220, 0.25, "square", 0.45, slide=-0.6),
    "stomp": lambda: tone_wav(180, 0.15, "noise", 0.5),
    "win": lambda: tone_wav(660, 0.4, "sine", 0.5, slide=0.8),
    "catch": lambda: tone_wav(760, 0.12, "sine", 0.5, slide=0.4),
}


def sfx_wav(name: str) -> bytes:
    if name not in SFX:
        raise ValueError(f"未知音效：{name}，可选 {sorted(SFX)}")
    return SFX[name]()


# ---------------- 示例游戏 ----------------
def make_platformer() -> Scene:
    s = Scene(name="小狗大冒险", mode="platform")
    s.add(Entity("ground", "地面", "platform", 0, 500, 960, 40, color="#5da85d"))
    s.add(Entity("p1", "平台1", "platform", 220, 410, 160, 20, color="#8a6d4b"))
    s.add(Entity("p2", "平台2", "platform", 470, 320, 160, 20, color="#8a6d4b"))
    s.add(Entity("p3", "平台3", "platform", 700, 410, 160, 20, color="#8a6d4b"))
    s.add(Entity("hero", "小狗", "player", 40, 440, 40, 48, color="#ffb84d", shape="oval",
                 text="🐶", frames=["🐶", "🐕"], frame_ms=250))
    for i, (x, y) in enumerate([(260, 360), (320, 360), (520, 270), (580, 270), (740, 360)]):
        s.add(Entity(f"coin{i}", "金币", "coin", x, y, 26, 26, color="#ffd94d", shape="oval",
                     text="★", frames=["#ffd94d", "#fff3a0"], frame_ms=300))
    s.add(Entity("enemy1", "小怪", "enemy", 560, 462, 38, 38, color="#e85454", shape="oval",
                 text="👾", patrol=90, speed=160))
    s.add(Entity("goal", "终点", "goal", 890, 420, 44, 80, color="#54c46a", text="🏁"))
    s.add(Entity("title", "标题", "text", 330, 30, 300, 40, color="#ffffff", text="小狗大冒险：方向键移动，空格跳"))
    return s


def make_catch_game() -> Scene:
    s = Scene(name="接苹果", mode="catch", bg="#bfe3ff")
    s.add(Entity("ground", "地面", "platform", 0, 510, 960, 30, color="#5da85d"))
    s.add(Entity("basket", "篮子", "catcher", 440, 462, 84, 48, color="#c47b3a", text="🧺", speed=420))
    s.add(Entity("title", "标题", "text", 360, 30, 300, 40, color="#333333", text="接苹果：左右键移动篮子"))
    return s


def make_tilemap_level() -> Scene:
    """瓦片地图关卡：宽世界（1920）+ 镜头跟随 + 像素模式 + 零代码规则。"""
    s = Scene(name="瓦片大冒险", mode="platform", world_width=1920, pixel_mode=True, pixel_size=4)
    rows = [
        "................................................",
        "................................................",
        "................................................",
        "..........C........C..........C.........C.......",
        ".........###......###........###.......###......",
        "................................................",
        "................................................",
        "..#####......#####......#####......#####.......",
        ".............................................G..",
        ".............................................G..",
        ".....C.....C...........C.....C...........C..G..",
        "################################################",
        "################################################",
    ]
    s.tilemap = {"tile_size": 40, "rows": rows, "legend": {
        "#": {"kind": "platform", "color": "#6b8e4e", "name": "草地瓦片",
              "autotile": "grass",   # 四邻自动拼接：边缘/角/内部不同外观
              "variants": {"top": {"color": "#7fb35a", "text": "▔"},
                           "center": {"color": "#55763c"},
                           "left": {"color": "#67914a"}, "right": {"color": "#67914a"},
                           "bottom": {"color": "#4a6633"},
                           "top_left": {"color": "#86bc62"}, "top_right": {"color": "#86bc62"},
                           "single": {"color": "#8fbf6a"}}},
        "C": {"kind": "coin", "color": "#ffd94d", "text": "★", "name": "金币瓦片"},
        "E": {"kind": "enemy", "color": "#e85454", "text": "👾", "name": "小怪瓦片"},
        "G": {"kind": "goal", "color": "#54c46a", "text": "🏁", "name": "终点瓦片"},
    }}
    pixels, palette = make_pixel_sprite(
        [".XX....XX.", ".XXXXXXXX.", "XXOWXXWOXX", "XXXXXXXXXX",
         ".XXXXXXXX.", "..X.XX.X..", ".XX....XX."],
        {"X": "#ffb84d", "O": "#222222", "W": "#ffffff"})
    s.add(Entity("hero", "像素小狗", "player", 40, 400, 40, 40, color="#ffb84d",
                 text="🐶", pixels=pixels, palette=palette,
                 components=["gravity", "camera_target", "pixel_sprite"]))
    s.add(Entity("title", "标题", "text", 40, 30, 420, 40, color="#ffffff",
                 text="瓦片大冒险：镜头跟随，走到最右边通关"))
    s.rules = [
        {"when": {"type": "on_start"},
         "then": [{"type": "message", "text": "收集金币，分数到 30 有奖励！"}]},
        {"when": {"type": "score_at_least", "value": 30},
         "then": [{"type": "add_lives", "value": 1},
                  {"type": "message", "text": "奖励：生命 +1"},
                  {"type": "burst", "count": 30, "color": "#54c46a"}]},
        {"when": {"type": "every_seconds", "seconds": 8},
         "then": [{"type": "burst", "count": 10, "color": "#ffffff"}]},
    ]
    return s


def make_spritesheet_lab() -> Scene:
    """图集动画实验室：PPM 图集切 4 帧走路动画 + autotile 草地 + 金币/终点。
    无头 simulate 向右走即可通关；动画帧随时间轮播（current_animation_frame）。"""
    s = Scene(name="图集动画实验室", mode="platform")
    s.tilemap = {"tile_size": 40, "rows": [
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "......C......C......G...",
        "########################",
        "########################",
    ], "legend": {
        "#": {"kind": "platform", "color": "#6b8e4e", "name": "草地",
              "autotile": "grass",
              "variants": {"top": {"color": "#7fb35a"}, "center": {"color": "#55763c"}}},
        "C": {"kind": "coin", "color": "#ffd94d", "text": "★", "name": "金币"},
        "G": {"kind": "goal", "color": "#54c46a", "text": "🏁", "name": "终点"},
    }}
    register_spritesheet_data(
        s, "hero_sheet",
        make_spritesheet_ppm(32, 32, ["#ffb84d", "#ff9f2e", "#ffb84d", "#e8890c"]),
        32, 32, animations={"walk": {"frames": [0, 1, 2, 3], "fps": 8, "loop": True},
                            "idle": {"frames": [0], "fps": 1, "loop": True}})
    hero = Entity("hero", "小狗", "player", 40, 392, 40, 48, color="#ffb84d",
                  text="🐶", image="hero_sheet")
    attach_sheet_animation(s, hero, "walk")
    s.add(hero)
    s.add(Entity("title", "标题", "text", 300, 30, 420, 40, color="#ffffff",
                 text="图集动画实验室：4 帧走路动画，P/Esc 暂停"))
    s.rules = [{"when": {"type": "on_start"},
                "then": [{"type": "message", "text": "走路动画播放中，向右通关！"}]}]
    return s


EXAMPLES = {"platformer": make_platformer, "catch": make_catch_game,
            "tilemap": make_tilemap_level, "spritesheet": make_spritesheet_lab}


# ---------------- 导出独立游戏包（v1.2 增强：清单/哈希/资源/脚本/校验） ----------------
def _package_files(scene: Scene) -> dict:
    """组装导出包内容 {相对路径: bytes}：关卡+引擎源码+脚本+资源+清单。
    缺失的外部资源/脚本不静默丢弃，记进 manifest 的 missing 列表。"""
    here = os.path.dirname(os.path.abspath(__file__))          # enginecore/
    root = os.path.dirname(here)                               # puppy-engine/
    base = getattr(scene, "_base_dir", "") or os.getcwd()
    files, missing = {}, []
    files["level.json"] = json.dumps(scene.to_dict(), ensure_ascii=False,
                                     indent=2).encode("utf-8")
    files["HOW_TO_RUN.txt"] = (
        f"{scene.name}（小狗游戏引擎 v{VERSION} 导出）\n"
        "运行：python puppy_engine.py play level.json\n"
        "校验包完整性：python puppy_engine.py verify-package .\n"
        "操作：方向键/WASD 移动，空格跳跃。需要 Python 3.10+（自带 tkinter）。\n"
        "注意：关卡里的节点脚本是 Python 代码，只运行你信任的游戏包。\n").encode("utf-8")
    for rel in ("puppy_engine.py", "enginecore/__init__.py", "enginecore/core.py",
                "enginecore/cli.py", "enginecore/gui.py"):
        p = os.path.join(root, rel)
        if os.path.exists(p):
            with open(p, "rb") as f:
                files[rel] = f.read()
    # 节点脚本：内嵌代码抽成 scripts/<id>.py 便于查看；文件脚本按原相对路径打包
    for e in scene.entities:
        if e.script:
            files[f"scripts/{e.id}.py"] = e.script.encode("utf-8")
        if e.script_path:
            p = e.script_path if os.path.isabs(e.script_path) else \
                os.path.join(base, e.script_path)
            if os.path.exists(p):
                with open(p, "rb") as f:
                    files[e.script_path.replace(os.sep, "/")] = f.read()
            else:
                missing.append(f"脚本 {e.script_path}（节点 {e.id}）")
    # 登记资源：有内嵌数据的已在 level.json；外部文件打包到 resources/
    for name, res in (scene.resources or {}).items():
        if res.get("data"):
            continue
        path = res.get("path", "")
        p = path if os.path.isabs(path) else os.path.join(base, path)
        if path and os.path.exists(p):
            with open(p, "rb") as f:
                files["resources/" + os.path.basename(path)] = f.read()
        elif path:
            missing.append(f"资源 {name}（{path}）")
    manifest = {"game": scene.name, "engine": "puppy-engine",
                "engine_version": VERSION, "level": "level.json",
                "entities": len(scene.entities),
                "resources": resource_manifest(scene),
                "connections": scene.connections, "missing": missing,
                "files": [{"path": k, "size": len(v),
                           "sha256": hashlib.sha256(v).hexdigest()}
                          for k, v in sorted(files.items())]}
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False,
                                        indent=2).encode("utf-8")
    return files


def export_package(scene: Scene, out_zip: str) -> str:
    """导出 zip 游戏包：关卡 JSON + 引擎源码 + 脚本 + 资源 + manifest 清单。
    解压后 python puppy_engine.py play level.json 即可玩；verify_package 可校验。"""
    files = _package_files(scene)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in sorted(files.items()):
            z.writestr(rel, data)
    return out_zip


def export_package_dir(scene: Scene, out_dir: str) -> str:
    """导出为目录（与 zip 内容一致），方便直接运行/二次打包。"""
    files = _package_files(scene)
    for rel, data in files.items():
        p = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
    return out_dir


def verify_package(path: str) -> dict:
    """校验导出包（zip 或目录）：清单存在、每文件大小/哈希对得上、
    level.json 可解析、清单里没有 missing。返回 {ok, errors, files, game}。"""
    errors, contents = [], {}
    if os.path.isdir(path):
        for dirpath, _dirs, names in os.walk(path):
            for n in names:
                full = os.path.join(dirpath, n)
                rel = os.path.relpath(full, path).replace(os.sep, "/")
                with open(full, "rb") as f:
                    contents[rel] = f.read()
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            if bad:
                errors.append(f"zip 内文件损坏：{bad}")
            for n in z.namelist():
                contents[n] = z.read(n)
    else:
        return {"ok": False, "errors": [f"不是 zip 包或目录：{path}"],
                "files": [], "game": ""}
    manifest = None
    if "manifest.json" not in contents:
        errors.append("缺少 manifest.json 清单")
    else:
        try:
            manifest = json.loads(contents["manifest.json"].decode("utf-8"))
        except Exception as ex:
            errors.append(f"manifest.json 解析失败：{ex}")
    if manifest:
        for item in manifest.get("files", []):
            data = contents.get(item["path"])
            if data is None:
                errors.append(f"清单文件缺失：{item['path']}")
            elif len(data) != item["size"] or \
                    hashlib.sha256(data).hexdigest() != item["sha256"]:
                errors.append(f"文件内容与清单不一致（大小/哈希）：{item['path']}")
        for m in manifest.get("missing", []):
            errors.append(f"导出时已缺失：{m}")
    if "level.json" not in contents:
        errors.append("缺少 level.json")
    else:
        try:
            Scene.from_dict(json.loads(contents["level.json"].decode("utf-8")))
        except Exception as ex:
            errors.append(f"level.json 校验失败：{ex}")
    for required in ("puppy_engine.py", "enginecore/core.py"):
        if required not in contents:
            errors.append(f"缺少引擎文件：{required}")
    return {"ok": not errors, "errors": errors, "files": sorted(contents),
            "game": (manifest or {}).get("game", "")}


def export_html(scene: Scene, out_path: str) -> str:
    """导出单文件网页游戏（Phaser/Construct/Cocos 的网页路线）：双击 HTML 就能玩。
    内嵌关卡 JSON + Canvas 渲染 + 基础物理/金币/终点/镜头跟随，精灵图以 data URI 内嵌。"""
    level = json.dumps(scene.to_dict(), ensure_ascii=False)
    html = """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>__NAME__</title><style>body{margin:0;background:#222;display:grid;place-items:center;height:100vh}
canvas{background:__BG__;max-width:100vw}</style></head><body>
<canvas id="c" width="__W__" height="__H__"></canvas><script>
const L=__LEVEL__;const cv=document.getElementById('c'),x=cv.getContext('2d');
let ents=JSON.parse(JSON.stringify(L.entities));
const ts=(L.tilemap||{}).tile_size||40,legend=(L.tilemap||{}).legend||{};
((L.tilemap||{}).rows||[]).forEach((row,ry)=>{[...row].forEach((ch,rx)=>{const s=legend[ch];
if(s)ents.push({id:'t'+rx+'_'+ry,kind:s.kind||'platform',x:rx*ts,y:ry*ts,w:ts,h:ts,
color:s.color||'#888',text:s.text||'',solid:(s.kind||'platform')==='platform',
sensor:['coin','goal','enemy'].includes(s.kind)});});});
const imgs={};for(const n in (L.assets||{})){const im=new Image();
im.src='data:image/'+L.assets[n].format+';base64,'+L.assets[n].data;imgs[n]=im;}
let p=ents.find(e=>e.kind==='player'||e.kind==='catcher'),score=0,state='playing',keys={},camX=0,last=0,paused=false;
const spawn=p?[p.x,p.y]:[0,0];if(p){p.vx=0;p.vy=0;}
addEventListener('keydown',e=>{const k=e.key.toLowerCase();if((k==='p'||k==='escape')&&!keys[k])paused=!paused;keys[k]=1;});
addEventListener('keyup',e=>keys[e.key.toLowerCase()]=0);
function frame(t){const dt=Math.min(.05,(t-last)/1000||0);last=t;
if(p&&state==='playing'&&!paused){p.vx=(((keys.arrowright||keys.d)?1:0)-((keys.arrowleft||keys.a)?1:0))*(p.speed||260);
if(p.kind==='player'){p.vy+=(L.gravity||1600)*dt;
if((keys[' ']||keys.arrowup||keys.w)&&p.ground){p.vy=-(p.jump||620);p.ground=false;}}
p.x+=p.vx*dt;p.y+=p.vy*dt;p.ground=false;
for(const s of ents)if(s.solid&&p.x<s.x+s.w&&p.x+p.w>s.x&&p.y<s.y+s.h&&p.y+p.h>s.y){
if(p.vy>0&&p.y+p.h-s.y<28){p.y=s.y-p.h;p.vy=0;p.ground=true;}}
p.x=Math.max(0,Math.min(p.x,(L.world_width||L.width)-p.w));
ents=ents.filter(e=>{if(e.sensor&&p.x<e.x+e.w&&p.x+p.w>e.x&&p.y<e.y+e.h&&p.y+p.h>e.y){
if(e.kind==='coin'){score+=10;return false;}if(e.kind==='goal'){state='win';score+=100;}
if(e.kind==='enemy'){p.x=spawn[0];p.y=spawn[1];}}return true;});}
camX=p?Math.max(0,Math.min(p.x-L.width/2,Math.max(0,(L.world_width||L.width)-L.width))):0;
x.clearRect(0,0,L.width,L.height);
for(const e of ents){if(e.visible===false)continue;const sx=e.x-camX;if(sx+e.w<0||sx>L.width)continue;
const anim=e.current_animation&&(e.animations||{})[e.current_animation];
if(anim&&imgs[anim.sheet]&&imgs[anim.sheet].complete){const asset=(L.assets||{})[anim.sheet]||{};
const step=Math.floor((paused?0:t/1000)*(anim.fps||8));
const fi=anim.frames[anim.loop?step%anim.frames.length:Math.min(step,anim.frames.length-1)];
const fr=(asset.frames||[])[fi]||{x:(fi%(anim.cols||asset.cols||1))*(anim.frame_w||asset.frame_w||e.w),
y:Math.floor(fi/(anim.cols||asset.cols||1))*(anim.frame_h||asset.frame_h||e.h),
w:anim.frame_w||asset.frame_w||e.w,h:anim.frame_h||asset.frame_h||e.h};
x.drawImage(imgs[anim.sheet],fr.x,fr.y,fr.w,fr.h,sx,e.y,e.w,e.h);}
else if(e.image&&imgs[e.image]&&imgs[e.image].complete)x.drawImage(imgs[e.image],sx,e.y,e.w,e.h);
else{x.fillStyle=e.color||'#888';x.beginPath();
if(e.shape==='oval')x.ellipse(sx+e.w/2,e.y+e.h/2,e.w/2,e.h/2,0,0,7);else x.rect(sx,e.y,e.w,e.h);
x.fill();if(e.text){x.fillStyle='#222';x.font='16px sans-serif';x.textAlign='center';
x.fillText(e.text,sx+e.w/2,e.y+e.h/2+6);}}}
x.fillStyle='#fff';x.font='bold 18px sans-serif';x.textAlign='left';
x.fillText('分数 '+score+(state==='win'?'  🎉通关':paused?'  ⏸ 已暂停（P/Esc 继续）':''),12,26);
requestAnimationFrame(frame);}requestAnimationFrame(frame);
</script></body></html>"""
    html = (html.replace("__NAME__", scene.name).replace("__BG__", scene.bg)
            .replace("__W__", str(scene.width)).replace("__H__", str(scene.height))
            .replace("__LEVEL__", level))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


# ---------------- 3D 基础：软件渲染 ----------------
@dataclass
class Camera:
    x: float = 0.0
    y: float = 1.6
    z: float = -6.0
    yaw: float = 0.0      # 弧度，0 朝 +Z
    pitch: float = 0.0
    fov: float = 70.0

    def move(self, keys, dt: float, speed: float = 4.0):
        fwd = ("w" in keys or "up" in keys) - ("s" in keys or "down" in keys)
        strafe = ("d" in keys or "right" in keys) - ("a" in keys or "left" in keys)
        if "q" in keys: self.yaw -= 1.8 * dt
        if "e" in keys: self.yaw += 1.8 * dt
        sy, cy = math.sin(self.yaw), math.cos(self.yaw)
        self.x += (sy * fwd + cy * strafe) * speed * dt
        self.z += (cy * fwd - sy * strafe) * speed * dt
        if "space" in keys: self.y += speed * dt
        if "shift" in keys: self.y -= speed * dt
        return self


@dataclass
class Cube:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    size: float = 1.0
    color: str = "#4da3ff"


def default_3d_scene():
    return [Cube(0, 0, 0, 1.6, "#e85454"), Cube(-2.6, 0, 2.5, 1.2, "#54c46a"),
            Cube(2.6, 0, 2.5, 1.2, "#4da3ff"), Cube(0, 0, 5.5, 2.0, "#ffb84d"),
            Cube(-2.6, 0, 8, 1.4, "#b47be8"), Cube(2.6, 0, 8, 1.4, "#54c4c4")]


_FACES = [  # (顶点索引, 明暗系数)
    ((0, 1, 2, 3), 0.75), ((4, 5, 6, 7), 1.0), ((0, 1, 5, 4), 0.55),
    ((2, 3, 7, 6), 0.9), ((1, 2, 6, 5), 0.65), ((0, 3, 7, 4), 0.85),
]


def _shade(hex_color: str, k: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i+2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)))


def project_point(cam: Camera, px, py, pz, width=960, height=540):
    """世界坐标 -> 屏幕坐标，相机后方返回 None。"""
    dx, dy, dz = px - cam.x, py - cam.y, pz - cam.z
    sy, cy = math.sin(-cam.yaw), math.cos(-cam.yaw)
    x1 = dx * cy - dz * sy
    z1 = dx * sy + dz * cy
    sp, cp = math.sin(-cam.pitch), math.cos(-cam.pitch)
    y2 = dy * cp - z1 * sp
    z2 = dy * sp + z1 * cp
    if z2 <= 0.1:
        return None
    f = (height / 2) / math.tan(math.radians(cam.fov) / 2)
    return (width / 2 + x1 * f / z2, height / 2 - y2 * f / z2, z2)


def render_3d(cam: Camera, cubes, width=960, height=540):
    """返回按远近排序的多边形 [(depth, [(sx,sy)...], color)]，画家算法。"""
    polys = []
    for c in cubes:
        s = c.size / 2
        verts = [(c.x + dx, c.y + dy, c.z + dz)
                 for dx, dy, dz in [(-s, -s, -s), (s, -s, -s), (s, s, -s), (-s, s, -s),
                                    (-s, -s, s), (s, -s, s), (s, s, s), (-s, s, s)]]
        proj = [project_point(cam, *v, width, height) for v in verts]
        for idx, shade in _FACES:
            pts = [proj[i] for i in idx]
            if any(p is None for p in pts):
                continue
            depth = sum(p[2] for p in pts) / 4
            color = _shade(c.color, shade)
            # 距离雾（Unreal/O3DE 氛围的软件近似）：越远越融进天空色
            fog = min(0.75, max(0.0, (depth - 6) / 18))
            if fog:
                def mix(a, b): return int(a + (b - a) * fog)
                rgb = [int(color[i:i+2], 16) for i in (1, 3, 5)]
                sky = (0x87, 0xb7, 0xe8)
                color = "#%02x%02x%02x" % tuple(mix(rgb[i], sky[i]) for i in range(3))
            polys.append((depth, [(p[0], p[1]) for p in pts], color))
    polys.sort(key=lambda t: -t[0])
    return polys


# ================= v1.2：信号 / 节点脚本 / 资源导入（Godot 式） =================
class Signal:
    """信号（Godot 式观察者）：定义参数、连接/断开、防重复、一次性、带参发射。"""

    def __init__(self, name, params=()):
        self.name = name
        self.params = tuple(params)
        self._conns = []          # [(callback, once)]

    def connect(self, callback, once=False):
        if any(cb == callback for cb, _ in self._conns):
            return False          # 防重复连接
        self._conns.append((callback, bool(once)))
        return True

    def disconnect(self, callback):
        before = len(self._conns)
        self._conns = [(cb, o) for cb, o in self._conns if cb != callback]
        return len(self._conns) != before

    def is_connected(self, callback):
        return any(cb == callback for cb, _ in self._conns)

    def connection_count(self):
        return len(self._conns)

    def emit(self, *args):
        if self.params and len(args) != len(self.params):
            raise TypeError(f"信号 {self.name} 需要参数 {self.params}，"
                            f"实际传了 {len(args)} 个")
        results, keep = [], []
        for cb, once in list(self._conns):
            results.append(cb(*args))
            if not once:
                keep.append((cb, once))
        self._conns = keep        # 一次性连接发射后自动断开
        return results


# 各 kind 的内置信号（参数名）；另有通用 ready()/exited()
BUILTIN_SIGNALS = {
    "coin": (("collected", ("value",)),),
    "goal": (("reached", ()),),
    "enemy": (("stomped", ()),),
    "falling": (("caught", ("value",)), ("missed", ())),
    "player": (("hurt", ("lives",)), ("died", ()), ("score_changed", ("score",))),
    "catcher": (("score_changed", ("score",)),),
}


# ---------------- 节点脚本挂载（Godot attach script 式，Python 版） ----------------
# 安全边界（诚实说明）：脚本用 exec 在本进程运行。下面的受限 builtins 只是
# 减少误用、让 API 表面干净，**不是沙箱**——懂 Python 的人仍可通过对象
# 引用逃逸到完整解释器。只运行自己写/信任的脚本与游戏包，不要运行来路
# 不明的关卡脚本。真隔离需要子进程/容器，本版未做（见 README 短板）。
SCRIPT_HOOKS = ("ready", "process", "exit_tree")
_SCRIPT_BUILTINS = {k: __builtins__[k] if isinstance(__builtins__, dict)
                    else getattr(__builtins__, k)
                    for k in ("print", "len", "range", "min", "max", "abs",
                              "int", "float", "str", "bool", "list", "dict",
                              "tuple", "set", "round", "enumerate", "zip",
                              "sorted", "True", "False", "None",
                              "Exception", "ValueError", "RuntimeError",
                              "KeyError", "IndexError", "TypeError")}


def attach_script(entity: Entity, code: str = "", path: str = ""):
    """给节点挂 Python 脚本：code 内嵌代码字符串，或 path 脚本文件相对路径。"""
    if code:
        compile(code, f"<script:{entity.id}>", "exec")   # 先语法检查再挂
        entity.script = code
    if path:
        entity.script_path = path
    if not code and not path:
        raise ValueError("attach_script 需要 code 或 path 至少一个")
    return entity


def _script_source(entity, base_dir):
    if entity.script:
        return entity.script, f"<script:{entity.id}>"
    if entity.script_path:
        p = entity.script_path if os.path.isabs(entity.script_path) else \
            os.path.join(base_dir or os.getcwd(), entity.script_path)
        with open(p, encoding="utf-8") as f:
            return f.read(), p
    return None, None


def load_node_scripts(session, source_scene=None):
    """为场景里挂了脚本的节点装载脚本。脚本可用变量：
    node（本节点 Entity）、scene、session、get_node(path)、emit(信号,*参)、
    log(msg)、math。钩子：ready() / process(delta) / exit_tree()，
    也认 Godot 风格 _ready/_process/_exit_tree。错误记入 session.script_errors。"""
    base = getattr(source_scene, "_base_dir", "") or \
        getattr(session.scene, "_base_dir", "")
    for e in session.scene.entities:
        if not (e.script or e.script_path):
            continue
        try:
            code, where = _script_source(e, base)
            ns = {"__builtins__": dict(_SCRIPT_BUILTINS), "math": math,
                  "node": e, "scene": session.scene, "session": session,
                  "get_node": lambda path, _e=e: session.scene.get_node(path, _e.id),
                  "emit": lambda name, *a, _e=e: _e.emit_signal(name, *a),
                  "log": lambda msg, _e=e: session.script_log.append(
                      f"[{_e.id}] {msg}")}
            exec(compile(code, where, "exec"), ns)
            e._script_ns = ns
            # 脚本里用 SIGNALS = {"died": ("reason",)} 声明自定义信号
            for name, params in (ns.get("SIGNALS") or {}).items():
                e.define_signal(name, tuple(params))
        except Exception:
            session.script_errors.append(
                f"节点 {e.id} 脚本装载失败：\n{traceback.format_exc(limit=3)}")
            e._script_ns = None
    return session


def call_script_hook(session, entity, hook, *args):
    ns = entity._script_ns
    if not ns:
        return None
    fn = ns.get(hook) or ns.get("_" + hook)
    if not callable(fn):
        return None
    try:
        return fn(*args)
    except Exception:
        session.script_errors.append(
            f"节点 {entity.id} 脚本 {hook} 出错：\n{traceback.format_exc(limit=3)}")
        return None


def wire_connections(session):
    """把 Scene.connections 声明式连接接到目标节点脚本的同名函数上。"""
    wired = 0
    for conn in session.scene.connections:
        src = session.scene.get(conn.get("from", ""))
        dst = session.scene.get(conn.get("to", ""))
        method = conn.get("method", "")
        fn = (dst._script_ns or {}).get(method) if dst else None
        if not src or not dst or not callable(fn):
            session.script_errors.append(
                f"信号连接失败：{conn}（源/目标节点或目标脚本函数 {method} 不存在）")
            continue
        def handler(*args, _fn=fn, _dst=dst, _m=method):
            try:
                return _fn(*args)
            except Exception:
                session.script_errors.append(
                    f"节点 {_dst.id} 信号处理 {_m} 出错：\n"
                    f"{traceback.format_exc(limit=3)}")
        if src.connect_signal(conn.get("signal", ""), handler):
            wired += 1
    return wired


# ---------------- 资源导入管理（Godot import 式：登记/哈希/类型/缺失检查） ----------------
RESOURCE_TYPES = {".png": "image", ".gif": "image", ".ppm": "image",
                  ".jpg": "image", ".jpeg": "image", ".bmp": "image",
                  ".wav": "audio", ".mp3": "audio", ".ogg": "audio",
                  ".json": "data", ".txt": "text", ".md": "text",
                  ".py": "script", ".csv": "data"}
MAX_RESOURCE_BYTES = 16 * 1024 * 1024
EMBED_LIMIT = 256 * 1024


def detect_resource_type(path, data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:6] in (b"GIF87a", b"GIF89a") \
            or data[:2] in (b"P6", b"P3"):
        return "image"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio"
    ext = os.path.splitext(path)[1].lower()
    if ext in RESOURCE_TYPES:
        return RESOURCE_TYPES[ext]
    try:
        data.decode("utf-8")
        return "text"
    except UnicodeDecodeError:
        return "binary"


def _resource_meta(path, data: bytes) -> dict:
    meta = {"path": path, "type": detect_resource_type(path, data),
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if meta["type"] == "image":
        try:
            meta.update(sprite_info(data))
        except ValueError:
            meta["format"] = os.path.splitext(path)[1].lstrip(".").lower()
    elif meta["type"] == "audio" and data[:4] == b"RIFF":
        try:
            with wave.open(io.BytesIO(data)) as w:
                meta.update({"format": "wav", "channels": w.getnchannels(),
                             "rate": w.getframerate(),
                             "duration": round(w.getnframes() / w.getframerate(), 3)})
        except Exception:
            pass
    elif meta["type"] == "data" and path.lower().endswith(".json"):
        try:
            obj = json.loads(data.decode("utf-8"))
            meta["json_keys"] = sorted(obj)[:20] if isinstance(obj, dict) else \
                f"list[{len(obj)}]" if isinstance(obj, list) else type(obj).__name__
        except Exception as ex:
            meta["json_error"] = str(ex)
    elif meta["type"] == "script":
        try:
            compile(data.decode("utf-8"), path, "exec")
            meta["syntax_ok"] = True
        except SyntaxError as ex:
            meta["syntax_ok"] = False
            meta["syntax_error"] = str(ex)
    return meta


def import_resource(scene: Scene, path: str, name: str = "", embed: bool = False) -> str:
    """登记/导入资源：识别类型、算哈希、提取元数据（图片尺寸/音频时长/JSON 键）。
    embed=True 且 ≤256KB 时 base64 内嵌进关卡（自包含）；图片同时进精灵资产库。"""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) > MAX_RESOURCE_BYTES:
        raise ValueError(f"资源超过 {MAX_RESOURCE_BYTES // 1024 // 1024}MB 上限：{path}")
    name = name or os.path.splitext(os.path.basename(path))[0]
    meta = _resource_meta(path, data)
    if embed:
        if len(data) > EMBED_LIMIT:
            raise ValueError(f"内嵌资源上限 {EMBED_LIMIT // 1024}KB，{path} 太大，"
                             "请不带 embed 登记为外部文件")
        meta["data"] = base64.b64encode(data).decode()
    scene.resources[name] = meta
    if meta["type"] == "image" and meta.get("format") in ("png", "gif", "ppm"):
        scene.assets[name] = {"format": meta["format"], "width": meta["width"],
                              "height": meta["height"],
                              "data": base64.b64encode(data).decode()}
    return name


def register_resource_data(scene: Scene, name: str, data: bytes, path: str = ""):
    """直接登记内存中的资源数据（内嵌），用于示例/程序生成资源。"""
    meta = _resource_meta(path or name, data)
    meta["data"] = base64.b64encode(data).decode()
    scene.resources[name] = meta
    return name


def resource_manifest(scene: Scene) -> list:
    return [{"name": name, **{k: v for k, v in sorted(res.items()) if k != "data"},
             "embedded": bool(res.get("data"))}
            for name, res in sorted((scene.resources or {}).items())]


def check_resources(scene: Scene, base_dir: str = "") -> dict:
    """检查登记资源：ok / missing（文件丢了）/ changed（哈希变了，该重新导入）。"""
    base = base_dir or getattr(scene, "_base_dir", "") or os.getcwd()
    ok, missing, changed = [], [], []
    for name, res in sorted((scene.resources or {}).items()):
        if res.get("data"):
            data = base64.b64decode(res["data"])
            (ok if hashlib.sha256(data).hexdigest() == res.get("sha256")
             else changed).append(name)
            continue
        path = res.get("path", "")
        p = path if os.path.isabs(path) else os.path.join(base, path)
        if not path or not os.path.exists(p):
            missing.append(name)
            continue
        with open(p, "rb") as f:
            data = f.read()
        (ok if hashlib.sha256(data).hexdigest() == res.get("sha256")
         else changed).append(name)
    # 实体引用的精灵资产也要在
    for e in scene.entities:
        if e.image and e.image not in scene.assets and e.image not in (scene.resources or {}):
            missing.append(f"精灵:{e.image}（实体 {e.id}）")
    return {"ok": ok, "missing": missing, "changed": changed}


# ---------------- 示例：信号实验室（场景树+信号+脚本挂载） ----------------
def make_signal_lab() -> Scene:
    """演示 Godot 式三件套：World/HUD 场景树层级、金币 collected 信号→HUD 脚本、
    节点脚本 ready/process 钩子。无头 simulate 即可真跑（向右走吃币）。"""
    s = Scene(name="信号实验室", mode="platform")
    s.add(Entity("world", "World 世界", "shape", 0, 0, 1, 1, color="#87b7e8"))
    s.add_child("world", Entity("ground", "地面", "platform", 0, 500, 960, 40,
                                color="#5da85d"))
    hero = Entity("hero", "小狗", "player", 40, 440, 40, 48, color="#ffb84d",
                  shape="oval", text="🐶")
    attach_script(hero, code=(
        "def ready():\n"
        "    log('小狗 ready：向右走吃金币，看 HUD 计数')\n"))
    s.add_child("world", hero)
    for i, x in enumerate((200, 340, 480)):
        coin = Entity(f"coin{i}", "金币", "coin", x, 460, 26, 26,
                      color="#ffd94d", shape="oval", text="★")
        attach_script(coin, code=(
            "base_y = node.y\n"
            "t = 0.0\n"
            "def process(delta):\n"
            "    global t\n"
            "    t += delta\n"
            "    node.y = base_y + math.sin(t * 4) * 4\n"))
        s.add_child("world", coin)
    hud = Entity("hud", "HUD 计数", "text", 330, 30, 320, 40,
                 color="#ffffff", text="金币 x0")
    attach_script(hud, code=(
        "count = 0\n"
        "def ready():\n"
        "    log('HUD ready：等待金币信号')\n"
        "def on_coin_collected(value):\n"
        "    global count\n"
        "    count += 1\n"
        "    node.text = '金币 x' + str(count)\n"
        "    log('收到 collected 信号 value=' + str(value) + '，计数=' + str(count))\n"))
    s.add_child("world", hud)
    goal = Entity("goal", "终点", "goal", 860, 420, 44, 80,
                  color="#54c46a", text="🏁")
    attach_script(goal, code="def ready():\n    log('终点 ready')\n")
    s.add_child("world", goal)
    for i in range(3):
        s.connect_nodes(f"coin{i}", "collected", "hud", "on_coin_collected")
    register_resource_data(
        s, "level_info",
        json.dumps({"name": "信号实验室", "coins": 3, "author": "puppy-engine"},
                   ensure_ascii=False).encode("utf-8"),
        path="data/level_info.json")
    return s


EXAMPLES["signals"] = make_signal_lab
