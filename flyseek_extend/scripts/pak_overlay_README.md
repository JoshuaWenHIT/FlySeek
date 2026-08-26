# FlySeek 人形资产 Pak Overlay 操作手册 v2.7

> **本文档是一份独立可执行的操作手册**，可直接交付给 UE 引擎工程师按部就班完成。  
> **预期产出**：1 个名为 `flyseek_humans_001_P.pak` 的文件（80-200 MB），可被 AirVLN 仿真器加载使用。  
> **预期工时**：首次操作 **5-7 工作时**（含调试），熟练后约 3 小时。

> 🌐 **中文版 UE 用户重要提示**：本文档所有菜单/字段名以 UE 英文界面为准。若你装的是中文 UE 4.27，**强烈建议第一步先把 UI 切到英文**，全文都不用再对照翻译：
>
> **编辑** → **编辑器偏好设置**（Editor Preferences） → 左侧搜 `language` → **常规 / 区域和语言** → **编辑器语言** 选 **English** → 重启 UE 编辑器。
>
> 不切也可以——§10.1、§10.2 等关键处提供了中文对照。

---

## 📋 目录

1. [任务速览](#-1-任务速览)
2. [必读：3 个最常见的踩坑点](#-2-必读3-个最常见的踩坑点)
3. [工具与账号准备](#3-工具与账号准备)
4. [安装 Unreal Engine 4.27.2](#4-安装-unreal-engine-4272)
5. [安装 Linux 交叉编译工具链](#5-安装-linux-交叉编译工具链)
6. [新建 UE 项目](#6-新建-ue-项目)
7. [注册 Mixamo + 下载资产](#7-注册-mixamo--下载资产)
8. [UE 编辑：导入角色与动画](#8-ue-编辑导入角色与动画)
9. [UE 编辑：动画蓝图 + 角色蓝图](#9-ue-编辑动画蓝图--角色蓝图)
10. [Cook + Pak 打包](#10-cook--pak-打包)
11. [交付物清单与签收](#11-交付物清单与签收)
12. [Linux 端部署 + 冒烟测试（FlySeek 项目方）](#12-linux-端部署--冒烟测试flyseek-项目方)
13. [附录 A · 常见问题排查](#附录-a--常见问题排查)
14. [附录 B · 术语速查](#附录-b--术语速查)

---

## 🎯 1. 任务速览

### 1.1 你要做什么

给一个**已经打包好**的 Linux 仿真器（AirVLN）**追加** 15 个 3D 人形角色，让上游 Python 代码可以通过 API 在仿真场景里随机生成这些人物。

```
                                                  你做的事在这里
                                                  ↓↓↓↓↓↓↓↓↓
[Mixamo 网站]  →  [UE4.27 Editor]  →  [Cook]  →  [UnrealPak.exe]  →  flyseek_humans_001_P.pak
                                                                              │
                                                                              ▼
                                                       拷贝到 Linux 服务器的 ~mods/ 目录
                                                                              │
                                                                              ▼
                                                          AirVLN 仿真器启动时自动 mount，
                                                          15 个新角色可在仿真里使用
```

### 1.2 你**不需要**做的事

| ❌ 不需要 | 说明 |
|---|---|
| 写代码 | 全流程图形化操作 |
| 装 Visual Studio | 我们用 Blueprint 不用 C++ |
| 克隆 AirSim 源码 | 不需要 AirSim 插件 |
| 修改 AirVLN 二进制 | 我们只**追加** pak，不改原文件 |
| 设计场景或地图 | 只打资产，不打场景 |

### 1.3 关键交付契约（出错最常见的 5 项）

| 关键项 | 必须值 | 一旦错了 |
|---|---|---|
| **UE 版本** | 4.27.2（精确） | pak 无法加载，整个工作作废 |
| **UE 项目名称** | 任意（推荐 `FlySeek`） | §10.3 打包脚本会按 `-ProjectRoot` 末段自动识别项目名 |
| **资产命名空间** | `Content/FlySeek/` | 与 AirVLN 内部资产冲突 |
| **Mixamo 动画的 "In Place"** | ✅ **必勾** | 仿真里角色会"原地踏步式滑行"，重做 |
| **UE 导入动画时 "Import Mesh"** | ❌ **必不勾**（新版 Mixamo 必看） | Animations 文件夹被 X Bot 模型污染 |
| **`BP_FlySeekHumanBase` 的 "Auto Possess AI"** | **Disabled** | 仿真里角色会自动乱跑 |

---

## ⚠️ 2. 必读：3 个最常见的踩坑点

> 这 3 个坑会让你白白浪费 4 小时调试，**正式开干前请通读**。

### Pitfall 1：Mixamo 动画一定要勾 "In Place"

下载 `Walking` 动画时（**新版 Mixamo UI，2024 年后**）：

```
Format:               FBX Binary (.fbx)   ✅   ← 旧"FBX for Unreal"已并入此项
Frames per Second:    30                  ✅
Keyframe Reduction:   none                ✅
─────────────────────────────────────────
In Place:             ⭐ 必须勾选 ⭐      ← 弹窗底部小复选框，可能要拉滚动条找
```

> 💡 新版 Mixamo 已**移除 "Skin: Without Skin" 选项**。下载的 fbx 会自动附带一个 X Bot 默认模型，我们会在 §8.4 UE 导入阶段通过**取消勾选 "Import Mesh"** 来过滤掉它，只保留动画数据。

**为什么 In Place 关键**：我们的 Python 代码通过 `simSetObjectPose(x, y, z)` **逐帧瞬移**角色位置。如果动画自带"向前移动"（即 In Place=否），角色会先"走"出去，然后被瞬移回来，画面里看着像帕金森。

**如何识别已经踩坑**：在 UE 里打开动画预览，如果角色在世界坐标系里**向前移动**了，就是没勾 In Place。

### Pitfall 2：项目名 vs Pak Mount Point 必须分开管理

UE 项目名可以任意（推荐 `FlySeek`，路径如 `F:\UE4\FlySeek`），但**最终 pak 的内部挂载路径**必须指向 `AirVLN`（因为 AirVLN binary 是 `AirVLN` 项目编译的）。

这件事在 §10 打包阶段通过 UnrealPak 命令行参数控制。在编辑阶段就按你自己取的项目名工作即可（脚本自动识别），**不要为了"对齐 AirVLN"而把项目命名为 AirVLN**（会和 AirVLN 自带资产冲突）。

### Pitfall 3：UE 项目创建不勾 Starter Content

第 §6 步创建项目时，**不要**勾 "With Starter Content"。如果勾了，会有 200MB 的官方默认资产被引入项目，一不小心被引用就会被打进我们的 pak，pak 体积膨胀到 1GB 以上。

如果发现自己已经勾了：删除整个项目重新建。

---

## 3. 工具与账号准备

### 3.1 推荐操作系统

> **强烈推荐 Windows 10/11**。Linux 上 UE4.27 必须从源码编译（~6 小时 + 60 GB），坑非常多；macOS 不支持 Linux 交叉编译。

| 配置 | 推荐值 |
|---|---|
| 操作系统 | Windows 10 或 11，64-bit |
| CPU | 4 核以上 |
| 内存 | 16 GB+（cook 阶段可能吃满） |
| GPU | NVIDIA 任意（仅用于编辑器视口预览） |
| 磁盘 | **至少 80 GB 可用**（UE 30G + 项目 + cooked 输出） |

### 3.2 账号清单

提前注册好，避免操作中被打断：

| 账号 | 用途 | 注册链接 |
|---|---|---|
| Epic Games | 下载 UE4.27.2 | https://www.epicgames.com/account/personal |
| Adobe ID | 登录 Mixamo 下载角色和动画 | https://www.adobe.com/cn/account.html |

> 💡 这两个账号都可以**直接用 Google 账号 / 邮箱**一键注册，全程免费。

### 3.3 磁盘空间检查

确保你打算放项目的非 C 盘（推荐 `F:\` 或 `D:\`）至少 **80 GB** 可用：

```cmd
:: 在命令提示符运行（盘符按实际改）
fsutil volume diskfree F:
```

---

## 4. 安装 Unreal Engine 4.27.2

### 4.1 途径 A：通过 Epic Games Launcher（**推荐**，最简单）

#### 步骤

1. **下载 Epic Games Launcher**：https://store.epicgames.com/zh-CN/download → 安装并启动
2. **登录** Epic 账号
3. 左侧栏选 **"Unreal Engine"**
4. 顶部切到 **"Library"（库）** Tab
5. 在 "Engine Versions" 区域右上角点 **"+"**
6. 出现一个**版本下拉框**，默认显示最新的 5.x。**点下拉箭头**，往下翻
7. 选择 **`4.27.2`**
8. 选择安装目录（默认是 `C:\Program Files\Epic Games\UE_4.27`，建议改到非 C 盘如 `F:\Epic\UE_4.27`）
9. 点 **Install**，等待 20-40 分钟（取决于网速）

#### 验证安装

启动 UE4.27.2 编辑器：Launcher → Library → 4.27.2 → **Launch**。

✅ **成功标志**：出现 "Unreal Project Browser" 项目选择窗口，标题栏显示 "Unreal Editor 4.27"。

### 4.2 途径 B：如果下拉框找不到 4.27.2

Epic 偶尔会从默认列表隐藏老版本。两个备用方案：

**方案 B1**：Launcher 左下角 **Settings** → 滚到底部 → 勾选 **"Show older versions"** → 返回 Library 重试

**方案 B2**：浏览器粘贴这个 URL（会唤起 Launcher）：
```
com.epicgames.launcher://store/p/unreal-engine?version=4.27.2
```

### 4.3 途径 C：GitHub 源码编译（**最后兜底**，不推荐）

仅当 A、B 都失败时考虑：

1. 注册 Epic Developer：https://www.epicgames.com/account/connections
2. 关联 GitHub 账号 → Epic 会自动邀请加入 `EpicGames` 私有组织（1 个工作日生效）
3. `git clone https://github.com/EpicGames/UnrealEngine && git checkout 4.27`
4. Windows: 运行 `Setup.bat` + `GenerateProjectFiles.bat` + Visual Studio 编译（~2 小时）

---

## 5. 安装 Linux 交叉编译工具链

> 这一步**必装**。少了这个，UE 没法 cook 出 Linux 平台的资产。

### 5.1 下载

URL：https://cdn.unrealengine.com/CrossToolchain_Linux/v19_clang-11.0.1-centos7.exe

- 大小：约 1 GB
- 这是一个 **.exe 自解压安装包**

> ⚠️ 必须用 **v19 clang-11**，不能用更新版本（v20+ 与 UE4.27 不兼容）

### 5.2 安装

1. 双击下载的 `.exe`
2. **默认安装路径** `C:\UnrealToolchains\v19_clang-11.0.1-centos7\`（**保持默认**，UE 自动找）
3. 一路 Next
4. 安装完成后**重启 UE4.27 编辑器**（如果已经打开）

### 5.3 验证

打开 UE4.27 编辑器（先建项目，或先做 §6 再回来验证），菜单：

**Edit → Project Settings → Platforms → Linux**

应该显示：
```
✅ Linux SDK is set up correctly
   Cross-compile toolchain: v19_clang-11.0.1-centos7
```

如果显示红色 "SDK not found"：检查工具链目录是否在 `C:\UnrealToolchains\`，重启 UE 编辑器再看。

---

## 6. 新建 UE 项目

### 6.1 启动项目浏览器

启动 UE4.27.2 → "Unreal Project Browser" 窗口出现：

1. 顶部切到 **"New Project"** Tab
2. 左侧分类选 **"Games"**
3. 模板选 **"Blank"**（**不要**选 ThirdPerson / FirstPerson）
4. 点击右下角 **"Next"**

### 6.2 项目设置面板（5 个关键选项）

下一个面板有 5 个选项，**严格按下表选**：

```
┌─ Project Setup ──────────────────────────────────────────┐
│                                                          │
│   ●  Blueprint        ○  C++                            │  ← (1) 选 Blueprint
│                                                          │
│   QUALITY PRESET:                                        │
│   ●  Maximum Quality                                     │  ← (2) 选 Maximum
│   ○  Scalable 3D or 2D                                  │
│                                                          │
│   STARTER CONTENT:                                       │
│   ○  With Starter Content                                │
│   ●  No Starter Content                                  │  ← (3) ⭐ 必须 No
│                                                          │
│   RAYTRACING:                                            │
│   ○  Raytracing Enabled                                  │
│   ●  Raytracing Disabled                                 │  ← (4) 选 Disabled
│                                                          │
│   TARGET HARDWARE:                                       │
│   ●  Desktop / Console                                   │  ← (5) 选 Desktop
│   ○  Mobile / Tablet                                     │
│                                                          │
│   📁 Folder:        F:\UE4\                              │
│   📝 Project Name:  FlySeek                              │  ← 推荐这个名字
│                                                          │
│                                       [Create Project]   │
└──────────────────────────────────────────────────────────┘
```

| # | 选项 | 必须值 | 理由 |
|---|---|---|---|
| 1 | Blueprint vs C++ | **Blueprint** | 不需要 Visual Studio，节省 10GB |
| 2 | Quality Preset | **Maximum Quality** | 编辑器看角色细节更清晰 |
| 3 | Starter Content | **No Starter Content** ⭐ | 防止 200MB 默认资产污染 pak（Pitfall 3） |
| 4 | Raytracing | **Disabled** | AirVLN 不支持光追 |
| 5 | Target Hardware | **Desktop / Console** | AirVLN 是桌面端 |
| - | Folder | **`F:\UE4\`**（或任何非 C 盘） | 避开中文路径与空格 |
| - | Project Name | **`FlySeek`** | 推荐这个；打包脚本会自动按目录名识别 |

> 💡 项目最终路径示例：`F:\UE4\FlySeek`（Folder + Project Name 拼成）

点 **Create Project**，等待约 30 秒。

### 6.3 验证项目创建成功

UE 编辑器打开后，左下角 **Content Browser** 应该显示：

```
Content/
   (空的，没有 StarterContent 文件夹)
```

✅ **成功标志**：只有一个空 Content 文件夹。

❌ **如果看到 StarterContent 文件夹**：说明 §6.2 第 (3) 项勾错了。关闭 UE → 删除 `F:\UE4\FlySeek` 整个文件夹 → 重新建项目。

---

## 7. 注册 Mixamo + 下载资产

### 7.1 登录 Mixamo

1. 浏览器打开 https://www.mixamo.com
2. 点右上角 **"Sign in"** → 用 Adobe ID 登录

### 7.2 下载 15 个角色（**每个约 5-15 分钟**）

进入 **Characters** Tab，按下表逐个搜索并下载：

| # | Mixamo 搜索名 | 主色调 | 性别 | 备注 |
|---|---|---|---|---|
| 01 | `Erika Archer` | 紫色紧身装 | 女 | |
| 02 | `Michelle` | 白衬衫 + 蓝牛仔 | 女 | |
| 03 | `Sophie` | 红外套 | 女 | |
| 04 | `Kachujin` | 蓝铠甲 | 男 | |
| 05 | `Vanguard By T. Choonyung` | 灰机甲 | 男 | |
| 06 | `Ely Bynx` | 黑色帽衫 | 男 | |
| 07 | `Carl` | 棕外套 | 男 | |
| 08 | `Mutant` | 绿色异形 | 异形 | 用作抗外观干扰对照 |
| 09 | `Mremireh O. Desbiens` | 红 polo 衫 | 男 | |
| 10 | `Pumpkinhulk L Shape` | 橙色 | 异形 | |
| 11 | `Adam` | 商务西装 | 男 | |
| 12 | `Big Vegas` | 白T + 牛仔 | 男 | |
| 13 | `Castle Guard 01` | 中世纪卫兵 | 男 | |
| 14 | `Lewis` | 黑风衣 | 男 | |
| 15 | `Ortiz` | 警察制服 | 男 | |

#### 每个角色的下载步骤

1. 在 Mixamo 搜索框输入角色名
2. 选中角色（左侧角色立刻显示 T-pose 预览）
3. 右侧点 **"Download"**
4. 弹窗设置（**新版 Mixamo UI，2024 年后简化版**）：

```
Format:                 FBX Binary (.fbx)     ← 选这个；旧文档里写的 "FBX for Unreal" 现已合并到这里
Pose:                   T-pose                ← 默认就是
Frames per Second:      30                    ← 选 30
Keyframe Reduction:     none                  ← 选 none
```

> 💡 **"Skin" 选项已被新版 Mixamo 移除**。新版角色**默认自带 Skin**（带模型），不需要单独勾选。如果你的弹窗看到上面 4 个就够了。

5. 点 **Download**
6. **保存路径**：`F:\UE4\Mixamo\Char_01_ErikaArcher\base.fbx`（命名规范要严格，§8 会按这个找文件；放哪个盘都行，只要后续 §8 拖入 UE 时找得到）

✅ **成功标志**：本地有 15 个文件夹 `Char_01_*` ... `Char_15_*`，每个里头有 `base.fbx`（一般 10-30 MB）。

### 7.3 下载 6 个共享动画（**约 30 分钟**）

#### ⚠️ 关键设置

进入 **Animations** Tab，**保持当前是任意角色**（推荐用默认的 X Bot），按下表搜索每个动画：

| 动画 Mixamo 名 | 推荐文件名 | 用途 |
|---|---|---|
| `Walking` | `walking.fbx` | 中速走 |
| `Running` | `running.fbx` | 快速跑 |
| `Standing Idle` | `idle.fbx` | 站立 |
| `Quick Stop` | `quick_stop.fbx` | 急停 |
| `Strafe Left` | `strafe_left.fbx` | 侧步左 |
| `Strafe Right` | `strafe_right.fbx` | 侧步右 |

#### 每个动画的下载设置（**新版 Mixamo UI**）

```
Format:               FBX Binary (.fbx)        ← 旧"FBX for Unreal"已合并到这里
Frames per Second:    30                       ← 强制 30
Keyframe Reduction:   none
─────────────────────────────────────────────
In Place:             ✅ 必勾 ⭐⭐⭐          ← Pitfall 1！别忘了
```

> ⚠️ **新版 Mixamo 没有 "Skin: Without Skin" 选项了**。下载的 fbx 会**自动附带一个默认的 X Bot 模型**，不要紧 —— 我们在 §8.4 导入 UE 时通过**取消 "Import Mesh"** 来排除模型，只保留动画数据。

##### 关于 "In Place" 复选框在哪里

新版 Mixamo 把它放在**弹窗底部**，是个小复选框，可能带"原地"图标 ⏹。

| 动画 | 是否能看到 In Place 选项 | 怎么处理 |
|---|---|---|
| `Walking` | ✅ 必有 | **必勾** |
| `Running` | ✅ 必有 | **必勾** |
| `Strafe Left` | ✅ 必有 | **必勾** |
| `Strafe Right` | ✅ 必有 | **必勾** |
| `Standing Idle` | ❌ 可能没有 | 无所谓（idle 本来就在原地） |
| `Quick Stop` | ⚠️ 可能没有 | 无所谓 |

**如果你应该看到却没看到 In Place**：
1. 检查动画名是否打错（必须是上表的英文名）
2. 拉动滚动条往下看，可能被遮挡
3. 仍找不到 → 截图发我，我帮你定位

**保存路径**：`F:\UE4\Mixamo\_Animations\walking.fbx` 等。

✅ **成功标志**：`F:\UE4\Mixamo\_Animations\` 目录下有 6 个 fbx 文件。

---

## 8. UE 编辑：导入角色与动画

### 8.1 在 UE 创建目录结构

回到 UE 编辑器，Content Browser 中右键 → **New Folder**，按下图建结构：

```
Content/
└── FlySeek/                          ← 右键 New Folder
    ├── Characters/
    │   ├── Char_01_ErikaArcher/      ← 每个角色一个文件夹
    │   ├── Char_02_Michelle/
    │   ├── ... 共 15 个
    │   └── Char_15_Ortiz/
    ├── Animations/                    ← 共享动画
    └── Blueprints/                    ← Blueprint
```

✅ **成功标志**：Content Browser 左侧树展开，能看到 `Content/FlySeek/Characters/Char_01_ErikaArcher/` 这样的层级。

### 8.2 导入**第一个角色**（建立 Skeleton）

> 第一个角色比较特殊，它的 Skeleton 会被后续 14 个角色 + 所有动画**复用**。

#### 步骤

1. 在 UE 编辑器的 Content Browser，**进入** `Content/FlySeek/Characters/Char_01_ErikaArcher/` 目录（双击或单击进入）
2. 把 `F:\UE4\Mixamo\Char_01_ErikaArcher\base.fbx` **直接拖入** UE 编辑器的 Content Browser
3. 弹出 **FBX Import Options** 对话框，**严格**按下表设置：

```
─ Mesh 区段 ──────────────────────────────
  Skeletal Mesh:                  ✅ 勾选
  Import Mesh:                     ✅ 勾选
  Use T0 As Ref Pose:              ✅ 勾选
  Skeleton:                        ⭐ 留空 (None) ⭐ ← 关键：让 UE 创建新的
  Convert Scene:                   ✅ 勾选
  Force Front XAxis:               ❌ 不勾
  Import Mesh LODs:                ❌ 不勾

─ Animation 区段 ───────────────────────────
  Import Animations:               ❌ 不勾 ← 我们单独导动画

─ Material 区段 ────────────────────────────
  Material Import Method:          "Create New Materials"
  Search Location:                 "Local"
  Import Textures:                 ✅ 勾选

─ Mesh 子区段 → Advanced ─────────────────
  Import Translation:              0, 0, 0
  Import Rotation:                 0, 0, 0
  Import Uniform Scale:            1.0       ← Mixamo 已经是米制
```

4. 点 **Import All**
5. 等待 10-30 秒

#### 验证

✅ **成功标志**：`Char_01_ErikaArcher/` 文件夹下应出现 **5-7 个新文件**：

| 文件名 | 类型 | 图标颜色 |
|---|---|---|
| `base` | SkeletalMesh | 粉色 |
| `base_Skeleton` | Skeleton | 浅蓝 ⭐ |
| `base_PhysicsAsset` | PhysicsAsset | 深蓝 |
| `Materials/M_*` × 几个 | Material | 紫色 |
| `Materials/T_*` × 几个 | Texture | 橙色 |

⭐ **最关键的产物是 `base_Skeleton`**，所有后续操作都依赖它。

❌ **如果只看到一个 `base` 文件**：导入失败，看错误日志（菜单 Window → Output Log）。

### 8.3 批量导入**剩余 14 个角色**（复用 Skeleton）

对 `Char_02_*` ~ `Char_15_*` 重复 §8.2 的流程，**但改 1 处**：

```
Skeleton:  ⭐ 不要留空 ⭐
           点下拉框 → 搜索 → 选 "base_Skeleton"
           （即 Char_01_ErikaArcher/base_Skeleton）
```

#### 如果遇到 "Skeleton merge mismatch" 错误

这是因为 Mixamo 不同角色的骨骼有微小命名差异。解决方法：

1. 取消导入（点 Cancel）
2. 在 Content Browser 找到 `Char_01_ErikaArcher/base_Skeleton`
3. 双击打开 Skeleton Editor
4. 顶部菜单 **Window → Retarget Manager**
5. **Source**: `base_Skeleton`
6. 点 **"Set up Rig"** → **"Select Humanoid Rig"** → 检查是否所有骨骼都被绑定（**白色 = 绑定，红色 = 缺失**）
7. 手动把红色骨骼用下拉框指定到对应位置（如 `mixamorig:Hips` → `Pelvis`）
8. 保存 → 重新导入该角色，应该就能成功

#### 验证（全部 15 个完成后）

✅ Content Browser 应看到 15 个角色文件夹，每个都有 `base` (SkeletalMesh)。

### 8.4 导入**共享动画**到 `Content/FlySeek/Animations/`

> ⚠️ **新版 Mixamo 重要变化**：因为新版 Mixamo 没有 "Without Skin" 选项，下载的动画 fbx 会**附带 X Bot 默认模型**。我们要在这一步**手动排除掉 mesh**，**只保留动画数据**。

1. 进入 `Content/FlySeek/Animations/` 目录
2. 把 6 个 fbx 一次性拖入（多选拖动）
3. **每个**动画的导入设置（**重点看 Mesh 区段的 3 个 ❌**）：

```
─ Mesh 区段 ──────────────────────────────────
  Skeletal Mesh:                   ❌ 不勾   ← ⭐ 关键：排除 X Bot 模型
  Import Mesh:                      ❌ 不勾   ← ⭐ 关键：同上
  Use T0 As Ref Pose:               ❌ 不勾
  Skeleton:                         ⭐ 必填 ⭐
                                    → 下拉选 base_Skeleton
                                    (即 Char_01_ErikaArcher/base_Skeleton)

─ Animation 区段 ─────────────────────────────
  Import Animations:               ✅ 勾选   ← ⭐ 必勾

─ Animation 子区段 ───────────────────────────
  Animation Length:                "Exported Time"
  Import Custom Attribute:          ✅ 勾选
  Snap to Closest Frame Boundary:   ✅ 勾选
  Import Bone Tracks:                ✅ 勾选
```

4. 点 **Import All**

#### 验证

✅ Animations 文件夹下应有 **6 个 AnimSequence 文件**（绿色图标）：`walking`、`running`、`idle`、`quick_stop`、`strafe_left`、`strafe_right`。

❌ **如果同时还出现了 SkeletalMesh / PhysicsAsset / X_Bot Skeleton**：说明 §8.4 第 3 步的 Mesh 区段没全部取消。**删掉这些多余文件**，然后重新导入对应动画（**只**勾 Import Animations）。

**预览每个动画**：双击 `walking` → 角色应在原地**循环踏步**（手脚摆动但身体不前进）。
- 如果**位置在世界坐标系里向前移动**了 → §7.3 没勾 "In Place" → 重新下载该动画
- 如果**角色完全不动** → §8.4 没勾 "Import Animations" → 重新导入

---

## 9. UE 编辑：动画蓝图 + 角色蓝图

### 9.1 创建 Blend Space（让动画按速度切换）

1. 进入 `Content/FlySeek/Animations/`
2. 右键空白区域 → **Animation → Blend Space 1D**
3. 弹窗选 **Skeleton**: `base_Skeleton`
4. 命名: `BS_FlySeekLocomotion`
5. 双击打开 BS Editor
6. 在左下角 **Asset Browser** 找到 `idle`、`walking`、`running`
7. 拖到水平时间轴上：
   - **位置 0.0**: 拖 `idle`
   - **位置 200**: 拖 `walking`
   - **位置 600**: 拖 `running`
8. 顶部菜单 **Asset Details** → **Axis Settings**:
   - **Horizontal Axis** → **Name**: `Speed`
   - **Min Value**: `0`, **Max Value**: `600`
9. **Save**（Ctrl+S）

### 9.2 创建动画蓝图 `ABP_FlySeekHuman`

> 💡 **重要说明**：本节的步骤 7 是**必做**，步骤 8-9 是**可选**。
> 我们 Python 端通过直接调用 `AnimSequence` 控制动画播放，**不依赖** Velocity → Speed 自动切换机制。所以**只完成步骤 7**就够交付了。

#### 必做部分

1. 进入 `Content/FlySeek/Animations/`
2. 右键 → **Animation → Animation Blueprint**
3. 弹窗：
   - **Parent Class**: `AnimInstance`
   - **Target Skeleton**: `base_Skeleton`
4. 命名: `ABP_FlySeekHuman`
5. 双击打开（默认打开 AnimGraph）
6. 右键空白处搜索 `BS_FlySeekLocomotion` → 拖入
7. 把 Blend Space 节点的输出引脚连到 **Output Pose** 节点的 **Result** 引脚
8. **Compile**（左上角圆形按钮）→ **Save**

#### 验证（必做部分完成的标志）

✅ 双击 `ABP_FlySeekHuman` → AnimGraph 显示一条**绿色连接线**从 Blend Space 通到 Output Pose，**Compile** 无报错。
✅ Blend Space 节点左侧的输入引脚（无论叫 `Speed` 还是 `X`）**可以保持默认值 0** —— 角色会播放 idle 动画。

完成上面 8 步即可继续 §9.3。

---

#### 可选：让动画跟随角色速度自动切换（步骤 8-9）

只有当你**想让角色在运动时自动切换到 walking/running 动画**（而不是由 Python 直接控制）才需要做。FlySeek 项目**不需要**这部分，仅供完整性。

##### 前置确认：Blend Space 节点上是否有 `Speed` 引脚？

| 现象 | 含义 | 处理 |
|---|---|---|
| 引脚标签是 `Speed` | §9.1 配置正确 | 继续下面 8a-9 |
| 引脚标签是 `X` 或没有标签 | §9.1 第 8 步的轴名没保存 | 走「修正轴名」段 |
| 完全没看到输入引脚 | 节点类型错了 | 删除该节点，重新右键搜索 `BS_FlySeekLocomotion` 拖入 |

##### 修正轴名（如果引脚叫 `X` 而不是 `Speed`）

1. 双击打开 `BS_FlySeekLocomotion`
2. 右侧 **Details** 面板 → 展开 **Asset Details → Axis Settings → Horizontal Axis**
3. **Name** 字段填 `Speed`，**按 Enter 键确认**（不按 Enter 不生效，这是 UE 的常见陷阱）
4. 确认 **Min Value = 0**，**Max Value = 600**
5. **Ctrl+S** 保存
6. **关闭 Blend Space 编辑器**，**关闭再重新打开** `ABP_FlySeekHuman`（不重开不刷新）
7. 现在 AnimGraph 里 Blend Space 节点的输入引脚应已变成 `Speed`

##### 8a. Promote to Variable（推荐用拖拽法，比右键稳）

**方法 A（推荐）—— 拖拽法**：
1. 从 `Speed` 输入引脚**向空白处拖**（按住左键拉一条线出来）
2. 松开鼠标 → 弹出搜索菜单
3. 搜索 `Promote` → 选 **Promote to Variable**
4. 变量名输入 `Speed` → Enter

**方法 B（备选）—— 直接右键**：
1. **精确**右键点在引脚的**圆形小点**上（不是引脚的文字标签，是那个小圆圈）
2. 菜单里选 **Promote to Variable**
3. 命名 `Speed`

**方法 C（最稳）—— 先建变量再连**：
1. 左侧 **My Blueprint** 面板 → **Variables** 区段 → 点 `+`
2. 新变量类型选 **Float**，命名 `Speed`
3. **先 Compile 一次**（变量必须先编译才会出现在拖拽列表）
4. 把 `Speed` 变量**拖到 AnimGraph 空白处** → 选 **Get Speed**
5. 把 Get Speed 节点的输出连到 Blend Space 的 `Speed` 输入引脚

##### 9. 在 Event Graph 中用 Velocity 驱动 Speed

1. AnimBlueprint 编辑器顶部 Tab 切到 **Event Graph**
2. 找到默认的 **Event Blueprint Update Animation** 节点
3. 从该节点的执行引脚（白色三角箭头）拖出连线
4. 搜索 `Try Get Pawn Owner` → 添加
5. 从 Pawn Owner 输出拖出 → 搜 `Get Velocity` → 添加
6. 从 Velocity 输出（黄色向量）拖出 → 搜 `VectorLength` → 添加
7. 从 VectorLength 的 float 输出拖出 → 搜 `Set Speed` → 添加，把执行流连进来

##### 完成可选部分后的最终验证

- **Compile**（左上圆形按钮）→ 无错误（warning 可忽略）
- **Save**

### 9.3 创建基类蓝图 `BP_FlySeekHumanBase`

1. 进入 `Content/FlySeek/Blueprints/`
2. 右键 → **Blueprint Class**
3. 弹窗选 **Character** 类（不是 Pawn、不是 Actor）
4. 命名: `BP_FlySeekHumanBase`
5. 双击打开

#### 关键设置（**Pitfall 5：必做**）

进入 **Class Defaults** Tab（顶部菜单中间一个按钮）：

| 设置项 | 值 |
|---|---|
| **Auto Possess AI** | ⭐ **Disabled** ⭐ |
| **Use Controller Rotation Pitch** | ❌ 不勾 |
| **Use Controller Rotation Yaw** | ❌ 不勾 |
| **Use Controller Rotation Roll** | ❌ 不勾 |
| **Can Affect Navigation** | ❌ 不勾 |

回到左侧 **Components** 面板：

1. 选中 **Mesh (Inherited)**
2. 右侧 **Details** 面板：
   - **Anim Class**: 下拉选 `ABP_FlySeekHuman_C`（注意有 `_C` 后缀）
   - **Skeletal Mesh**: 暂时**留空**（子类填充）
3. 选中 **CharacterMovement** 组件
4. **Default Settings** → 把 **Default Land Movement Mode** 设为 `Flying`（避免重力影响）

**Compile** → **Save**。

### 9.4 创建 15 个子类蓝图（**每个 30 秒**）

对每个角色：

1. 进入对应的 `Content/FlySeek/Characters/Char_XX_<Name>/`
2. 右键 → **Blueprint Class**
3. **Pick Parent Class** → 切到 "All Classes" → 搜 `BP_FlySeekHumanBase` → 选中
4. 命名: `BP_FlySeekHuman_01` ~ `BP_FlySeekHuman_15`（**严格按数字编号**）
5. 双击打开
6. 左侧 Components 选 **Mesh (Inherited)**
7. 右侧 Details 面板：
   - **Skeletal Mesh**: 选当前文件夹下的 `base`
   - **Relative Location**: `0, 0, -90`（让脚落地，**不调整这个角色会浮空**）
   - **Relative Rotation**: `0, 0, -90`（让角色朝向正确）
8. **Compile** → **Save**

#### 批量验证

✅ 在 `Content/FlySeek/Characters/` 下，应有 15 个角色文件夹，每个都有：
- `base` (SkeletalMesh)
- `base_PhysicsAsset` (PhysicsAsset)
- `BP_FlySeekHuman_XX` (Blueprint, 蓝色图标)

### 9.5 最终自检：在编辑器里 spawn 一个角色

1. UE 编辑器主视口（中间那个 3D 窗口）
2. Content Browser 拖 `BP_FlySeekHuman_03`（红外套女）到主视口
3. 应看到一个**红衣女**站在地图上
4. 点上方工具栏的 **Play**（绿色三角）
5. 角色应该**站立 idle 不动**（不是乱跑）

✅ **成功**：所有 15 个角色都能在编辑器里站立显示，颜色/服装与表 §7.2 描述一致。

❌ **如果角色被 AI 控制乱跑**：回 §9.3 检查 **Auto Possess AI** 是否为 Disabled。

---

## 10. Cook + Pak 打包

> 💡 **中文版 UE 用户**：本节及后续菜单/字段名均以英文为准。如果你用的是中文 UE 4.27，**强烈建议先切换到英文界面**，后面就不用反复对照翻译：
>
> **编辑** → **编辑器偏好设置** → 左侧搜索 `language` → **常规 / 区域和语言** → **编辑器语言** 选 **English** → 重启 UE。
>
> 不想切的话，本节每个英文项都标注了中文对照。

### 10.1 配置打包内容

UE 编辑器 → **Edit → Project Settings**（中文：**编辑 → 项目设置...**）：

打开后，**左侧导航** 找 **Project → Packaging**（中文：**项目 → 打包**）。

| 英文（README 原文）| 中文 UE 4.27 显示（可能略有差异）| 设置值 |
|---|---|---|
| **List of maps to include in a packaged build** | **包含在已打包版本中的地图列表** | 留空 / 删空已有项（我们不打地图） |
| **Additional Asset Directories to Cook** | **要烹制的附加资产目录** / **要烹饪的额外资产目录** | 点 **+** 添加 `/Game/FlySeek` |
| **Use Pak File** | **使用 Pak 文件** | ✅ 勾选 |
| **Build Configuration** | **构建配置** | 下拉选 **`Shipping`**（值通常不翻译，保留英文）|

#### 中文版找不到对应项的关键词识别法

UE 中文翻译在小版本之间有差异。右上角有**搜索框**（中文 **搜索** / 英文 **Search**），直接搜：

| 输入关键词 | 找到的项目 |
|---|---|
| `cook` / `烹` | 烹饪相关（含 Additional Asset Directories to Cook）|
| `pak` | Use Pak File |
| `map` / `地图` | List of maps... |
| `configuration` / `配置` | Build Configuration |

### 10.2 Cook Content for Linux

UE 编辑器顶部菜单：

**File → Cook Content for Linux**（中文：**文件 → 为 Linux 烹饪内容** / **烹饪面向 Linux 的内容**）

> ⚠️ 不是 "Package Project"（中文：**打包项目**）！只 cook 不 package（package 会顺便编译 binary，我们不需要）。
>
> 中文版识别提示：找菜单项里**同时**有"**烹**"+"**Linux**"的，就是这一项。

等待 5-10 分钟。完成后状态栏显示 "Cook successful"（中文：**烹饪成功** / **烹饪完成**）。

#### 验证 cooked 输出

打开 Windows 文件资源管理器，进入：

```
F:\UE4\FlySeek\Saved\Cooked\LinuxNoEditor\FlySeek\Content\FlySeek\
```

应看到：
- `Characters/` 下 15 个子文件夹，每个有 `base.uasset` + `base.uexp` 等
- `Animations/` 下 6 个 `.uasset` 动画 + 1 个 `BS_FlySeekLocomotion.uasset`
- `Blueprints/` 下 `BP_FlySeekHumanBase.uasset` + `ABP_FlySeekHuman.uasset`

❌ **如果 LinuxNoEditor 文件夹不存在**：说明 §5 交叉编译工具链没装好。回去检查 Edit → Project Settings → Platforms → Linux 是否绿勾。

#### ⚠️ 额外验证（v2.6 新增）：`AssetRegistry.bin` 必须存在

回到上一层目录，看：

```
F:\UE4\FlySeek\Saved\Cooked\LinuxNoEditor\FlySeek\
```

这一层应该有一个 **`AssetRegistry.bin`** 文件（5-50 KB），跟 `Content/`、`Metadata/` 平级。

> **为什么这个文件特别关键**：UE 在 Linux Shipping 模式下，运行时 `simListAssets()` 看到的资产列表**完全来自这个 AssetRegistry.bin**。如果它没生成（或没被打进 pak），即使你的 `.uasset` 文件加载进 pak 了，Python 端也"看不到"它们 —— `simSpawnObject('BP_FlySeekHumanBase')` 会直接段错误（SEGV）让 AirVLN 崩溃。
>
> ❌ **如果这个 `.bin` 文件不存在**：很罕见，但如果发生，到 `Edit → Project Settings → Packaging` 里勾上 **Use Pak File** 和 **Generate Chunks**（中文：**使用 Pak 文件**、**生成区块**），重新跑一次 Cook Content for Linux。
>
> ✅ 一键脚本 `build_pak_overlay.ps1` (§10.3) 会自动把这个文件加进 pak，**你不需要手动操作**。但如果它不存在，脚本会直接报错退出。

### 10.3 一键打包脚本（**强烈推荐**，含自校验）

> 🆕 **v2.4 新增**：把原 §10.3 / §10.4 / §10.5 合并成单个 PowerShell 脚本 `build_pak_overlay.ps1`，**自动完成生成 PakList → 调用 UnrealPak → 验证路径前缀**。
>
> **为什么必须用这个**：手动跑 §10.3-10.5 容易出现一种特别隐蔽的错误——pak 文件大小看上去正常（甚至能 -List 显示路径），但**内部资产的 mount path 全部丢失了前缀**（仅剩裸文件名）。这种 pak 部署到 Linux 后 `simListAssets()` **完全看不到 FlySeek 资产**，且没有任何报错。已有同事踩过此坑。

#### 使用步骤（同事只需 3 行命令）

1. 把脚本 `flyseek_extend/scripts/build_pak_overlay.ps1` 从 FlySeek 项目方那里复制到你的 **UE 项目根目录**（`F:\UE4\FlySeek\`）
2. 在 PowerShell 里：

```powershell
cd F:\UE4\FlySeek
Set-ExecutionPolicy -Scope Process Bypass     # 临时放行脚本执行
.\build_pak_overlay.ps1
```

> 💡 脚本默认假设项目根是 `F:\UE4\FlySeek`，项目名 `FlySeek`。如果你的实际路径不同，加 `-ProjectRoot` 参数，比如：
> ```powershell
> .\build_pak_overlay.ps1 -ProjectRoot "D:\YourPath\FlySeek"
> ```
> 脚本会按 `-ProjectRoot` 末段目录名自动识别项目名（也就是 cooked 子目录名）。

3. 等 30-90 秒。屏幕会按顺序打印 6 步进度：

```
==> 1/6  Locate UnrealPak.exe                                            [OK]
==> 2/6  Check Cooked directory and locate AssetRegistry.bin             [OK]
==> 3/6  Generate PakList.txt (1 AssetRegistry + N asset files)          [OK]
==> 4/6  Invoke UnrealPak.exe to build .pak                              [OK]
==> 5/6  Validate mount point, AssetRegistry.bin presence, folder layout [OK]
                ✅ AssetRegistry.bin present at pak root
                ✅ Mount point matches expected '../../../AirVLN/'
                ✅ All N entries have proper Content/FlySeek/... structure
==> 6/6  Generate manifest and stage deliverables                        [OK]
```

#### 关键自校验：第 5 步

脚本在第 5 步用 `UnrealPak -List` 检查 3 件事：

1. **Mount point 等于 `../../../AirVLN/`**（不是 `.../Content/FlySeek/`）。
   - 这是 v1.1 的新行为：因为 pak 内同时含 `AssetRegistry.bin` 和 `Content/FlySeek/...`，UnrealPak 会自动选最长公共前缀作 mount point。这样 pak 一被 UE mount，AssetRegistry.bin 就落到 `/Game/AssetRegistry.bin`，UE 会**自动把它合并到全局 asset registry**，`simListAssets()` 立刻能看到 FlySeek 资产。
2. **pak 根目录有 `AssetRegistry.bin`**。没有就报错并退出（这种 pak 部署到 Linux 后 `simListAssets()` 永远看不到 FlySeek）。
3. **所有 `.uasset` 都在 `Content/FlySeek/Animations/`、`Content/FlySeek/Blueprints/`、`Content/FlySeek/Characters/` 子目录下**（防"裸文件名"坑）。

> ❌ **如果第 5 步任何一项报错**：**不要**把这个 pak 交付！截图找 FlySeek 项目方排查。常见原因：PowerShell 引号被吞、UE 版本不对（必须 4.27.2）、cook 阶段没生成 AssetRegistry.bin。

#### 输出物

脚本最后把 `flyseek_humans_001_P.pak` + `pak_manifest_v1.json` 整理到 `F:\UE4\FlySeek\_deliver\`，**直接把这个目录里的 2 个文件传给 Linux 端就行**，不要传其他文件。

#### 脚本参数（一般不用改）

```powershell
.\build_pak_overlay.ps1 `
    -ProjectRoot "F:\UE4\FlySeek" `         # UE 项目根（脚本默认值）
    -PakName     "flyseek_humans_001_P" `   # pak 文件名（不含 .pak）
    -UERoot      "F:\Epic\UE_4.27" `        # UE 安装路径（不写就自动找）
    -MountPrefix "../../../AirVLN/Content/FlySeek"
```

---

### 10.4 / 10.5（已废弃，并入 §10.3 一键脚本）

> 如果你仍想了解原理 / 手动操作，可看附录 D。但**强烈不建议**手动跑，因为容易踩 §10.3 开头描述的"裸文件名"坑。

---

## 11. 交付物清单与签收

### 11.1 你交付给我（FlySeek 项目方）的文件

| 文件 | 来源 | 大小 |
|---|---|---|
| `flyseek_humans_001_P.pak` | §10.3 脚本第 4 步产出 | 80-250 MB |
| `pak_manifest_v1.json` | §10.3 脚本第 6 步**自动生成** | 1-5 KB |

### 11.2 manifest 自动生成（由 §10.3 脚本完成）

`build_pak_overlay.ps1` 的第 6 步会**自动**在 `F:\UE4\FlySeek\_deliver\` 下生成 `pak_manifest_v1.json`，包含 ue_version / cross_toolchain / mount_prefix / asset_count / build timestamp 等字段。**无需手动写**。

如果你想往 manifest 里加角色清单（characters 列表）等自定义字段，可以在 `_deliver\` 下手工编辑那个 JSON。例如：

```json
{
  "version": "1.1",
  "ue_version": "4.27.2",
  "cross_toolchain": "v19_clang-11.0.1-centos7",
  "pak_internal_mount": "../../../AirVLN/",
  "asset_content_root": "../../../AirVLN/Content/FlySeek/",
  "contains_asset_registry": true,
  "in_place": true,
  "asset_count": 49,
  "characters": [
    { "id": "03", "name": "Sophie", "main_color": "yellow", "gender": "female" }
  ],
  "animations": ["Walking", "Running", "Standing_Idle", "Run_To_Stop", "Left_Strafe", "Right_Strafe"]
}
```

### 11.3 传输方式

把这两个文件通过 **任何方式**传给 Linux 服务器（FlySeek 项目目录）：
- scp / rsync
- U 盘 / 外接硬盘
- 网络共享 (SMB)
- 云盘下载

目标位置（FlySeek 项目方会处理，你只需要把文件交给我们即可）：

```
OpenFly-Platform/envs/airsim/env_airsim_16/LinuxNoEditor/AirVLN/Content/Paks/~mods/
```

### 11.4 自检签收清单（交付前对照）

完成下面所有项目再交付，**任何一项 ❌ 都先排查再交付**：

- [ ] UE 版本严格为 4.27.2（**不是** 4.27.0 / 4.26 / 5.x）
- [ ] 项目目录里**没有** StarterContent 文件夹
- [ ] Mixamo 角色全部 15 个，外观与 §7.2 表格基本对应
- [ ] Mixamo 动画 6 个，**每个都勾了 "In Place"**（动画预览时角色原地踏步）
- [ ] `BP_FlySeekHumanBase` 的 **Auto Possess AI = Disabled**
- [ ] 编辑器里能成功把 `BP_FlySeekHuman_03` 拖入主视口，**显示为红外套女角色**
- [ ] Cook 阶段产出了 `Saved/Cooked/**LinuxNoEditor**/...`（**不是** WindowsNoEditor）
- [ ] `Saved/Cooked/LinuxNoEditor/FlySeek/` 根目录下**有 `AssetRegistry.bin` 文件**（v2.6 新增）
- [ ] PakList.txt 首行是 `AssetRegistry.bin` 的条目，目标路径 `../../../AirVLN/AssetRegistry.bin`
- [ ] PakList.txt 其余行的目标路径以 `../../../AirVLN/Content/FlySeek/` 开头
- [ ] pak 文件名以 **`_P.pak`** 结尾
- [ ] `UnrealPak -List` 输出里第一项就是 `AssetRegistry.bin`
- [ ] pak 文件大小在 **80-250 MB** 范围内（**过大很可能误引用了 Engine 资产**）

---

## 12. Linux 端部署 + 冒烟测试（FlySeek 项目方）

> 这一节是 **FlySeek 项目方**（也就是我）拿到你交付的两个文件后做的事，UE 工程师可以跳过。
> 全套操作用我们 `flyseek_extend/scripts/` 下的两个脚本完成。

### 12.1 部署（一行命令）

把 `flyseek_humans_001_P.pak` 和 `pak_manifest_v1.json` 放到任意目录后：

```bash
cd OpenFly-Platform
bash flyseek_extend/scripts/deploy_pak_overlay.sh \
    --pak      /path/to/flyseek_humans_001_P.pak \
    --manifest /path/to/pak_manifest_v1.json \
    --env      env_airsim_16
```

脚本会做的事：
1. 在 `envs/airsim/env_airsim_16/LinuxNoEditor/AirVLN/Content/Paks/~mods/` 下创建目录
2. **校验 pak 文件名以 `_P.pak` 结尾**（否则 UE 不识别为 patch pak）
3. **MD5 比对**：若同名 pak 已存在内容不同，自动备份为 `*.bak.YYYYMMDD_HHMMSS`
4. 同时把 manifest 拷一份到 `flyseek_extend/output/assets/` 备查

`--dry-run` 可只演练不动文件。

### 12.2 启动 AirVLN（终端 A）

```bash
cd OpenFly-Platform
bash envs/airsim/env_airsim_16/LinuxNoEditor/start.sh
```

控制台出现 `LogPak: Mounting pak file ...flyseek_humans_001_P.pak ...` 即 pak 已加载。
看不到这行不一定失败 —— pak 静默 mount 也可能成功，以下一步 probe 为准。

### 12.3 验证资产可见（终端 B）

```bash
cd OpenFly-Platform/flyseek_extend
python scripts/probe_airsim_assets.py --filter FlySeek
```

期望输出（首版 Sophie 单角色）：

```
AirSim Asset Probe Report — env=env_airsim_16
Total assets:        1500+
FlySeek injected:    >=1   ['BP_FlySeekHumanBase', ...]
```

❌ **如果 `FlySeek injected: 0`**：
- 检查 `Paks/~mods/` 里是否真有 pak 文件（`ls -la`）
- 检查 pak 名是否以 `_P.pak` 结尾
- 检查 AirVLN 进程日志 `Saved/Logs/` 里有没有 `Mounting pak file` 行
- 重启 AirVLN（修改 ~mods/ 后必须重启才会重新扫描）

### 12.4 端到端冒烟测试（终端 B）

```bash
python scripts/smoke_test_spawn_and_capture.py
```

脚本会自动完成：
1. 列出 FlySeek 资产，选择第一个 `BP_FlySeek*` 蓝图
2. 读取当前无人机姿态
3. 在无人机正前方 10 m 处 spawn 一个 Sophie 实例
4. 调整相机俯角 15°
5. 抓取 **RGB + Depth + Segmentation** 三张图
6. 销毁实例，避免污染下次仿真

成功输出：

```
SMOKE TEST RESULT — PASS
FlySeek assets visible : 8+
Asset spawned          : BP_FlySeekHumanBase
Images saved           : 3
  - .../output/smoke_test/<timestamp>/rgb.png
  - .../output/smoke_test/<timestamp>/depth.png
  - .../output/smoke_test/<timestamp>/segmentation.png
```

**首次成功的判定**：打开 `rgb.png`，**画面里能看到一个穿黄衣的女性角色**。即使姿势是默认 T-pose、即使位置略偏，**只要能看到人形**就说明完整链路（UE 打包 → pak overlay → AirSim API → 图像）打通了。

### 12.5 常见冒烟测试失败 & 处理

| 现象 | 含义 | 处理 |
|---|---|---|
| `FlySeek assets visible: 0` | pak 没加载 | 看 §12.3 排查 |
| `simSpawnObject failed: ... not a Blueprint` | 资产是 mesh 而非 BP | 用 `--asset` 指定别的资产；或回 UE §9.3 确认 BP 类已打包 |
| spawn 成功但 RGB 全黑 | 相机角度偏到天上 | `--camera-pitch-deg 25` 加大俯角，或 `--spawn-offset 6` 拉近 |
| RGB 看不到人形（场景正常） | 人形 spawn 在地下 / 远处 | 试 `--spawn-z-delta -2.0`（向上抬 2m）或 `--spawn-offset 5` |
| 人形是个**白色 X-Bot** | UE §8.4 没排除 X-Bot mesh | 回 UE 重新导入动画并取消 Import Mesh，**重新打包 pak** |
| 人形是棋盘格 | 材质未导入 | 回 UE 重导入 fbx 时勾 "Create New Materials"，**重新打包 pak** |

### 12.6 测试通过之后

第一张含人形图就位 → **首版 pak overlay 验证通过**。
后续要做：
1. **补全角色**：让 UE 工程师按 README §7.2 完整打包 15 个 Mixamo 角色（你这次只交付了 1 个，是预期内的"分阶段交付"）
2. **接入 PID 专家轨迹生成**：见 SKILL.md §3
3. **接入指令生成**：见 SKILL.md §4

---

## 附录 A · 常见问题排查

| 症状 | 可能原因 | 解决 |
|---|---|---|
| UE Launcher 找不到 4.27.2 | Epic 隐藏了老版本 | §4.2 Settings 勾 "Show older versions" 或用 URL 唤起 |
| 创建项目时找不到 Blueprint 选项 | 模板选错 | 必须先选 "Games → Blank → Next"，下一页才有 Blueprint/C++ 切换 |
| 项目里多了 StarterContent | 创建时勾错 | 删除整个项目重建，**不要**手动删 StarterContent（会留下幽灵引用）|
| Project Settings 找不到 Linux | 工具链没装 | §5 重做 |
| Cook 报 "SDK not set up" | 同上 | §5.3 看绿勾 |
| Skeleton merge mismatch | Mixamo 不同角色骨骼名略有差异 | §8.3 用 Retarget Manager |
| 动画预览角色向前移动 | 没勾 In Place | 重下该动画（§7.3）|
| 编辑器里 spawn 后角色乱跑 | 没禁用 AI | §9.3 Auto Possess AI = Disabled |
| 编辑器里角色"飘"在地面之上/陷地 | Mesh Z 没调 | §9.4 Relative Location = (0,0,-90) |
| Cook 输出在 WindowsNoEditor 而非 LinuxNoEditor | 选错平台 | 必须 **File → Cook Content for Linux**，不是 "for Windows" |
| Pak 文件超过 500 MB | 引用了 Engine 资产 | 删除项目重建，**注意**不要复制粘贴粒子/材质 |
| UnrealPak.exe 找不到 | UE 安装路径不对 | `Get-ChildItem -Recurse "C:\Program Files\Epic Games" -Filter "UnrealPak.exe"` 找它 |
| 拖 fbx 进 UE 没反应 | Content Browser 没聚焦到目标文件夹 | 先点 Content/FlySeek/Characters/Char_XX 文件夹，再拖 |
| 角色身上贴图变成默认棋盘格 | Materials 导入失败 | 重新导入时确保 Material Import Method = "Create New Materials" |

---

## 附录 B · 术语速查

| 术语 | 通俗解释 |
|---|---|
| **UE / Unreal Engine** | Epic Games 出的游戏引擎，与 Unity 齐名 |
| **.uasset** | UE 里每个资产的格式（Mesh、Material、Blueprint 都是这格式） |
| **.uexp** | uasset 的"伴随文件"，存放二进制数据 |
| **Skeletal Mesh** | 带骨架的 3D 模型（可以动起来） |
| **Skeleton** | 一组骨头层级结构，所有动画都绑在它上面 |
| **AnimSequence** | 一个动画片段（如 walking） |
| **Blend Space** | 按某个变量在多个动画间插值（如按速度在 idle/walking/running 切换） |
| **AnimBlueprint** | 动画状态机，决定何时播放什么动画 |
| **Blueprint** | UE 的可视化脚本系统（拖节点代替写代码） |
| **Cook** | 把所有资产编译成目标平台（Linux/Win）的二进制格式 |
| **Pak** | 把 cook 完的资产打包成单个文件 |
| **`_P` 后缀** | UE 的"patch" pak 命名约定，加载优先级最高 |
| **Mount Point** | pak 在引擎里的"挂载路径"，决定 `/Game/...` 怎么解析 |
| **Mixamo** | Adobe 旗下的免费 3D 人物 + 动画库 |
| **In Place** | 动画是否包含位移（关键设置！）|

---

## 附录 C · 工具与文档链接

| 工具 / 文档 | URL |
|---|---|
| Epic Games Launcher | https://store.epicgames.com/zh-CN/download |
| UE4.27 Release Notes | https://docs.unrealengine.com/4.27/en-US/WhatsNew/Builds/ReleaseNotes/4_27/ |
| Linux 交叉编译工具链 | https://cdn.unrealengine.com/CrossToolchain_Linux/v19_clang-11.0.1-centos7.exe |
| Mixamo | https://www.mixamo.com |
| UE4.27 Linux Quickstart | https://docs.unrealengine.com/4.27/en-US/SharingAndReleasing/Linux/GettingStarted/ |
| UE4 Blueprint 中文教程 | https://www.bilibili.com/video/BV1Et411b73Z |
| UnrealPak 命令行参考 | https://docs.unrealengine.com/4.27/en-US/SharingAndReleasing/Patching/UnrealPakInDepth/ |

---

## 修订历史

| 版本 | 日期 | 修订 |
|---|---|---|
| 1.0 | 2026-05-15 | 初版 |
| 2.0 | 2026-05-18 | 加入 Windows 推荐 / UE 下载途径 / 取消 AirSim 插件依赖 / 5 项创建选项详解 / Linux 交叉编译工具链 / PakList 自动化脚本 / 11 项交付自检清单 / 详细 FAQ |
| 2.1 | 2026-05-18 | 修订 Mixamo UI：新版无 "FBX for Unreal" 与 "Skin" 选项，改用 "FBX Binary" + UE 导入端排除 X Bot mesh；新增 In Place 复选框定位说明 |
| 2.2 | 2026-05-18 | §9.2 拆分为「必做」/「可选」两部分；Promote to Variable 提供 3 套备选操作（拖拽/右键/先建变量）；新增 Blend Space 轴名修正指南 |
| 2.3 | 2026-05-18 | 顶部新增中文 UE 用户提示；§10.1、§10.2 增加中英对照与关键词识别法；推荐切英文 UI 一次解决 |
| 2.4 | 2026-05-19 | 新增 §12：Linux 端部署 + 端到端冒烟测试；交付 `deploy_pak_overlay.sh` + `smoke_test_spawn_and_capture.py` |
| 2.5 | 2026-05-19 | 修复重大坑：§10.3-10.5 合并为单脚本 `build_pak_overlay.ps1`，含 6 步自校验，强制验证 pak 内路径前缀；防止"裸文件名"导致 Linux 端 simListAssets 看不到 FlySeek 资产 |
| 2.6 | 2026-05-19 | 适配实际环境：默认项目根 `D:\FlySeekAssets` → `F:\UE4\FlySeek`；项目名从硬编码 `FlySeekAssets` 改为按 ProjectRoot 末段自动识别（脚本和 README 同步更新）；Mixamo 下载路径同步为 `F:\UE4\Mixamo\` |
| 2.7 | 2026-05-19 | **根因修复**：旧 pak **缺少 `AssetRegistry.bin`**，导致 Linux 端 `simListAssets()` 看不到 FlySeek 资产、`simSpawnObject` 触发 SIGSEGV 让 AirVLN 崩溃。`build_pak_overlay.ps1` 升级到 v1.1：自动把 `Saved/Cooked/LinuxNoEditor/<Project>/AssetRegistry.bin` 一并打进 pak（挂到 pak 根 → UE mount 时合并到全局 asset registry）；mount point 从 `.../Content/FlySeek/` 调整为 `.../AirVLN/`（标准 UE mod pak 结构）；README §10.2 增加 AssetRegistry.bin 验证小节；§11.4 自检清单增加 3 项。 |

---

**有任何步骤卡住，直接联系 FlySeek 项目方（OpenFly-Platform 仓库维护者）**。
