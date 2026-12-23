# 小狗游戏引擎 puppy-engine

2D 游戏引擎 + 场景编辑器 + 3D 基础演示，纯 Python 标准库，无广告、无会员、无水印。

> 实话：这不是 Godot 全功能克隆。Godot 是上千人做了十几年的引擎；小狗引擎 v1 把最常用的
> 2D 创作闭环做真：摆场景 → 一键运行 → 物理碰撞得分 → 导出独立游戏包，每天加强补齐。

## 功能（v1.3.0 新增，autotile / 图集动画 / 存档槽 / 暂停）

- **瓦片 autotile 自动拼接**：图例里写 `"autotile": "grass"`，按四邻连接自动选
  16 种变体（边/角/内部/走廊），`variants` 按变体名或语义别名（top/center/…）
  覆盖每种拼法的颜色/文字；改一格邻居自动重拼，CLI `autotile` 看拼接结果
- **瓦片合并碰撞体**：实心瓦片横向合并成大矩形跑物理（瓦片只负责绘制），
  大地图碰撞体大减（瓦片大冒险：140 个瓦片实体 → 10 个碰撞体）
- **精灵图集切分动画**：图集按帧宽高网格切分（margin/spacing），命名动画
  walk/idle（帧索引列表 + fps + 循环），`play_animation` 切换，非循环播完发
  `animation_finished` 信号；编辑器按帧裁剪、网页导出同步切帧，
  CLI `spritesheet`/`animations`
- **存档/读档槽**：整局快照（位置/分数/生命/检查点/规则进度，已吃金币不复活），
  0 号自动存档 + 1-8 手动槽，校验和防坏档；编辑器「💾 存档槽」窗口，
  CLI `save-game`/`load-game`/`slots`
- **暂停/状态机**：游戏中按 P/Esc 暂停（世界冻结、菜单响应），再按继续；
  零代码规则新动作 pause/checkpoint（检查点）/play_animation（播动画）
- 示例「图集动画实验室」：4 帧走路动画 + autotile 草地，
  `python puppy_engine.py simulate spritesheet --seconds 10`

## 功能（v1.2.0 新增，Godot 式三件套）

- **场景树**：节点父子层级、增删子树、改挂防环、路径查找（`/world/hero`、`../hud`）、
  遍历与序列化进关卡 JSON；编辑器「🌳 场景树」树形展示（双击选中），CLI `tree`
- **信号系统**：定义带参/连接/断开/发射、防重复、一次性连接；金币 `collected(value)`、
  终点 `reached`、玩家 `hurt(lives)` 等内置信号玩法中真发射；声明式连接表随关卡存档，
  运行时自动接到目标节点脚本函数（如金币信号 → HUD 计数），CLI `signals`
- **节点脚本挂载**：给节点挂 Python 脚本（内嵌代码或 `script_path` 文件），
  `ready()`（子先父后）/`process(delta)`/`exit_tree()` 钩子，脚本里可用
  `node/scene/session/get_node/emit/log/math`；编辑器「⚡ 信号/脚本」可编辑挂载，
  CLI `attach-script`。⚠️ 安全边界：脚本用 exec 在本进程运行、**不是沙箱**
  （受限 builtins 只是防误用），只运行自己信任的脚本/游戏包
- **资源导入管理**：登记表 + 类型识别（图片/音频/JSON/脚本/文本）+ sha256 哈希 +
  元数据（图片尺寸/音频时长/JSON 键），内嵌（≤256KB）或外部文件，缺失/变更检查；
  CLI `import-resource`/`resources`，编辑器「🗂 资源清单」
- **导出包增强**：zip/目录导出带 `manifest.json` 清单（每文件大小+sha256、资源清单、
  信号连接表、缺失列表），脚本抽 `scripts/`、外部资源进 `resources/`；
  `verify-package` 校验完整性（篡改/缺失必报），`export` 导出后自动校验
- 示例「信号实验室」：World 层级 + 金币信号驱动 HUD 计数 + 浮动金币脚本，
  `python puppy_engine.py simulate signals --seconds 6` 无头真跑

## 功能（v1.1.0 新增）

- **图片精灵**：导入 PNG/GIF/PPM（解析尺寸、base64 内嵌关卡不丢图），贴到选中实体
- **瓦片地图**：字符行画关卡（`#`草地 `C`金币 `E`小怪 `G`终点），图例定义每种瓦片
- **零代码事件规则**：当…就…——当分数≥30 就生命+1；当玩家碰到箱子 就销毁它、加20分
  （8 条件 × 11 动作，`rules` 命令读成人话）
- **镜头跟随 + 粒子**：世界比屏幕宽时镜头平滑滚动；吃金币/踩怪/通关粒子爆发
- **像素模式**：坐标吸附网格 + 字符串像素画（示例里的像素小狗）
- **导出网页游戏**：单文件 HTML，双击浏览器就能玩
- 示例「瓦片大冒险」：1920 宽世界 + 镜头 + 规则 + 像素，一键试玩

## 功能（v1.0.0）

- **2D 场景编辑**：添加平台/金币/小怪/终点/形状/文字/玩家，画布拖动摆放，实体列表，
  属性编辑（位置/大小/颜色/文字），深/浅色界面
- **物理**：重力、AABB 碰撞（分轴解算）、落地检测、跳跃、巡逻敌人、踩头消灭、受伤重生
- **玩法规则**：吃金币得分、到达终点通关、生命值、掉落扣命；接物模式（生成掉落物/接住得分/漏接扣命）
- **输入**：方向键/WASD 移动，空格跳跃；鼠标拖拽编辑
- **动画帧**：实体 frames 轮播（颜色闪烁/文字切换，如金币闪光、小狗走路）
- **音效合成**：纯标准库合成 WAV（跳/金币/受伤/踩怪/通关/接住），游戏中自动播放，
  也可 `sound` 命令导出
- **关卡 JSON**：保存/打开，格式校验，示例关卡在 `examples/`
- **一键运行**：编辑器里点「▶ 运行游戏」立即试玩，分数/生命状态栏
- **示例游戏**：小狗大冒险（跳跃闯关）、接苹果（接物），都可直接玩
- **导出独立游戏包**：zip 含关卡 + 引擎源码，解压后 `python puppy_engine.py play level.json`
- **3D 基础**：软件渲染立方体场景（透视投影、面明暗、画家算法排序），
  第一人称移动（WASD + Q/E 转向，空格/Shift 升降）
- **CLI**：`examples / new / validate / simulate / export / export-dir / verify-package /
  tree / signals / resources / import-resource / attach-script / export-html / rules /
  sprite / sprite-info / autotile / spritesheet / animations / save-game / load-game /
  slots / delete-slot / sound / 3d-info / play / gui / version`，
  `simulate` 无头模拟一局并输出分数/事件（自动测试友好）

## 快速开始

```bash
python puppy_engine.py            # 打开编辑器
python puppy_engine.py play catch # 直接玩接苹果
python puppy_engine.py simulate signals --seconds 6   # 信号实验室无头真跑
python puppy_engine.py tree signals                  # 看场景树
python puppy_engine.py export signals my-game.zip    # 导出+自动校验
python puppy_engine.py verify-package my-game.zip
python -m unittest discover -s tests -v
```

需要 Python 3.10+（自带 tkinter），无第三方依赖。

## 短板与路线图

- 精灵图集已切分（v1.3），但无骨骼动画/逐帧时长；autotile 只有四邻 16 变体
  （无八邻 47 变体）；规则无可视化编辑器（JSON 写）
- 场景树父级变换不进物理/渲染（仅 global_position 平移合成，无旋转/缩放继承）；
  无场景嵌套实例化（PackedScene 式）；信号无编辑器拖线连接（JSON/代码写）
- 节点脚本不是沙箱（exec 本进程，真隔离需子进程，未做）；无脚本热重载/断点调试
- 资源无热重载/自动重导入（哈希变更只报告）；导出无多平台 preset（zip/目录/HTML）
- 3D 只有立方体软件渲染+距离雾，无模型/纹理（v1.3）
- 存档槽已有（v1.3），但无多关卡流程/云存档，存档不存脚本内部变量；
  安卓导出（v2.0）；网页版是基础物理子集（图集动画/暂停已同步，规则/信号未同步）
- 物理是 AABB 简化版，无旋转/摩擦/关节；性能不及 GPU 引擎，大场景会慢
