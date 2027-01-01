# ReelCue（v3.0.0）

ReelCue 3.0.0 已正式发布，源码包含 tests/。本机完成渲染。启用宿主或外部模型前须确认工具可用性、素材外传许可和可能的费用。等响度 A/B 以相同时间窗实测差值 ≤0.3 LU 为验收目标，未经实测不得声称达标。

[English](README.md) · [中文官网](https://reelcue.cashcash.dev/zh) · [英文官网](https://reelcue.cashcash.dev/)

> **免费 AI 视频配乐与背景音乐工具 — 听懂画面、原声不糊、随时可改，适配 Codex（OpenAI Sound）、Claude Code、Cursor、Antigravity、Gemini CLI 与 Remotion。**
> 先看画面对比 3 种配乐方向，默认保护原片人声与音效，用 `--freeze` 锁定满意分轨后只改指定片段，在本机渲染。宿主或外部服务可能传输素材并产生费用，调用前请先确认。

[![下载免费 Skill latest](https://img.shields.io/badge/下载免费_Skill-latest-88a7c2?style=flat-square)](https://github.com/bmz404/ReelCue/releases/latest/download/ReelCue.zip)
[![试听 9 种曲风](https://img.shields.io/badge/曲风试听库-9_首风格参考-5d7e9e?style=flat-square)](https://reelcue.cashcash.dev/library?lang=zh)
[![观看静音 vs 配乐对比](https://img.shields.io/badge/观看-静音_vs_配乐对比-10b981?style=flat-square)](https://bmz404.github.io/ReelCue/?film=before-after&lang=zh)
[![Hugging Face 在线试玩](https://huggingface.co/datasets/huggingface/badges/resolve/main/open-in-hf-spaces-sm-dark.svg)](https://huggingface.co/spaces/cashinmyhouse/ReelCue-Studio)
[![可视化工作站 Studio](https://img.shields.io/badge/可视化工作站-ReelCue_Studio-5d7e9e?style=flat-square)](https://reelcue.cashcash.dev/studio?lang=zh)

## 为什么不只用一键式 AI 音乐生成器？

一键式 AI 音乐工具（Suno、Udio、ElevenLabs Soundtracks 或盲抽音频提示）通常只吐出一条混死的立体声成品，既不看原片对白和镜头切点，改 3 秒就得整首重抽。ReelCue 位于底层音源之上——兼容 **Codex 中的 OpenAI Sound**、内置**纯代码合成引擎**与 **CC0 真实采样**——把视频配乐变成可控的导演流程：

| 视频配乐痛点 | ReelCue（免费开源 Skill v3.0.0） | 常见一键云端 AI 音乐 |
|---|---|---|
| **生成前对齐方向** | 先看镜头切点与节奏，对比 **3 种方向** 或 [9 首曲风试听](https://reelcue.cashcash.dev/library?lang=zh) | 靠反复抽卡碰运气 |
| **原声、口播与关键音效** | 默认保护原声，自动闪避、中频让位，可选本机 BS-RoFormer | 容易盖住口播或破坏画面原声 |
| **局部改版不推翻** | `--freeze` 锁住满意分轨，帧级移动独立提示音，在同一时间窗实测 A/B 响度差（目标 `≤0.3 LU`） | 改一个提示音往往要整段重来 |
| **Remotion 与剪辑软件导出** | 原生 [`@remotion/media`](https://reelcue.cashcash.dev/remotion-video-scoring) 组件（零重复闪避）+ 0 帧对齐 24-bit WAV 分轨 | 单条立体声下载，手动对齐 |
| **隐私与费用** | **本机渲染** · **Skill 永久 $0**（可选 [Studio 早鸟 $5 买断](https://reelcue.cashcash.dev/zh#pricing)） | 上传云端 + 按月扣积分 |

专题指南：[Codex 与 OpenAI Sound 配乐流程](https://reelcue.cashcash.dev/codex-openai-sound-video-scoring) · [Remotion 程序化配乐导出](https://reelcue.cashcash.dev/remotion-video-scoring) · [对比 ElevenLabs Soundtracks](https://reelcue.cashcash.dev/vs-elevenlabs-soundtracks) · [对比 Suno 与 Udio](https://reelcue.cashcash.dev/vs-suno)

## 试试新版曲库

1. 打开[曲库](https://reelcue.cashcash.dev/library?lang=zh)，或解压后打开 `reelcue/library.html`。九段 10 秒试听覆盖广告与品牌、口播与 Vlog、影视与剧情。
2. 点击「复制提示词」，把内容和视频发给 Agent。也可以先发片，让 ReelCue 推荐三种方向。确认原声和同步音效后，发回最终制作提示词即可开始。
3. 新版 Skill 要求 Agent 核对录音并听完参考，结合画面重新安排乐器、旋律、和声和节奏。无法试听时须明确说明，按随附的八维档案继续。试听录音只用于风格参考。

[下载最新版](https://reelcue.cashcash.dev/ReelCue.zip) · [导演流程](references/director.md) · [风格档案说明](references/style-guide.md) · [发行记录](https://github.com/bmz404/ReelCue/releases/latest)

已有完整方案时可直接要求 One-Shot。安装或更新后请在新会话中加载新版 SKILL.md。

## 不同 Agent 怎么使用同一套 Skill

ReelCue 分别检查原生分轨制作和实际听音能力。能听时直接审听，听不到的部分按风格档案和可用的音频测量继续检查，列出待听时间段。技术质检与听感评价分开记录。要求全新原创分轨而当前环境无法完成时，保留制作方案并说明缺失能力，不用旧版改编或整曲拆轨替代。[执行与审听规则](references/execution.md)

## 对比试看：静音原片 vs ReelCue 逐帧配乐

点击缩略图观看 23 秒对比短片（基于自有公开宣传片 `example-1.mp4` 制作）：

[<img src="examples/before-after.jpg" width="640" alt="静音原片与 ReelCue 逐帧配乐对比">](https://bmz404.github.io/ReelCue/?film=before-after&lang=zh)

> **真实改版能力实测（v2.6.0）**：在 60 fps 含对白多轨工程中，用 `--freeze drums,bass` 锁定鼓与贝斯后，仅将 `mix.json` 中第 14 秒的 `logo_chime` 延后 `12 帧`（`+200 ms` / `+9,600` 采样点），新版本渲染到独立目录且不覆盖旧基线；源轨 SHA-256 与闪避前音乐总线逐字节一致，并输出 A/B 对比片。每次交付都应在同一时间窗复测，目标差值为 `≤0.3 LU`。

## v2.6.0 引入的制作工具

1. **改版锁轨与可独立移动的事件音效（`cue.py freeze` + `mix.json` `events`）**
   - 沿用单一 `mix.json` 统一解析路由，自动拦截总轨与子轨并存的双倍叠加错误；
   - 锁定已确认分轨并校验闪避前音乐总线哈希，关键提示音绑定帧号独立修改。
2. **DAW 级局部试听与纯增益等响度 A/B（`cue.py audition` / `cue.py ab`）**
   - 支持 Solo/Mute、带画面局部同步切片与 `--mastered-from` 逐样本截取成片；
   - `cue.py ab` 默认无提示音，纯增益 EBU R128 拉平（余量不足同步降目标不撞限制器），输出精确时间边界与可选 `--split` 独立文件。
3. **4 级确定性声学体检（`scripts/audio_critic.py`）**
   - 严格区分 **`FAIL`**（解码/NaN/时长/编码后超峰/锁轨违约）、**`WARN`**（持续负相关伴单声道折叠损失、闪避后 `music+fx` 盖人声、长期左右失衡）、**`INFO`**（低中频占比、留白静音、带拍号和时间戳的 Chroma 线索）与 **`UNAVAILABLE`**（未评估项不记通过），并生成 RMS 与 LUFS 分离标注的 `audit_spectrogram.png`。
4. **纯代码表现力四件套（`scripts/synth_engine.py`）**
   - 零新增依赖（`numpy + scipy`）：`synth_bass`、`synth_pluck`、`synth_pad`、`foley_click / foley_impact / foley_whoosh`，附 PolyBLEP、SVF 滤波、同种子可复现 `render_phrase`、共享房间发送与节拍同步延迟。
5. **原生 Remotion（`@remotion/media`）与剪辑软件多轨导出（`scripts/export_remotion.py`）**
   - `--remotion` 生成 `reelcue-manifest.json` 与 `<ReelCueAudio />` TSX：默认 `mastered` 模式交付单条已处理母带并提示静音原视频音轨；`editable-stems` 模式导出未闪避分轨与独立事件 WAV，在 Remotion 内仅执行一次对白闪避；
   - 已在本地用真实 Remotion v4 无头渲染并回读验证 `60 fps`（可编辑分轨）与 `30000/1001 fps`（非零起点第 30 帧）；`--export-stems` 导出 0 帧对齐 24-bit WAV 到 `stems_nle/`，支持 Premiere / DaVinci / 剪映直拖对齐。
6. **零折腾环境体检与 `rubberband` 自动降级（`scripts/doctor.py` + `loop_fetcher.py`）**
   - 离线优先 `python scripts/doctor.py` 一键检查环境并给出 1 行修复命令；FFmpeg 缺少 `rubberband` 时自动降级到 `librosa`（`soxr_vhq`）或 `atempo`（仅变速）。

## 快速开始

本地渲染需要 Python 3.10+、FFmpeg 和 ffprobe。Windows 可运行 `winget install Gyan.FFmpeg` 后重新打开终端。

```sh
# 方式 A：通过 Skill 管理器安装
npx skills add bmz404/ReelCue

# 方式 B：直接克隆
git clone https://github.com/bmz404/ReelCue.git reelcue
cd reelcue
python -m pip install -r requirements.txt
python scripts/doctor.py
```

也可直接下载离线完整安装包（约 3.3 MB，内置 9 条风格试听）：[**ReelCue.zip**](https://github.com/bmz404/ReelCue/releases/latest/download/ReelCue.zip)。

在 Claude Code、Codex、Antigravity、Cursor、Gemini CLI 等具备 Python 与 FFmpeg 能力的助手中发送：

> 请读取项目里的 `reelcue/SKILL.md`，用 ReelCue 帮我给视频配乐。

## 如何验证开源候选版本

运行 `python scripts/release_candidate.py --snapshot`，在新目录中测试当前工作文件，包含尚未纳入版本管理的新增文件。正式验证请在干净检出中运行 `python scripts/release_candidate.py`。脚本核对 HEAD 中的受管文件，从该版本重建 Skill，再运行离线测试。快照通过只代表本地工作文件通过。候选清单排除了站点资源、录音和用户数据。

## 可选可视化伴侣：ReelCue Studio（v3.0.0）

如果你需要 24/32-bit 可视化多轨波形编辑、6 旋钮零差 DSP、5 套视频母带预设、本机 MCP 双向联调（`http://127.0.0.1:PORT/mcp`）与导出，可搭配 **ReelCue Studio**（早鸟一次性买断 **$5** 限前 500 席 / 原价 **$19**，无订阅费；支持免安装网页版 + `npx reelcue-bridge@3.0.0` 以及 Windows 客户端。Windows ZIP 未签名，仅手动更新。Mac 桌面版 v3 暂缓）：

### Studio 3.0.0 和本机桥接

[下载与激活](https://reelcue.cashcash.dev/download?lang=zh) · [首次使用指南](https://reelcue.cashcash.dev/guide?lang=zh) · [npm](https://www.npmjs.com/package/reelcue-bridge/v/3.0.0) · [Hugging Face 源码](https://huggingface.co/cashinmyhouse/ReelCue) · [隐私](https://reelcue.cashcash.dev/privacy) · [条款与退款](https://reelcue.cashcash.dev/terms#refunds)

Studio 授权同一时间可激活一台设备，可换机。老用户沿用原授权。先安装 Node.js 18+、Python 3.10+、FFmpeg 和 ffprobe，启动桥接后再登录网页版。把 PORT 换成实际显示的端口。MCP 需要私密 Bearer 请求头，重启后重新加载凭据。不要把令牌放入聊天或项目文件。试听与九轨演示使用示例素材，外部模型服务可能接收素材并另行收费。

[![ReelCue Studio 多轨编辑工作台](https://reelcue.cashcash.dev/assets/shot-tracks.png?v=3.0.0)](https://reelcue.cashcash.dev/)

[中文官网与 9 轨交互 Demo](https://reelcue.cashcash.dev/zh) · [曲风试听库](https://reelcue.cashcash.dev/library?lang=zh) · [Hugging Face 在线试玩](https://huggingface.co/spaces/cashinmyhouse/ReelCue-Studio) · [免安装网页工作台](https://reelcue.cashcash.dev/studio?lang=zh) · [Codex 与 OpenAI Sound](https://reelcue.cashcash.dev/codex-openai-sound-video-scoring) · [Remotion 导出](https://reelcue.cashcash.dev/remotion-video-scoring) · [本地 MCP 指南](https://reelcue.cashcash.dev/mcp-video-scoring) · [50% 终身联盟推广](https://reelcue.cashcash.dev/affiliates)

## 宣传片试看

画面由 [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) 制作，配乐、音效与混音由 ReelCue 完成。

| 观看 | 影片 | 画面来源 | 声音制作 |
|---|---|---|---|
| [<img src="examples/before-after.jpg" width="220" alt="静音与配乐对比">](https://bmz404.github.io/ReelCue/?film=before-after&lang=zh) | [静音 vs 配乐对比](https://bmz404.github.io/ReelCue/?film=before-after&lang=zh) · 23.20 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-1.jpg" width="220" alt="案例 1">](https://bmz404.github.io/ReelCue/?film=example-1&lang=zh) | [案例 1](https://bmz404.github.io/ReelCue/?film=example-1&lang=zh) · 26.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-2.jpg" width="220" alt="案例 2">](https://bmz404.github.io/ReelCue/?film=example-2&lang=zh) | [案例 2](https://bmz404.github.io/ReelCue/?film=example-2&lang=zh) · 36.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-3.jpg" width="220" alt="案例 3">](https://bmz404.github.io/ReelCue/?film=example-3&lang=zh) | [案例 3](https://bmz404.github.io/ReelCue/?film=example-3&lang=zh) · 38.40 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-4.jpg" width="220" alt="案例 4">](https://bmz404.github.io/ReelCue/?film=example-4&lang=zh) | [案例 4](https://bmz404.github.io/ReelCue/?film=example-4&lang=zh) · 32.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |

试听录音的使用范围见各曲目文件夹内的 license.md。视频及缩略图不适用 MIT 许可，详见 [examples/NOTICE.md](https://github.com/bmz404/ReelCue/blob/main/examples/NOTICE.md)。

## 实测环境、隐私与许可证

本版本已在 Windows 11 + Python 3.12 + FFmpeg 8.1（含 `rubberband`、`librosa`/`soxr_vhq`、`atempo` 路径）+ Remotion v4（`@remotion/media` 60 fps 与 `30000/1001` fps 无头渲染回读）实测通过。其他平台与客户端遵循同一标准命令行接口，尚未逐一穷举验证。

所有媒体处理脚本均在本地运行；机器检查（`audio_critic.py`）仅检验客观物理与统计特征，不能替代正式发布前的完整视听审片。ReelCue 自有代码与文档采用 [MIT License](LICENSE)，第三方素材、示例视频与用户原片各自适用原有条款。
