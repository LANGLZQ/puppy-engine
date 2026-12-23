import base64, json, os, struct, sys, tempfile, unittest, zlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from enginecore.core import (Entity, Scene, GameSession, EXAMPLES, Camera2D,
                             ParticleSystem, import_sprite, sprite_info, snap,
                             validate_rules, rule_text, export_html, make_tilemap_level)


def tiny_png(w=4, h=3):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class TestSprite(unittest.TestCase):
    def test_sprite_info_and_import(self):
        self.assertEqual(sprite_info(tiny_png(8, 6)),
                         {"format": "png", "width": 8, "height": 6})
        gif = b"GIF89a" + struct.pack("<HH", 10, 5) + b"\x00" * 20
        self.assertEqual(sprite_info(gif)["format"], "gif")
        with self.assertRaises(ValueError):
            sprite_info(b"not an image")
        s = EXAMPLES["platformer"]()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "hero.png")
            open(p, "wb").write(tiny_png())
            name = import_sprite(s, p)
            s.get("hero").image = name
            s2 = Scene.from_dict(s.to_dict())
        self.assertEqual(name, "hero")
        self.assertEqual(s2.assets["hero"]["width"], 4)
        self.assertEqual(base64.b64decode(s2.assets["hero"]["data"])[:8],
                         b"\x89PNG\r\n\x1a\n")
        self.assertEqual(s2.get("hero").image, "hero")


class TestTilemap(unittest.TestCase):
    def test_tile_entities_and_set_tile(self):
        s = make_tilemap_level()
        tiles = s.tile_entities()
        self.assertGreater(len(tiles), 100)
        self.assertTrue(any(t.kind == "goal" and t.sensor for t in tiles))
        self.assertTrue(any(t.kind == "platform" and t.solid for t in tiles))
        s.set_tile(0, 0, "#")
        self.assertEqual(s.tilemap["rows"][0][0], "#")
        s.set_tile(0, 0, ".")
        self.assertEqual(s.tilemap["rows"][0][0], ".")

    def test_tilemap_level_winnable_with_camera(self):
        sess = GameSession(make_tilemap_level())
        r = sess.run_script(25, lambda t: frozenset({"right", "jump"})
                            if int(t * 2) % 2 == 0 else frozenset({"right"}))
        self.assertEqual(r["state"], "win")
        self.assertGreater(sess.camera.x, 500)          # 镜头跟随滚动了
        self.assertIn("rule_lives", r["events"])        # 分数规则给了生命
        self.assertEqual(sess.lives, 4)
        self.assertTrue(sess.messages)


class TestRules(unittest.TestCase):
    def test_validate_and_text(self):
        validate_rules([{"when": {"type": "score_at_least", "value": 30},
                         "then": [{"type": "add_lives", "value": 1}]}])
        with self.assertRaises(ValueError):
            validate_rules([{"when": {"type": "nope"}, "then": []}])
        with self.assertRaises(ValueError):
            validate_rules([{"when": {"type": "on_start"},
                             "then": [{"type": "explode"}]}])
        txt = rule_text({"when": {"type": "overlap", "a": "player", "b": "enemy"},
                         "then": [{"type": "destroy", "target": "b"},
                                  {"type": "add_score", "value": 20}]})
        self.assertIn("当", txt); self.assertIn("加20分", txt)

    def test_overlap_rule_destroy_and_score(self):
        s = Scene()
        s.add(Entity("g", kind="platform", x=0, y=500, w=960, h=40))
        s.add(Entity("h", kind="player", x=40, y=452, w=40, h=48))
        s.add(Entity("box", kind="shape", x=140, y=460, w=30, h=30))
        s.rules = [{"when": {"type": "overlap", "a": "player", "b": "box"},
                    "then": [{"type": "destroy", "target": "b"},
                             {"type": "add_score", "value": 20},
                             {"type": "message", "text": "开箱！"}]}]
        sess = GameSession(s)
        r = sess.run_script(2, lambda t: frozenset({"right"}))
        self.assertEqual(sess.score, 20)
        self.assertIsNone(sess.scene.get("box"))
        self.assertEqual(sess.messages, ["开箱！"])
        self.assertIn("rule_destroy", r["events"])

    def test_every_seconds_spawn_and_key(self):
        s = Scene()
        s.add(Entity("g", kind="platform", x=0, y=500, w=960, h=40))
        s.add(Entity("h", kind="player", x=40, y=452, w=40, h=48))
        s.rules = [{"when": {"type": "every_seconds", "seconds": 1},
                    "then": [{"type": "spawn", "kind": "coin", "x": 300, "y": 460}]},
                   {"when": {"type": "key_pressed", "key": "x"}, "once": True,
                    "then": [{"type": "heal_full"}]}]
        sess = GameSession(s); sess.lives = 1
        sess.run_script(2.5, lambda t: frozenset({"x"}))
        self.assertGreaterEqual(len(sess.scene.query(kind="coin")), 2)
        self.assertEqual(sess.lives, 3)


class TestCameraParticlesPixel(unittest.TestCase):
    def test_camera_follow_clamp(self):
        cam = Camera2D(view_w=960, view_h=540)
        for _ in range(120):
            cam.follow(1800, 270, 1920, 540)
        self.assertAlmostEqual(cam.x, 960, delta=70)
        cam.follow(100, 270, 1920, 540, dt=1.0)
        self.assertGreaterEqual(cam.x, 0)
        self.assertEqual(Camera2D().follow(480, 270, 960, 540), (0.0, 0.0))

    def test_particles_lifecycle(self):
        ps = ParticleSystem()
        ps.burst(100, 100, 20)
        self.assertEqual(len(ps.particles), 20)
        ps.update(0.1)
        self.assertTrue(all(p.alive for p in ps.particles))
        ps.update(2.0)
        self.assertEqual(ps.particles, [])

    def test_pixel_snap_and_query(self):
        self.assertEqual(snap(13, 4), 12)
        self.assertEqual(snap(14, 4), 16)
        s = make_tilemap_level()
        self.assertTrue(s.pixel_mode)
        self.assertEqual(len(s.query(component="camera_target")), 1)
        self.assertTrue(s.player().pixels)


class TestExportHtml(unittest.TestCase):
    def test_export_html_self_contained(self):
        s = make_tilemap_level()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "game.html")
            export_html(s, p)
            html = open(p, encoding="utf-8").read()
        self.assertIn("<canvas", html)
        self.assertIn("瓦片大冒险", html)
        self.assertIn("requestAnimationFrame", html)
        self.assertIn("tilemap", html)


if __name__ == "__main__":
    unittest.main()
