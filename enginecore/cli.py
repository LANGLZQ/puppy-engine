"""小狗游戏引擎 CLI。"""
import argparse, json, os, sys
from .core import (VERSION, EXAMPLES, GameSession, Scene, Camera, default_3d_scene,
                   render_3d, sfx_wav, export_package, export_package_dir,
                   verify_package, export_html, import_sprite, import_resource,
                   check_resources, resource_manifest, attach_script,
                   sprite_info, rule_text, import_spritesheet,
                   attach_sheet_animation, SaveSlots)


def _load(path_or_example):
    if path_or_example in EXAMPLES:
        return EXAMPLES[path_or_example]()
    return Scene.load(path_or_example)


def _auto_script(sess):
    if sess.scene.mode == "catch":
        def script(t):
            p = sess.scene.player()
            falls = [e for e in sess.scene.entities if e.kind == "falling"]
            if not falls or not p: return frozenset()
            target = max(falls, key=lambda e: e.y)
            return frozenset({"left"}) if target.cx < p.cx - 6 else \
                frozenset({"right"}) if target.cx > p.cx + 6 else frozenset()
        return script
    return lambda t: frozenset({"right", "jump"}) if int(t * 2) % 2 == 0 else frozenset({"right"})


def main(argv=None):
    ap = argparse.ArgumentParser(prog="puppy-engine", description="小狗游戏引擎：2D 场景编辑/物理/示例游戏 + 3D 基础")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("version")
    sub.add_parser("examples", help="列出示例游戏")
    p = sub.add_parser("new", help="生成示例关卡 JSON"); p.add_argument("example", choices=list(EXAMPLES)); p.add_argument("out")
    p = sub.add_parser("validate", help="校验关卡 JSON"); p.add_argument("level")
    p = sub.add_parser("simulate", help="无头模拟一局（自动向右+跳 / 接物自动追）")
    p.add_argument("level"); p.add_argument("--seconds", type=float, default=20)
    p = sub.add_parser("export", help="导出独立游戏包 zip（含清单，导出后自动校验）"); p.add_argument("level"); p.add_argument("out")
    p = sub.add_parser("export-dir", help="导出游戏包为目录"); p.add_argument("level"); p.add_argument("out")
    p = sub.add_parser("verify-package", help="校验导出包 zip/目录完整性"); p.add_argument("path")
    p = sub.add_parser("tree", help="打印场景树（节点层级/脚本/信号）"); p.add_argument("level")
    p = sub.add_parser("signals", help="列出节点信号与声明式连接"); p.add_argument("level")
    p = sub.add_parser("resources", help="资源清单 + 缺失/变更检查"); p.add_argument("level")
    p = sub.add_parser("import-resource", help="导入/登记资源（图片/音频/JSON/脚本…）")
    p.add_argument("level"); p.add_argument("file"); p.add_argument("--name", default="")
    p.add_argument("--embed", action="store_true", help="base64 内嵌进关卡（≤256KB）")
    p.add_argument("--out", default="")
    p = sub.add_parser("attach-script", help="给节点挂 Python 脚本文件（内嵌代码）")
    p.add_argument("level"); p.add_argument("entity"); p.add_argument("script")
    p.add_argument("--out", default="")
    p = sub.add_parser("export-html", help="导出单文件网页游戏 HTML"); p.add_argument("level"); p.add_argument("out")
    p = sub.add_parser("rules", help="列出关卡的零代码事件规则"); p.add_argument("level")
    p = sub.add_parser("sprite", help="把图片导入关卡精灵库"); p.add_argument("level"); p.add_argument("image"); p.add_argument("--entity", default=""); p.add_argument("--out", default="")
    p = sub.add_parser("sprite-info", help="查看图片格式/尺寸"); p.add_argument("image")
    p = sub.add_parser("autotile", help="看瓦片 autotile 自动拼接变体与合并碰撞体数"); p.add_argument("level")
    p = sub.add_parser("spritesheet", help="导入图集切分帧并挂动画到实体")
    p.add_argument("level"); p.add_argument("image"); p.add_argument("--frame", default="32x32", help="帧尺寸 如 32x32")
    p.add_argument("--entity", default=""); p.add_argument("--anim", default="", help="动画 如 walk:0,1,2,3@8 或 walk:0,1@8:once")
    p.add_argument("--out", default="")
    p = sub.add_parser("animations", help="列出图集与实体动画"); p.add_argument("level")
    p = sub.add_parser("save-game", help="无头模拟后存入存档槽（0=自动存档）")
    p.add_argument("level"); p.add_argument("--dir", default="saves"); p.add_argument("--slot", type=int, default=1)
    p.add_argument("--seconds", type=float, default=2); p.add_argument("--label", default="")
    p = sub.add_parser("load-game", help="读存档槽并继续无头模拟")
    p.add_argument("--dir", default="saves"); p.add_argument("--slot", type=int, default=1)
    p.add_argument("--seconds", type=float, default=5)
    p = sub.add_parser("slots", help="列出存档槽"); p.add_argument("--dir", default="saves")
    p = sub.add_parser("delete-slot", help="删除存档槽")
    p.add_argument("--dir", default="saves"); p.add_argument("--slot", type=int, default=1)
    p = sub.add_parser("sound", help="导出合成音效 WAV"); p.add_argument("name"); p.add_argument("out")
    sub.add_parser("3d-info", help="3D 场景信息（软件渲染多边形数）")
    p = sub.add_parser("play", help="打开游戏窗口"); p.add_argument("level", nargs="?", default="platformer")
    sub.add_parser("gui", help="打开编辑器")
    args = ap.parse_args(argv)
    cmd = args.cmd or "gui"

    if cmd == "version":
        print(f"小狗游戏引擎 v{VERSION}")
    elif cmd == "examples":
        for name, fn in EXAMPLES.items():
            s = fn(); print(f"{name}: {s.name}（{len(s.entities)} 个实体，模式 {s.mode}）")
        print("3d: 立方体场景（编辑器里点「3D 演示」）")
    elif cmd == "new":
        EXAMPLES[args.example]().save(args.out); print(f"已生成 {args.out}")
    elif cmd == "validate":
        s = _load(args.level); print(f"OK：{s.name}，{len(s.entities)} 个实体，模式 {s.mode}")
    elif cmd == "simulate":
        s = _load(args.level); sess = GameSession(s)
        if s.mode == "catch":
            def script(t):
                p = sess.scene.player()
                falls = [e for e in sess.scene.entities if e.kind == "falling"]
                if not falls or not p: return frozenset()
                target = max(falls, key=lambda e: e.y)
                return frozenset({"left"}) if target.cx < p.cx - 6 else \
                    frozenset({"right"}) if target.cx > p.cx + 6 else frozenset()
        else:
            script = lambda t: frozenset({"right", "jump"}) if int(t * 2) % 2 == 0 else frozenset({"right"})
        print(json.dumps(sess.run_script(args.seconds, script), ensure_ascii=False))
    elif cmd == "export":
        out = export_package(_load(args.level), args.out)
        v = verify_package(out)
        print("已导出", out, "校验:", "OK" if v["ok"] else "有问题 " + "; ".join(v["errors"]))
        return 0 if v["ok"] else 1
    elif cmd == "export-dir":
        out = export_package_dir(_load(args.level), args.out)
        v = verify_package(out)
        print("已导出目录", out, "校验:", "OK" if v["ok"] else "有问题 " + "; ".join(v["errors"]))
        return 0 if v["ok"] else 1
    elif cmd == "verify-package":
        v = verify_package(args.path)
        print(json.dumps(v, ensure_ascii=False, indent=2))
        return 0 if v["ok"] else 1
    elif cmd == "tree":
        s = _load(args.level)
        print(f"场景树：{s.name}")
        print(s.tree_text())
        problems = s.validate_tree()
        print("层级校验:", "OK" if not problems else "; ".join(problems))
    elif cmd == "signals":
        s = _load(args.level)
        for e, depth in s.walk():
            print(f"{'  ' * depth}{e.id} [{e.kind}] 信号: {', '.join(e.signal_names())}")
        print("声明式连接:")
        for c in s.connections:
            print(f"  {c['from']}.{c['signal']} -> {c['to']}.{c['method']}()")
        if not s.connections:
            print("  （无）")
    elif cmd == "resources":
        s = _load(args.level)
        for r in resource_manifest(s):
            print(f"{r['name']}: {r['type']} {r['size']}B sha256={r['sha256'][:12]}… "
                  f"{'内嵌' if r['embedded'] else r['path']}")
        print("检查:", json.dumps(check_resources(s), ensure_ascii=False))
    elif cmd == "import-resource":
        s = _load(args.level)
        name = import_resource(s, args.file, args.name, embed=args.embed)
        out = args.out or (args.level if args.level not in EXAMPLES
                           else "level-with-resource.json")
        s.save(out)
        print(f"资源 {name} 已登记 -> {out}：",
              json.dumps(resource_manifest(s)[-1] if resource_manifest(s) else {},
                         ensure_ascii=False))
    elif cmd == "attach-script":
        s = _load(args.level)
        e = s.get(args.entity)
        if not e:
            print(f"节点不存在：{args.entity}"); return 1
        with open(args.script, encoding="utf-8") as f:
            attach_script(e, code=f.read())
        out = args.out or (args.level if args.level not in EXAMPLES
                           else "level-with-script.json")
        s.save(out)
        print(f"脚本已挂到节点 {args.entity} -> {out}（注意：脚本是 Python 代码，"
              "只运行你信任的）")
    elif cmd == "export-html":
        print("已导出网页游戏", export_html(_load(args.level), args.out))
    elif cmd == "rules":
        s = _load(args.level)
        print("\n".join(f"{i+1}. {rule_text(r)}" for i, r in enumerate(s.rules)) or "无规则")
    elif cmd == "sprite-info":
        with open(args.image, "rb") as f:
            print(json.dumps(sprite_info(f.read()), ensure_ascii=False))
    elif cmd == "sprite":
        s = _load(args.level)
        name = import_sprite(s, args.image)
        if args.entity and s.get(args.entity):
            s.get(args.entity).image = name
        out = args.out or (args.level if args.level not in EXAMPLES else "level-with-sprite.json")
        s.save(out); print(f"精灵 {name} 已导入 -> {out}")
    elif cmd == "autotile":
        s = _load(args.level)
        cells = s.autotile_map()
        for c in cells:
            print(f"({c['col']},{c['row']}) {c['char']} 组={c['group']} "
                  f"mask={c['mask']} 变体={c['variant']}")
        print(f"autotile 瓦片 {len(cells)} 个；实心瓦片合并碰撞体 "
              f"{len(s.merged_tile_colliders())} 个（瓦片实体 {len(s.tile_entities())} 个）")
    elif cmd == "spritesheet":
        s = _load(args.level)
        fw, fh = (int(v) for v in args.frame.lower().split("x"))
        animations = {}
        if args.anim:
            name, _, rest = args.anim.partition(":")
            frames_part, _, tail = rest.partition("@")
            fps_part, _, loop_part = tail.partition(":")
            animations[name] = {"frames": [int(v) for v in frames_part.split(",") if v != ""],
                                "fps": float(fps_part or 8),
                                "loop": loop_part != "once"}
        sheet = import_spritesheet(s, args.image, fw, fh, animations=animations)
        asset = s.assets[sheet]
        if args.entity:
            e = s.get(args.entity)
            if not e:
                print(f"实体不存在：{args.entity}"); return 1
            e.image = sheet
            if animations:
                attach_sheet_animation(s, e, next(iter(animations)), sheet)
        out = args.out or (args.level if args.level not in EXAMPLES
                           else "level-with-spritesheet.json")
        s.save(out)
        print(f"图集 {sheet} {asset['width']}x{asset['height']} 切 {len(asset['frames'])} 帧"
              f"（{asset['cols']}列x{asset['rows']}行）动画 {list(asset['animations'])} -> {out}")
    elif cmd == "animations":
        s = _load(args.level)
        for name, a in sorted(s.assets.items()):
            if a.get("frames"):
                print(f"图集 {name}: {a['width']}x{a['height']} 帧 {len(a['frames'])} "
                      f"动画 { {k: v['frames'] for k, v in (a.get('animations') or {}).items()} }")
        for e in s.entities:
            if e.animations:
                print(f"实体 {e.id}: 动画 {sorted(e.animations)} 当前 {e.current_animation or '（未播放）'}")
    elif cmd == "save-game":
        sess = GameSession(_load(args.level))
        result = sess.run_script(args.seconds, _auto_script(sess))
        info = SaveSlots(args.dir).save(args.slot, sess, args.label)
        print(json.dumps({"simulated": {k: result[k] for k in ("score", "lives", "state", "time")},
                          "saved": info}, ensure_ascii=False))
    elif cmd == "load-game":
        sess = SaveSlots(args.dir).load(args.slot)
        print(json.dumps(sess.run_script(args.seconds, _auto_script(sess)),
                         ensure_ascii=False))
    elif cmd == "slots":
        for info in SaveSlots(args.dir).list_slots():
            print(json.dumps(info, ensure_ascii=False))
    elif cmd == "delete-slot":
        print("已删除" if SaveSlots(args.dir).delete(args.slot) else "该槽本来就是空的")
    elif cmd == "sound":
        with open(args.out, "wb") as f: f.write(sfx_wav(args.name))
        print(f"已写 {args.out}（{os.path.getsize(args.out)} 字节）")
    elif cmd == "3d-info":
        cam = Camera(); polys = render_3d(cam, default_3d_scene())
        print(f"3D 立方体 {len(default_3d_scene())} 个，可见多边形 {len(polys)} 个（软件渲染，画家算法）")
    elif cmd in ("gui", "play"):
        from .gui import run_gui
        run_gui(_load(args.level) if cmd == "play" else None, play=(cmd == "play"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
