# FlySeek-Bench / flyseek_extend

> **OpenFly-Platform 的增量式扩展模块** — 用于生成对抗性视觉语言跟踪（VLT）数据集，服务论文第3章 FlySeek-Bench 与第4章 FlySeek-Agent。

## 一句话架构

```
对抗代理（numpy 离线）→ PID 数学函数（numpy 离线）→ AirSim teleport RPC → AirSim 拍图
                                                            ↓
                                          OpenFly 兼容 pose.jsonl + PNG + flyseek_meta.jsonl
                                                            ↓
                                          VLT-style 指令（本地 Qwen2.5-VL / mock / OpenAI）
```

**重要**：本模块**不调用任何 AirSim 物理控制 API**（如 `moveByVelocityAsync`），主采集路径直接使用 AirSim RPC 的 `simSetVehiclePose` / `simSetObjectPose` teleport 模式；OpenFly TCP adapter 保留用于兼容和后续部署。

## 安装

```bash
# 在 OpenFly conda env 中
conda activate openfly
cd OpenFly-Platform/flyseek_extend

# 基础安装（仅 numpy / yaml / airsim）
pip install -e .

# 加上本地 VLM 推理依赖（推荐，4090 可用）
pip install -e ".[llm-local,quality,dev]"
```

## 快速验证（Phase 0）

```bash
# 1. 跑协议编解码测试（不需要 AirSim）
pytest tests/test_protocol_codec.py -v

# 2. 探测 AirSim 资产（需要 AirSim 已启动）
python scripts/probe_airsim_assets.py --env env_airsim_16
```

## 目录结构

```
flyseek_extend/
├── configs/                # YAML 配置
├── flyseek/                # 主 Python 包
│   ├── adapters/           # 与 OpenFly / AirSim 的接口层
│   ├── adversary/          # 对抗代理 + 行为树
│   ├── expert/             # PID 离线轨迹生成器
│   ├── instruction/        # VLT-style 指令生成
│   ├── pipeline/           # 端到端编排
│   └── utils/
├── scripts/                # 一次性脚本（资产摸底、UE 打包教程等）
├── tests/                  # 单元测试（不依赖仿真）
└── output/                 # 运行时产物（gitignore）
```

## 论文位置与贡献

| 章 | 主题 | 本模块产出 |
|---|---|---|
| 第 3 章 | FlySeek-Bench：对抗性动态目标基准 | 12 万条轨迹 + 36 万条 VLT 指令 |
| 第 4 章 | FlySeek-Agent：视觉语言跟踪模型 | 训练数据来源 |

## 附录 A：VLT vs VLN 对照

| 维度 | VT/SOT（你研究领域）| VLN（OpenFly 基础）| **FlySeek（本工作）** |
|---|---|---|---|
| 输入 | 视频 + 首帧 BBox 模板 | 视频 + NL 导航指令 | **空中视频 + 对抗性 VLT 指令** |
| 输出 | 每帧 BBox/mask | 离散导航动作 | **保持目标在 FOV 的飞行轨迹** |
| 指令语用 | 指代（who） | 指挥（how to fly） | **指代 + 行为预测** |
| 时间尺度 | 连续 | 一次性 plan | 连续 |
| 评测 | AUC, Robustness, EAO | NE, SR, OSR, SPL | **Track-AUC × Lost-Rate × Redetection-Time** |
| 代表数据 | LaSOT, TNL2K, MGIT | R2R, RxR, OpenFly | **FlySeek-Bench（本工作）** |
| 代表方法 | OSTrack, JointNLT, MMTrack | OpenFly-Agent, HAMT | **FlySeek-Agent（第4章）** |

**FlySeek 的研究位置**：填补"aerial + adversarial + language-conditioned tracking"这个交叉空白。
