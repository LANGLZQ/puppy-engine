import io, json, os, sys, tempfile, unittest, wave, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from enginecore.core import (Entity, Scene, GameSession, EXAMPLES, Camera, Cube,
                             default_3d_scene, render_3d, project_point, sfx_wav,
                             tone_wav, export_package)


class TestPhysics(unittest.TestCase):
    def test_gravity_lands_on_platform(self):
        s = EXAMPLES["platformer"](); sess = GameSession(s)
        sess.run_script(1.5)
        hero = sess.scene.player()
        self.assertTrue(hero.on_ground)
        self.assertAlmostEqual(hero.y + hero.h, 500, delta=2)

    def test_jump(self):
        sess = GameSession(EXAMPLES["platformer"]())
        sess.run_script(0.6)
        y0 = sess.scene.player().y
        sess.step(1/60, frozenset({"jump"}))
        self.assertLess(sess.scene.player().vy, 0)
        sess.run_script(0.25)
        self.assertLess(sess.scene.player().y, y0 - 20)

    def test_coin_collect_and_score(self):
        s = Scene(); s.add(Entity("g", kind="platform", x=0, y=500, w=960, h=40))
        s.add(Entity("h", kind="player", x=40, y=452, w=40, h=48))
        s.add(Entity("c", kind="coin", x=140, y=460, w=26, h=26))
        sess = GameSession(s)
        r = sess.run_script(2, lambda t: frozenset({"right"}))
        self.assertIn("coin", r["events"]); self.assertEqual(r["score"], 10)

    def test_enemy_hurt_and_stomp(self):
        s = Scene(); s.add(Entity("g", kind="platform", x=0, y=500, w=960, h=40))
        s.add(Entity("h", kind="player", x=40, y=452, w=40, h=48))
        s.add(Entity("e", kind="enemy", x=160, y=462, w=38, h=38))
        sess = GameSession(s)
        r = sess.run_script(2, lambda t: frozenset({"right"}))
        self.assertIn("hurt", r["events"]); self.assertEqual(r["lives"], 2)
        # 踩头
        s2 = Scene(); s2.add(Entity("g", kind="platform", x=0, y=500, w=960, h=40))
        s2.add(Entity("h", kind="player", x=160, y=300, w=40, h=48))
        s2.add(Entity("e", kind="enemy", x=160, y=462, w=38, h=38))
        r2 = GameSession(s2).run_script(1.5)
        self.assertIn("stomp", r2["events"]); self.assertEqual(r2["score"], 20)

    def test_goal_win(self):
        sess = GameSession(EXAMPLES["platformer"]())
        # 传送到终点旁验证通关规则
        hero = sess.scene.player(); hero.x, hero.y = 850, 452
        r = sess.run_script(2, lambda t: frozenset({"right"}))
        self.assertEqual(r["state"], "win")

    def test_patrol_moves_and_bounces(self):
        s = Scene(); s.add(Entity("g", kind="platform", x=0, y=500, w=960, h=40))
        s.add(Entity("e", kind="enemy", x=400, y=462, w=38, h=38, patrol=60, speed=160))
        sess = GameSession(s); sess.run_script(3)
        e = sess.scene.get("e")
        self.assertTrue(340 - 1 <= e.x <= 460 + 1)

    def test_catch_game_catch_and_miss(self):
        sess = GameSession(EXAMPLES["catch"](), seed=3)
        def chase(t):
            p = sess.scene.player()
            falls = [e for e in sess.scene.entities if e.kind == "falling"]
            if not falls: return frozenset()
            target = max(falls, key=lambda e: e.y)
            return frozenset({"left"}) if target.cx < p.cx - 6 else \
                frozenset({"right"}) if target.cx > p.cx + 6 else frozenset()
        r = sess.run_script(15, chase)
        self.assertGreaterEqual(r["score"], 30)
        self.assertIn("catch", r["events"])
        # 不动则会漏接扣命
        r2 = GameSession(EXAMPLES["catch"](), seed=3).run_script(15)
        self.assertIn("miss", r2["events"])


class TestSceneAndAssets(unittest.TestCase):
    def test_level_json_roundtrip(self):
        s = EXAMPLES["platformer"]()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "level.json"); s.save(p)
            s2 = Scene.load(p)
        self.assertEqual(s2.name, s.name)
        self.assertEqual(len(s2.entities), len(s.entities))
        self.assertEqual(s2.player().text, "🐶")

    def test_invalid_level_rejected(self):
        with self.assertRaises(ValueError):
            Scene.from_dict({"nope": 1})
        with self.assertRaises(ValueError):
            Scene.from_dict({"entities": [{"id": "x", "kind": "alien"}]})

    def test_animation_frames(self):
        e = Entity("c", kind="coin", frames=["#ffd94d", "#fff3a0"], frame_ms=300)
        self.assertEqual(e.current_frame(0), "#ffd94d")
        self.assertEqual(e.current_frame(0.35), "#fff3a0")
        self.assertEqual(e.current_frame(0.65), "#ffd94d")
        self.assertIsNone(Entity("a").current_frame(1))

    def test_sfx_wav(self):
        for name in ("jump", "coin", "hurt", "win"):
            data = sfx_wav(name)
            with wave.open(io.BytesIO(data)) as w:
                self.assertEqual(w.getnchannels(), 1)
                self.assertGreater(w.getnframes(), 1000)
        with self.assertRaises(ValueError):
            sfx_wav("nope")

    def test_export_package(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "game.zip")
            export_package(EXAMPLES["catch"](), out)
            with zipfile.ZipFile(out) as z:
                names = z.namelist()
                level = json.loads(z.read("level.json"))
        self.assertIn("level.json", names)
        self.assertIn("HOW_TO_RUN.txt", names)
        self.assertIn("enginecore/core.py", names)
        self.assertEqual(level["mode"], "catch")


class Test3D(unittest.TestCase):
    def test_projection_center_and_behind(self):
        cam = Camera()
        p = project_point(cam, 0, 1.6, 0)
        self.assertIsNotNone(p)
        self.assertAlmostEqual(p[0], 480, delta=1)
        self.assertIsNone(project_point(cam, 0, 1.6, -20))

    def test_render_polygons_sorted(self):
        polys = render_3d(Camera(), default_3d_scene())
        self.assertGreater(len(polys), 10)
        depths = [d for d, _, _ in polys]
        self.assertEqual(depths, sorted(depths, reverse=True))

    def test_camera_move_and_turn(self):
        cam = Camera(); z0 = cam.z
        cam.move({"w"}, 1.0)
        self.assertGreater(cam.z, z0)
        cam.move({"e"}, 1.0)
        self.assertGreater(cam.yaw, 0)
        x0 = cam.x; cam.move({"w"}, 1.0)
        self.assertNotAlmostEqual(cam.x, x0)


if __name__ == "__main__":
    unittest.main()
