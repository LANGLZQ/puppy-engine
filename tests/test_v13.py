import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from enginecore.core import (Entity, Scene, GameSession, EXAMPLES, SaveSlots,
                             autotile_variant, slice_spritesheet,
                             import_spritesheet, attach_sheet_animation,
                             make_spritesheet_ppm, register_spritesheet_data,
                             make_tilemap_level, export_html, VERSION)


def grass_scene(rows):
    s = Scene(name="草地", mode="platform")
    s.tilemap = {"tile_size": 40, "rows": rows, "legend": {
        "#": {"kind": "platform", "color": "#6b8e4e", "autotile": "grass",
              "variants": {"top": {"color": "#7fb35a", "text": "T"},
                           "center": {"color": "#55763c"},
                           "single": {"color": "#8fbf6a"}}},
        "C": {"kind": "coin", "color": "#ffd94d", "text": "★"}}}
    return s


class TestAutotile(unittest.TestCase):
    def test_variant_names(self):
        self.assertEqual(autotile_variant(0), "single")
        self.assertEqual(autotile_variant(15), "join_nesw")
        self.assertEqual(autotile_variant(14), "join_esw")   # 缺北=上边缘
        self.assertEqual(autotile_variant(10), "join_ew")    # 横向走廊

    def test_mask_and_variant_applied(self):
        s = grass_scene(["...", ".#.", "###", "###"])
        cells = {(c["col"], c["row"]): c for c in s.autotile_map()}
        # (1,1) 只连南边；(1,2) 四面都连；(0,2) 连东+南=左上角
        self.assertEqual(cells[(1, 1)]["variant"], "join_s")
        self.assertEqual(cells[(1, 2)]["variant"], "join_nesw")
        self.assertEqual(cells[(0, 2)]["variant"], "join_es")
        tiles = {t.id: t for t in s.tile_entities()}
        self.assertEqual(tiles["tile_1_2"].color, "#55763c")   # center 别名生效
        self.assertEqual(tiles["tile_1_2"].tile_variant, "join_nesw")
        self.assertIn("autotile:join_nesw", tiles["tile_1_2"].tags)

    def test_set_tile_recomputes_neighbors(self):
        s = grass_scene(["...", ".#.", "..."])
        self.assertEqual(s.autotile_map()[0]["variant"], "single")
        s.set_tile(2, 1, "#")     # 右边加一块，两块变体都应自动更新
        variants = {(c["col"], c["row"]): c["variant"] for c in s.autotile_map()}
        self.assertEqual(variants[(1, 1)], "join_e")
        self.assertEqual(variants[(2, 1)], "join_w")
        s.set_tile(2, 1, ".")
        self.assertEqual(s.autotile_map()[0]["variant"], "single")

    def test_merged_colliders_and_session_physics(self):
        s = make_tilemap_level()
        colliders = s.merged_tile_colliders()
        solid_tiles = [t for t in s.tile_entities() if t.solid]
        self.assertLess(len(colliders), len(solid_tiles) // 4)
        self.assertTrue(all(c.solid and not c.visible for c in colliders))
        # 合并体总面积 = 实心瓦片总面积（不丢碰撞）
        self.assertEqual(sum(c.w * c.h for c in colliders),
                         sum(t.w * t.h for t in solid_tiles))
        sess = GameSession(s)     # 会话里瓦片只绘制、合并体做物理，仍能通关
        self.assertEqual(sess.tile_collider_count, len(colliders))
        r = sess.run_script(25, lambda t: frozenset({"right", "jump"})
                            if int(t * 2) % 2 == 0 else frozenset({"right"}))
        self.assertEqual(r["state"], "win")


class TestSpritesheet(unittest.TestCase):
    def test_slice_grid_margin_spacing(self):
        frames = slice_spritesheet(128, 64, 32, 32)
        self.assertEqual(len(frames), 8)
        self.assertEqual(frames[5], {"index": 5, "col": 1, "row": 1,
                                     "x": 32, "y": 32, "w": 32, "h": 32})
        frames = slice_spritesheet(100, 40, 30, 30, margin=5, spacing=5)
        self.assertEqual([f["x"] for f in frames], [5, 40])
        with self.assertRaises(ValueError):
            slice_spritesheet(20, 20, 32, 32)

    def test_import_and_play_loop_and_once(self):
        s = Scene()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hero.ppm")
            open(path, "wb").write(make_spritesheet_ppm(
                16, 16, ["#ff0000", "#00ff00", "#0000ff", "#ffff00"]))
            name = import_spritesheet(s, path, 16, 16, animations={
                "walk": {"frames": [0, 1, 2, 3], "fps": 4, "loop": True},
                "jump": {"frames": [2, 3], "fps": 10, "loop": False}})
        self.assertEqual(len(s.assets[name]["frames"]), 4)
        hero = s.add(Entity("hero", kind="player", x=0, y=0, w=16, h=16))
        attach_sheet_animation(s, hero, "walk", name)
        self.assertEqual(hero.current_animation_frame(), 0)
        hero.update_animation(0.26)                    # 4fps -> 第 1 帧
        self.assertEqual(hero.current_animation_frame(), 1)
        self.assertEqual(hero.current_animation_rect(s)["x"], 16)
        hero.update_animation(1.0)                     # 循环回绕
        self.assertIn(hero.current_animation_frame(), (0, 1, 2, 3))
        finished = []
        hero.connect_signal("animation_finished", finished.append)
        attach_sheet_animation(s, hero, "jump", name)
        hero.update_animation(1.0)                     # 非循环播完停末帧+信号
        self.assertEqual(hero.current_animation_frame(), 3)
        self.assertFalse(hero.animation_playing)
        self.assertEqual(finished, ["jump"])
        # 动画定义随关卡 JSON 往返不丢
        s2 = Scene.from_dict(s.to_dict())
        self.assertEqual(s2.get("hero").animations["walk"]["frames"], [0, 1, 2, 3])

    def test_spritesheet_example_winnable_and_animates(self):
        sess = GameSession(EXAMPLES["spritesheet"]())
        hero = sess.scene.get("hero")
        first = hero.current_animation_frame()
        for _ in range(30):
            sess.step(1 / 60, frozenset({"right"}))
        self.assertNotEqual(hero.current_animation_frame(), first)  # 帧在轮播
        r = sess.run_script(10, lambda t: frozenset({"right"}))
        self.assertEqual(r["state"], "win")

    def test_html_export_has_animation_and_pause(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "g.html")
            export_html(EXAMPLES["spritesheet"](), out)
            html = open(out, encoding="utf-8").read()
        self.assertIn("current_animation", html)
        self.assertIn("paused", html)
        self.assertIn("hero_sheet", html)


class TestPauseAndSave(unittest.TestCase):
    def test_pause_freezes_world_and_resumes(self):
        sess = GameSession(EXAMPLES["platformer"]())
        for _ in range(30):
            sess.step(1 / 60, frozenset({"right"}))
        x, t = sess.scene.player().x, sess.time
        self.assertEqual(sess.step(1 / 60, frozenset({"p"})), ["paused"])
        self.assertTrue(sess.paused)
        for _ in range(60):                            # 暂停中按键/时间都不动
            sess.step(1 / 60, frozenset({"right"}))
        self.assertEqual(sess.scene.player().x, x)
        self.assertEqual(sess.time, t)
        ev = sess.step(1 / 60, frozenset({"escape"}))  # Esc 恢复并继续推进
        self.assertIn("resumed", ev)
        self.assertEqual(sess.state, "playing")
        self.assertGreater(sess.time, t)
        # 按住暂停键不连跳：连续两步都带 p 只暂停一次
        sess.step(1 / 60, frozenset())
        self.assertEqual(sess.step(1 / 60, frozenset({"p"})), ["paused"])
        self.assertEqual(sess.step(1 / 60, frozenset({"p"})), [])
        self.assertTrue(sess.paused)

    def test_snapshot_roundtrip_keeps_progress(self):
        sess = GameSession(EXAMPLES["spritesheet"]())
        for _ in range(90):                            # 向右吃到第一枚金币
            sess.step(1 / 60, frozenset({"right"}))
        self.assertGreater(sess.score, 0)
        coins_before = len(sess.scene.query(kind="coin"))
        data = sess.snapshot("测试档")
        sess2 = GameSession.from_snapshot(json.loads(json.dumps(data)))
        self.assertEqual(sess2.score, sess.score)
        self.assertEqual(sess2.lives, sess.lives)
        self.assertAlmostEqual(sess2.scene.player().x, sess.scene.player().x)
        self.assertEqual(len(sess2.scene.query(kind="coin")), coins_before)
        r = sess2.run_script(10, lambda t: frozenset({"right"}))
        self.assertEqual(r["state"], "win")            # 读档后能继续打通
        with self.assertRaises(ValueError):
            GameSession.from_snapshot({"format": "other"})

    def test_save_slots_crud_and_checksum(self):
        with tempfile.TemporaryDirectory() as d:
            slots = SaveSlots(os.path.join(d, "saves"), max_slots=3)
            self.assertFalse(slots.info(1)["exists"])
            sess = GameSession(EXAMPLES["platformer"]())
            sess.score = 70
            info = slots.save(1, sess, "第一章")
            self.assertTrue(info["exists"])
            self.assertEqual(info["score"], 70)
            self.assertEqual(info["label"], "第一章")
            slots.save(0, sess)                        # 自动存档槽
            self.assertTrue(os.path.exists(os.path.join(d, "saves", "autosave.json")))
            loaded = slots.load(1)
            self.assertEqual(loaded.score, 70)
            self.assertEqual(len(slots.list_slots()), 4)   # 0..3
            # 篡改存档 -> 校验和报错，不静默读坏档
            path = os.path.join(d, "saves", "slot_1.json")
            doc = json.load(open(path, encoding="utf-8"))
            doc["payload"]["score"] = 99999
            json.dump(doc, open(path, "w", encoding="utf-8"))
            self.assertTrue(slots.info(1)["corrupt"])
            with self.assertRaises(ValueError):
                slots.load(1)
            self.assertTrue(slots.delete(1))
            self.assertFalse(slots.delete(1))
            with self.assertRaises(ValueError):
                slots.save(9, sess)

    def test_rules_pause_checkpoint_animation(self):
        s = EXAMPLES["spritesheet"]()
        s.rules = [
            {"when": {"type": "score_at_least", "value": 10},
             "then": [{"type": "checkpoint"},
                      {"type": "play_animation", "target": "player",
                       "animation": "idle"}]}]
        sess = GameSession(s)
        spawn0 = sess._spawn
        for _ in range(200):
            sess.step(1 / 60, frozenset({"right"}))
            if "checkpoint" in sess.events:
                break
        self.assertIn("checkpoint", sess.events)
        self.assertNotEqual(sess._spawn, spawn0)       # 重生点已更新
        self.assertEqual(sess.scene.player().current_animation, "idle")

    def test_version(self):
        self.assertEqual(VERSION, "1.3.0")


if __name__ == "__main__":
    unittest.main()
