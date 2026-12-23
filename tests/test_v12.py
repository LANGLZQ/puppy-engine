import hashlib, io, json, os, struct, sys, tempfile, unittest, wave, zipfile, zlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from enginecore.core import (Entity, Scene, GameSession, EXAMPLES, Signal,
                             attach_script, import_resource, check_resources,
                             resource_manifest, export_package, export_package_dir,
                             verify_package, make_signal_lab, sfx_wav, VERSION)


def tiny_png(w=4, h=3):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class TestSceneTree(unittest.TestCase):
    def build(self):
        s = Scene(name="树")
        s.add(Entity("world", "World", "shape"))
        s.add_child("world", Entity("hero", "小狗", "player", x=10, y=20))
        s.add_child("world", Entity("hud", "HUD", "text"))
        s.add_child("hero", Entity("hat", "帽子", "shape", x=2, y=3))
        return s

    def test_hierarchy_walk_path(self):
        s = self.build()
        self.assertEqual([e.id for e in s.roots()], ["world"])
        self.assertEqual([e.id for e in s.children_of("world")], ["hero", "hud"])
        self.assertEqual([(e.id, d) for e, d in s.walk()],
                         [("world", 0), ("hero", 1), ("hat", 2), ("hud", 1)])
        self.assertEqual(s.node_path("hat"), "/world/hero/hat")
        self.assertEqual(s.get_node("/world/hero/hat").id, "hat")
        self.assertEqual(s.get_node("world/小狗").id, "hero")     # 名字段
        self.assertEqual(s.get_node("../hud", from_id="hero").id, "hud")
        self.assertEqual(s.get_node(".", from_id="hero").id, "hero")
        self.assertIsNone(s.get_node("/world/nope"))
        self.assertEqual(s.global_position(s.get("hat")), (12, 23))
        self.assertIn("└─", s.tree_text())
        self.assertEqual(s.validate_tree(), [])

    def test_reparent_cycle_and_remove_subtree(self):
        s = self.build()
        with self.assertRaises(ValueError):
            s.reparent("world", "hat")          # 挂到子孙下成环
        with self.assertRaises(ValueError):
            s.reparent("hero", "hero")
        with self.assertRaises(ValueError):
            s.add_child("ghost", Entity("x"))
        s.reparent("hud", "hero")
        self.assertEqual(s.node_path("hud"), "/world/hero/hud")
        s.connect_nodes("hero", "hurt", "hud", "on_hurt")
        self.assertEqual(s.remove_subtree("hero"), 3)   # hero+hat+hud
        self.assertEqual([e.id for e in s.entities], ["world"])
        self.assertEqual(s.connections, [])             # 相关连接一并清掉

    def test_tree_serialize_roundtrip_and_old_json(self):
        s = make_signal_lab()
        s2 = Scene.from_dict(json.loads(json.dumps(s.to_dict())))
        self.assertEqual(s2.node_path("hud"), "/world/hud")
        self.assertEqual(len(s2.connections), 3)
        self.assertIn("level_info", s2.resources)
        self.assertTrue(s2.get("hud").script)
        # v1.1 旧关卡 JSON（无 parent_id/script/resources）仍可加载
        old = {"name": "旧", "entities": [{"id": "h", "kind": "player", "x": 1}]}
        s3 = Scene.from_dict(old)
        self.assertEqual(s3.get("h").parent_id, "")
        self.assertEqual(s3.resources, {})


class TestSignals(unittest.TestCase):
    def test_connect_emit_args_once_dedupe(self):
        sig = Signal("health_changed", ("old", "new"))
        got = []
        cb = lambda old, new: got.append((old, new)) or new
        self.assertTrue(sig.connect(cb))
        self.assertFalse(sig.connect(cb))            # 防重复
        self.assertTrue(sig.is_connected(cb))
        self.assertEqual(sig.emit(100, 80), [80])
        self.assertEqual(got, [(100, 80)])
        with self.assertRaises(TypeError):
            sig.emit(1)                              # 参数个数不对
        once_got = []
        sig.connect(lambda o, n: once_got.append(n), once=True)
        sig.emit(80, 50); sig.emit(50, 20)
        self.assertEqual(once_got, [50])             # 一次性只触发一回
        self.assertTrue(sig.disconnect(cb))
        self.assertFalse(sig.disconnect(cb))
        sig.emit(20, 0)
        self.assertEqual(got, [(100, 80), (80, 50), (50, 20)])

    def test_node_signals_and_declarative_connections(self):
        s = make_signal_lab()
        coin = s.get("coin0")
        self.assertTrue(coin.has_signal("collected"))
        self.assertFalse(s.connect_nodes("coin0", "collected", "hud",
                                         "on_coin_collected"))   # 已有，防重复
        with self.assertRaises(ValueError):
            s.connect_nodes("ghost", "collected", "hud", "x")
        self.assertTrue(s.disconnect_nodes("coin0", "collected", "hud",
                                           "on_coin_collected"))
        self.assertEqual(len(s.connections), 2)


class TestNodeScripts(unittest.TestCase):
    def test_hooks_ready_process_exit_and_signal_handler(self):
        sess = GameSession(make_signal_lab())
        r = sess.run_script(6, lambda t: frozenset({"right"}))
        self.assertEqual(r["state"], "win")
        self.assertEqual(r["score"], 130)
        self.assertEqual(sess.scene.get("hud").text, "金币 x3")
        self.assertEqual(r["script_errors"], [])
        # ready 子先父后：world 最后
        ready_ids = [x[0] for x in r["signals"] if x[1] == "ready"]
        self.assertEqual(ready_ids[-1], "world")
        self.assertEqual([x for x in r["signals"] if x[1] == "collected"],
                         [["coin0", "collected", [10]],
                          ["coin1", "collected", [10]],
                          ["coin2", "collected", [10]]])
        self.assertTrue(any("收到 collected" in m for m in r["script_log"]))

    def test_process_hook_moves_node_and_custom_signal(self):
        s = Scene(); s.add(Entity("g", kind="platform", x=0, y=500, w=960, h=40))
        box = Entity("box", kind="shape", x=100, y=100, w=30, h=30)
        attach_script(box, code=(
            "SIGNALS = {'moved': ('x',)}\n"
            "def process(delta):\n"
            "    node.x += 60 * delta\n"
            "    if node.x > 130:\n"
            "        emit('moved', node.x)\n"))
        s.add(box)
        sess = GameSession(s)
        seen = []
        sess.scene.get("box").connect_signal("moved", lambda x: seen.append(x),
                                             once=True)
        sess.run_script(1)
        self.assertGreater(sess.scene.get("box").x, 150)
        self.assertEqual(len(seen), 1)

    def test_script_file_and_error_capture(self):
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "bob.py")
            with open(script, "w", encoding="utf-8") as f:
                f.write("def ready():\n    log('file script ready')\n"
                        "def process(delta):\n    node.y += 10 * delta\n")
            s = Scene()
            e = Entity("c", kind="coin", x=0, y=100)
            attach_script(e, path="bob.py")
            s.add(e); s._base_dir = d
            sess = GameSession(s)
            r = sess.run_script(0.5)
            self.assertIn("[c] file script ready", r["script_log"])
            self.assertGreater(sess.scene.get("c").y, 103)
        # 脚本出错不崩游戏，记入 script_errors
        s2 = Scene()
        bad = Entity("b", kind="shape")
        attach_script(bad, code="def ready():\n    raise RuntimeError('boom')\n")
        s2.add(bad)
        sess2 = GameSession(s2)
        self.assertTrue(any("boom" in e for e in sess2.script_errors))
        with self.assertRaises(SyntaxError):
            attach_script(Entity("x"), code="def broken(:\n")


class TestResources(unittest.TestCase):
    def test_import_types_meta_and_check(self):
        s = Scene()
        with tempfile.TemporaryDirectory() as d:
            png = os.path.join(d, "hero.png"); open(png, "wb").write(tiny_png(8, 6))
            wav = os.path.join(d, "coin.wav"); open(wav, "wb").write(sfx_wav("coin"))
            js = os.path.join(d, "data.json")
            open(js, "w").write('{"level": 1, "name": "x"}')
            py = os.path.join(d, "ai.py"); open(py, "w").write("def ready():\n    pass\n")
            import_resource(s, png); import_resource(s, wav)
            import_resource(s, js, embed=True); import_resource(s, py)
            man = {r["name"]: r for r in resource_manifest(s)}
            self.assertEqual(man["hero"]["type"], "image")
            self.assertEqual((man["hero"]["width"], man["hero"]["height"]), (8, 6))
            self.assertIn("hero", s.assets)               # 图片进精灵库
            self.assertEqual(man["coin"]["type"], "audio")
            self.assertGreater(man["coin"]["duration"], 0)
            self.assertEqual(man["data"]["json_keys"], ["level", "name"])
            self.assertTrue(man["data"]["embedded"])
            self.assertTrue(man["ai"]["syntax_ok"])
            self.assertEqual(man["hero"]["sha256"],
                             hashlib.sha256(tiny_png(8, 6)).hexdigest())
            chk = check_resources(s, base_dir=d)
            self.assertEqual(sorted(chk["ok"]), ["ai", "coin", "data", "hero"])
            # 文件被改 -> changed；文件被删 -> missing
            open(png, "wb").write(tiny_png(2, 2)); os.remove(wav)
            chk2 = check_resources(s, base_dir=d)
            self.assertEqual(chk2["changed"], ["hero"])
            self.assertEqual(chk2["missing"], ["coin"])

    def test_missing_sprite_reference(self):
        s = Scene(); s.add(Entity("h", kind="player", image="ghost_img"))
        chk = check_resources(s)
        self.assertTrue(any("ghost_img" in m for m in chk["missing"]))


class TestExportV12(unittest.TestCase):
    def test_export_zip_manifest_verify_and_tamper(self):
        s = make_signal_lab()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "game.zip")
            export_package(s, out)
            v = verify_package(out)
            self.assertTrue(v["ok"], v["errors"])
            self.assertEqual(v["game"], "信号实验室")
            for name in ("manifest.json", "level.json", "scripts/hud.py",
                         "scripts/coin0.py", "enginecore/core.py"):
                self.assertIn(name, v["files"])
            with zipfile.ZipFile(out) as z:
                manifest = json.loads(z.read("manifest.json"))
                level = Scene.from_dict(json.loads(z.read("level.json")))
            self.assertEqual(manifest["engine_version"], VERSION)
            self.assertEqual(manifest["missing"], [])
            self.assertEqual(len(level.connections), 3)
            # 篡改包内文件 -> 校验必须报出来
            bad = os.path.join(d, "bad.zip")
            with zipfile.ZipFile(out) as zin, \
                    zipfile.ZipFile(bad, "w") as zout:
                for n in zin.namelist():
                    data = zin.read(n)
                    zout.writestr(n, data + b"tamper" if n == "level.json" else data)
            v2 = verify_package(bad)
            self.assertFalse(v2["ok"])
            self.assertTrue(any("level.json" in e for e in v2["errors"]))

    def test_export_dir_and_missing_resource_reported(self):
        s = make_signal_lab()
        s.resources["lost"] = {"path": "no/such/file.png", "type": "image",
                               "size": 1, "sha256": "0" * 64}
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "pkg")
            export_package_dir(s, out)
            self.assertTrue(os.path.exists(os.path.join(out, "manifest.json")))
            v = verify_package(out)
            self.assertFalse(v["ok"])                    # 缺失资源不静默
            self.assertTrue(any("lost" in e for e in v["errors"]))

    def test_example_registered_and_file_matches(self):
        self.assertIn("signals", EXAMPLES)
        here = os.path.join(os.path.dirname(__file__), "..", "examples",
                            "signals.json")
        s = Scene.load(here)
        self.assertEqual(s.name, "信号实验室")
        sess = GameSession(s)
        r = sess.run_script(6, lambda t: frozenset({"right"}))
        self.assertEqual(r["state"], "win")
        self.assertEqual(sess.scene.get("hud").text, "金币 x3")


if __name__ == "__main__":
    unittest.main()
