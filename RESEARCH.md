# 搜索记录（先搜后学，2026-12-22）

## 网页横评
- 2026 游戏引擎深度横评（Godot 4.3/Unity/Bevy/Unreal 5.5/Defold/Stride）：Godot 独立游戏新默认、
  独立 2D 渲染管线；Unreal 高保真 3D（Nanite/Lumen）；Bevy Rust ECS 代码驱动；LÖVE/GameMaker 2D 强。
- AI 时代引擎选型（Godot/Bevy/Unity/Unreal/COCOS）：Godot MIT 免费、完整编辑器+场景系统+导出；
  Unity 工具链最全但受公司政策影响；Cocos 国内 2D/小游戏生态。
- GameDevHub 2026 对比：Godot 小团队最稳、2D 最强；Bevy 年轻、版本破坏性变更多。
- Cocos2d-x vs Pygame、LÖVE vs Pygame：LÖVE 内置 Box2D 物理、单文件 .love 分发；
  Pygame 易学但无物理/编辑器；Cocos 性能与物理/粒子/骨骼动画强但学习曲线陡。

## GitHub 生态
- godotengine/godot 约 12.3 万星（2D/3D 统一编辑器、场景树）；bevyengine/bevy 约 5.1 万星（ECS）；
  raysan5/raylib 约 3.6 万星（极简 API、学源码）；GDevelop 约 3 万星（无代码事件）；
  Phaser/PixiJS 网页 2D；libGDX 跨平台。game-engine 标签 70+ 项目合计约 71.9 万星。

## 学了什么 → 落地
- Godot 场景/节点 + 编辑器内一键运行 → 实体列表 + 画布拖拽 + ▶ 运行
- Godot 文本场景利于版本管理 → 关卡 JSON
- LÖVE 单文件分发 → 导出独立游戏包 zip
- LÖVE/Box2D 物理是 2D 标配 → 重力+AABB 碰撞+巡逻/踩头规则
- Raylib 极简 API、示例驱动 → CLI simulate/examples，示例游戏开箱可玩
- GDevelop 事件/行为 → 实体 kind 行为（player/coin/enemy/goal/catcher）
- Bevy 数据导向 → 实体纯数据 dataclass，逻辑集中在 GameSession
- 不学：广告、会员、运行时收费、水印

## v1.1 逐家抽优点（2026-12-22 补搜）
- Godot：场景编辑/TileMap 地形绘制/Camera2D/GPU 粒子 → 瓦片地图+镜头跟随+粒子系统
- Unity：GameObject+组件组合、多端 → 实体 components 字段+query 查询
- Unreal：高保真 3D（Nanite/Lumen）→ 学不来全套，只做 3D 距离雾氛围近似，诚实标注
- Cocos：小游戏小包体、即点即玩 → 精灵 2MB 上限+单文件网页导出
- GameMaker：2D 像素/精灵编辑器 → 图片精灵导入+像素模式+字符串像素画
- Construct 3：事件表（条件→动作，如碰金币加分销毁）→ 零代码规则引擎 8×11
- Defold：极简小包（APK<5MB）→ 纯标准库零依赖、导出包只带引擎源码
- Phaser：浏览器即开即玩 → export-html 单文件网页游戏
- Bevy：ECS 数据导向 → 实体纯数据+按 kind/tag/component 查询
- O3DE：开源 AAA 3D → 同 Unreal，只借氛围思路，路线图 v1.3 模型/纹理
- 不学：订阅墙、版税、广告、水印

## v1.2 逐家抽优点（2026-12-22 补搜：场景树/信号/脚本/资源/导出）
搜了谁：Godot 官方文档（使用信号、Import process、导出/PCK）、GitHub godotengine/godot
生态（MIT、场景树架构）、Unity（Hierarchy/MonoBehaviour 生命周期 Awake/Start/Update）、
Defold 官方手册（init/update/final 生命周期、msg.post 消息、collection 层级）、
GDevelop（GitHub 4ian/GDevelop，MIT；对象+行为+事件、场景分层）。只学优点自写，未抄代码。
- Godot 场景树：一切皆节点、父子层级、get_node 路径、_ready 子先父后
  → 落地：Entity.parent_id 构成树，children/roots/walk/node_path/get_node("../x")/
  reparent 防环/remove_subtree/global_position，GUI 场景树 Treeview + CLI tree
- Godot 信号：signal 定义带参、connect/emit、防耦合、自定义信号
  → 落地：Signal 类（连接/断开/防重复/一次性/带参校验），节点内置信号
  （coin.collected(value)/goal.reached/player.hurt(lives) 等），声明式连接表
  Scene.connections 随关卡 JSON 存档、运行时自动接线到目标脚本函数
- Godot 节点脚本：attach script、_ready/_process 生命周期、$子节点引用
  → 落地：Python 脚本挂载（内嵌代码或 script_path 文件），ready/process/exit_tree
  钩子（认 _ready 等别名），脚本可用 node/scene/session/get_node/emit/log/math，
  SIGNALS 声明自定义信号，错误捕获不崩游戏；GUI 脚本编辑窗口 + CLI attach-script
- Godot 资源导入：.import 元数据、MD5 变更自动重导入、FileSystem 登记
  → 落地：资源登记表（类型识别 图片/音频/JSON/脚本/文本、sha256、尺寸/时长/JSON 键
  元数据）、import-resource CLI、缺失/变更检查 check_resources、GUI 资源清单
- Godot 导出：export preset + PCK/ZIP 资源包、导出后校验
  → 落地：导出包带 manifest.json（每文件大小+sha256、资源清单、连接表、missing 列表），
  脚本抽 scripts/、外部资源进 resources/，export-dir 目录导出，verify-package
  校验（篡改/缺失必报），export 命令导出后自动校验
- Unity：Hierarchy 层级面板、脚本即组件、Awake/Start/Update 分阶段
  → 借鉴层级面板与生命周期分工（本版 ready/process/exit_tree 三段，未做 Awake/Start 分离）
- Defold：init/update/final + 消息传递解耦、collection 嵌套
  → 借鉴生命周期命名对照与「消息解耦」思想（本版用信号实现，未做异步消息队列）
- GDevelop：对象行为挂载、事件表、场景分层
  → 已有零代码规则与之对应；本版脚本挂载补「行为」一侧，未做行为市场/扩展系统
- 没做（诚实）：父级变换不进物理/渲染（仅 global_position 平移合成，旋转/缩放无）、
  脚本非沙箱（exec 本进程，受限 builtins 只是防误用，真隔离需子进程）、
  无场景嵌套实例化（PackedScene 式）、无信号编辑器拖线、无资源热重载/自动重导入、
  无多平台 export preset（只有 zip/目录/HTML 三种）、无异步消息队列
- 不学：订阅墙、版税、广告、水印、运行时收费

## v1.3 逐家抽优点（2026-12-23 中午轮补搜：autotile/图集动画/存档槽/暂停）
搜了谁（网络官网/评测/社区 + GitHub）：Godot（4.5 于 2025-09-15 发布，GitHub
godotengine/godot changelog、官方文档 Pausing games and process mode、TileMapLayer
Terrains/autotile 指南、AnimatedSprite2D/SpriteFrames 图集切分教程）、GDevelop
（官方 wiki 全部功能表、Save State 系统文档、5.6 系列更新、Piskel 图集切帧）、
Construct 3（官网 r421/r425/r426/r452/r466 更新日志：tilemap patch brush、图集导入器、
云存档）、Defold（官网 2025 年回顾、1.11.2/1.12.3/1.12.4 发布说明：atlas 动画帧列表、
编辑器自动保存）、Phaser（官网 Phaser 4 迁移/对比文章：新渲染器、统一滤镜、GPU 精灵/
瓦片层）、RPG Maker MZ（官网功能页：自动存档槽；社区 QuickSaveSlot/Ultimate Save
System/Pause System 插件：快速存读、槽位管理、暂停菜单）。只学优点自写，未抄代码。
- Godot TileMapLayer Terrains：按 peering bits 四邻自动选边/角/内部块，改一格邻居
  自动重拼；4.5 瓦片物理合并成大碰撞形状（chunk）→ 落地：legend "autotile": 组名 +
  四邻掩码 16 变体 + variants 外观覆盖（语义别名 top/center/…），set_tile 后派生重算；
  实心瓦片横向合并成大碰撞体（瓦片大冒险 128 个 autotile 瓦片、合并碰撞体 10 个）
- Godot AnimatedSprite2D/SpriteFrames：图集按网格切帧、命名动画（walk/idle）、
  FPS+循环、play(name) 切换 → 落地：slice_spritesheet（margin/spacing）、
  import_spritesheet 登记帧表与动画、define/play/stop_animation、非循环播完发
  animation_finished 信号，GUI 按帧裁剪、网页导出 drawImage 源矩形切帧
- Godot 暂停：get_tree().paused 冻结世界、process mode 让菜单仍响应、Esc 切换
  → 落地：GameSession 状态机 playing/paused/win/lose，pause/resume/toggle_pause，
  P/Esc 边沿触发，暂停时物理/脚本/粒子/动画全冻结，GUI 半透明暂停遮罩、网页版同步
- GDevelop Save State：整局状态（对象/变量/场景）序列化、多槽/检查点、排除 UI
  → 落地：snapshot/from_snapshot 整局快照（场景实体/分数/生命/时间/检查点/规则进度/
  镜头），已吃金币不复活（存档不带 tilemap 防重新展开）
- RPG Maker MZ：自动存档独立槽 + 手动多槽、槽位显示进度信息、快速存读、暂停菜单
  → 落地：SaveSlots 0 号自动存档 + 1-8 手动槽，槽信息（关卡/分数/生命/时间/存档时刻）、
  sha256 校验和防坏档、原子写入，GUI 存档槽窗口，CLI save-game/load-game/slots
- Construct 3：tilemap brush/patch brush 运行时改瓦片自动拼接、图集导入按行列生成动画、
  存档槽（本地/云）→ 借鉴运行时改瓦片即重拼（set_tile 派生计算）与图集行列切分；
  云存档不做（无服务器、本地优先）
- Defold：atlas 动画用帧索引列表（1.12.3 起 frames 列表替代 start/end）、编辑器失焦
  自动保存 → 借鉴动画 frames 索引列表设计；编辑器自动保存未做（怕覆盖用户关卡）
- Phaser 4：GPU 精灵层/瓦片层单 draw call、统一滤镜 → 学不来 GPU 管线，只借
  「瓦片批量处理」思路做合并碰撞体，诚实标注；滤镜/光照未做
- 没做（诚实）：autotile 只有四邻 16 变体（无八邻 47 变体/地形权重）、图集无骨骼动画/
  无逐帧时长（统一 fps）、存档不存脚本内部变量（读档脚本顶层重新装载、ready 不重跑）、
  无云存档/多关卡流程、父级变换仍不进物理/渲染、信号无拖线、脚本非沙箱无热重载
- 不学：订阅墙、版税、广告、水印、运行时收费
