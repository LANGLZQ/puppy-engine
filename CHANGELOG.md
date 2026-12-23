# 更新日志

## v1.3.0（2026-12-23 中午轮）
- 逐家抽优点加强（见 RESEARCH.md）：Godot Terrain autotile/图集动画/暂停、
  GDevelop Save State、RPG Maker 存档槽、Construct 瓦片笔刷/图集导入、
  Defold atlas 帧列表、Phaser 瓦片批量思路
- 瓦片 autotile 自动拼接：legend "autotile": 组名，四邻掩码（N/E/S/W）16 变体，
  variants 按变体名或语义别名（top/center/top_left…）覆盖颜色/文字/形状/图片；
  set_tile 改一格邻居自动重拼（派生计算不存过期拼接）；CLI `autotile`
- 瓦片合并碰撞体：实心瓦片横向合并成大矩形跑物理（Godot 4.5 chunk 思路），
  瓦片实体只绘制（visible 标记）；瓦片大冒险合并碰撞体 10 个（瓦片实体 140 个）
- 精灵图集切分动画：slice_spritesheet 网格切帧（margin/spacing）、
  import_spritesheet 登记帧表+命名动画、实体 define/play/stop_animation
  （fps/循环、非循环播完发 animation_finished 信号）、当前帧源矩形；
  GUI 按帧裁剪绘制、网页导出 drawImage 切帧+P/Esc 暂停；CLI `spritesheet`/`animations`
- 存档/读档槽：整局快照 snapshot/from_snapshot（实体位置速度/分数/生命/时间/
  检查点/规则进度/镜头，已吃金币不复活）；SaveSlots 0 号自动存档+1-8 手动槽，
  sha256 校验和、原子写入、槽信息列表；GUI 存档槽窗口，CLI
  `save-game`/`load-game`/`slots`/`delete-slot`
- 暂停菜单/游戏状态机：playing/paused/win/lose，P/Esc 边沿触发暂停/恢复，
  暂停冻结物理/脚本/粒子/动画；GUI 半透明暂停遮罩+工具栏暂停按钮
- 零代码规则新动作：pause（暂停）、checkpoint（设检查点重生点）、
  play_animation（播放图集动画，图集登记未挂载的现挂现播）
- 新示例「图集动画实验室」（examples/spritesheet.json）：PPM 图集 4 帧走路动画
  + autotile 草地；瓦片大冒险示例加 autotile 变体外观
- 测试 38 → 51 个

## v1.2.0（2026-12-22）
- 逐家抽优点加强（见 RESEARCH.md）：Godot 场景树/信号/节点脚本/资源导入/导出校验
  为主，兼顾 Unity 层级与生命周期、Defold init/update/final+消息、GDevelop 行为挂载
- 场景树：节点父子层级（parent_id）、增删子树、改挂防环、路径查找
  （/world/hero、../hud）、前序遍历、global_position，随关卡 JSON 序列化；
  v1.1 旧关卡可直接加载；GUI 场景树窗口（Treeview 双击选中）+ CLI `tree`
- 信号系统：定义带参/连接/断开/发射、防重复、一次性连接；节点内置信号
  （collected/reached/hurt/died/score_changed…）玩法中真发射；声明式连接表
  随关卡存档、运行时自动接线到目标节点脚本函数；CLI `signals`
- 节点脚本挂载：Python 脚本（内嵌代码或 script_path 文件），ready（子先父后）/
  process(delta)/exit_tree 钩子，脚本可用 node/scene/session/get_node/emit/log；
  错误捕获记入 script_errors 不崩游戏；GUI 脚本编辑窗口 + CLI `attach-script`。
  安全边界：exec 本进程运行、**不是沙箱**，只运行信任的脚本
- 资源导入管理：登记表 + 类型识别（图片/音频/JSON/脚本/文本）+ sha256 +
  元数据（尺寸/时长/JSON 键/语法检查）、内嵌或外部文件、缺失/变更检查；
  CLI `resources`/`import-resource` + GUI 资源清单窗口
- 导出包增强：manifest.json 清单（每文件大小+sha256、资源/连接/missing），
  脚本抽 scripts/、外部资源进 resources/；`export-dir` 目录导出、
  `verify-package` 校验（篡改/缺失必报），`export` 导出后自动校验
- 新示例「信号实验室」（examples/signals.json）：World 层级 + 金币信号→HUD
  计数脚本 + 浮动金币 process 钩子，无头 simulate 真跑通关；示例脚本文件
  examples/scripts/coin_bob.py
- UI：双行工具栏，新增场景树/信号脚本/资源清单入口与信号示例按钮
- 测试 25 → 38 个

## v1.1.0（2026-12-22）
- 逐家抽优点加强（见 RESEARCH.md）：Godot 瓦片/镜头/粒子、Unity 组件组合、
  Unreal/O3DE 3D 距离雾、GameMaker 精灵+像素、Cocos/Defold 小包体、
  Construct 零代码事件、Phaser 网页导出、Bevy ECS 查询
- 图片精灵导入：PNG/GIF/PPM 解析尺寸、base64 内嵌关卡、贴到实体/新建精灵
- 瓦片地图：字符行 + 图例展开实体（金币/终点/小怪瓦片可玩）、set_tile 画笔
- 零代码事件规则：当…就…（8 种条件 × 11 种动作），规则可读成人话，格式校验
- 镜头跟随：宽世界滚动、死区+平滑+边界钳制；粒子系统（吃金币/踩怪/通关爆发）
- 像素模式：坐标吸附网格 + 字符串像素画精灵
- 导出单文件网页游戏 HTML（双击浏览器玩，含瓦片/镜头/精灵）
- 新示例「瓦片大冒险」：1920 宽世界，自动模拟 7.28 秒通关、镜头滚到最右
- CLI 新增 export-html / rules / sprite / sprite-info；测试 15 → 25 个

## v1.0.0（2026-12-22）
- 首版：2D 场景编辑器（实体添加/拖动/属性/深浅色）+ 一键运行
- 物理：重力、AABB 分轴碰撞、跳跃、巡逻、踩头、受伤重生、通关/生命规则
- 接物模式：掉落物生成、接住得分、漏接扣命
- 动画帧轮播、标准库合成音效 WAV、关卡 JSON 存取与校验
- 示例游戏：小狗大冒险（跳跃闯关）、接苹果
- 导出独立游戏包 zip（关卡+引擎源码）
- 3D 基础：软件渲染立方体、透视投影、面明暗、第一人称移动
- CLI：examples/new/validate/simulate/export/sound/3d-info/play/gui
