# ManjuGen — AI 漫剧批量生成器

> **ManjuGen**（漫剧生成器）是一个基于 ComfyUI 的 AI 漫剧（AI漫画/动画剧集）批量生成管线。  
> 从剧本配置到成片，全自动流水线：**写剧本 → 文生图(T2I) → 图生视频(I2V带音频) → 合并成片**。

---

## 📋 目录

- [效果展示](#效果展示)
- [管线流程](#管线流程)
- [硬件要求](#硬件要求)
- [软件依赖](#软件依赖)
- [ComfyUI 安装与配置](#comfyui-安装与配置)
- [模型下载](#模型下载)
- [工作流配置](#工作流配置)
- [使用方法](#使用方法)
- [配置文件格式](#配置文件格式)
- [提示词写作指南](#提示词写作指南)
- [项目文件结构](#项目文件结构)
- [常见问题](#常见问题)

---

## 效果展示

> *示例视频（仅供参考，AI生成质量有限）：`output/` 目录下可查看生成的样例。*

| 项目 | 说明 |
|------|------|
| 《数学家大战AI助教 v2》 | 14镜，~3分钟，数学系研究生被AI助教锁在实验室解谜的故事 |
| 《马诺求爱记》 | 8镜，~30秒，数学系呆瓜追爱记 |
| 《抬起头》 | 7镜，~1.5分钟，手机依赖症公益广告 |

---

## 管线流程

```
┌──────────┐    ┌──────────────┐    ┌──────────┐    ┌──────────┐
│ JSON配置  │───→│ T2I 文生图   │───→│ I2V 图生  │───→│ FFmpeg   │
│ (剧本分镜) │    │ Z-Image Turbo│    │ 视频+音频 │    │ 合并成片  │
└──────────┘    │ 1920×1088    │    │ LTX 2.3   │    │ final.mp4│
                 │ 6步采样      │    │ 1280×720  │    └──────────┘
                 └──────────────┘    │ 9步 + 音频 │
                                      └──────────┘
```

**阶段一：T2I（文生图）**
- 批量提交所有分镜的文生图任务到 ComfyUI
- 每张图 6 步采样，约 6-8 秒/张
- 分辨率：1920×1088

**阶段二：I2V（图生视频）**
- 批量提交所有图生视频任务（带音频）
- 每段视频 9 步蒸馏采样
- 分辨率：1280×720，含 AAC 音频输出
- 生成速度：约 1-2 分钟/秒视频（RTX 5090）

**阶段三：合并**
- 使用 FFmpeg 无损拼接所有视频片段

---

## 硬件要求

| 组件 | 最低要求 | 推荐配置 |
|------|---------|---------|
| GPU | RTX 3060 12GB | **RTX 5090** ✅（本项目测试配置） |
| 显存 | 12GB（仅T2I） | **24GB+**（运行22B LTX模型） |
| 内存 | 32GB | 64GB |
| 硬盘 | 50GB 可用空间 | 100GB+ SSD |
| 系统 | Windows 10/11 | Windows 11 |

> ⚠️ LTX 2.3 是 22B 参数模型，fp8 量化也需要大量显存。  
> RTX 3090/4090 (24GB) 可运行，但速度较慢。  
> 8GB 以下显存的显卡无法运行 I2V 阶段。

---

## 软件依赖

### 1. Python
```bash
Python ≥ 3.10
```

### 2. ComfyUI
本项目基于 ComfyUI 运行，使用其 HTTP API 提交任务。

### 3. FFmpeg
用于视频合并（可选，单镜视频可以不合并）。

### 4. Python 依赖（仅标准库）
脚本仅使用 Python 标准库（`json`, `urllib`, `subprocess`, `time`, `shutil`, `pathlib`），无需额外 pip 包。

---

## ComfyUI 安装与配置

### 第一步：安装 ComfyUI

推荐使用整合包（Windows）：

**方案 A：官方版**
```bash
git clone https://github.com/comfyanonymous/ComfyUI.git
cd ComfyUI
python main.py
```

**方案 B：Aki 整合包（本项目测试环境）**
测试路径：`F:\ComfyUI-aki`

下载地址：[ComfyUI-aki 整合包](https://www.bilibili.com/read/cv31769753/)（B站UP主）

### 第二步：安装自定义节点

本项目需要以下自定义节点：

#### 必须节点
| 节点 | 用途 | 安装方式 |
|------|------|---------|
| **ComfyUI-LTXVideo** | LTX 2.3 视频生成 | 通过 ComfyUI Manager 搜索安装 |
| **VHS (Video Helper Suite)** | 视频输出 | 通过 ComfyUI Manager 搜索安装 |

#### LTXVideo 子模块
LTXVideo 节点需要以下子模块（脚本会自动处理）：
- `LTXAVTextEncoderLoader` — 视频文本编码器加载
- `LTXVAudioVAELoader` — 音频VAE加载
- `LTXVPreprocess` / `LTXVConditioning` / `LTXVConcatAVLatent` / `LTXVSeparateAVLatent` / `LTXVTiledVAEDecode` / `LTXVAudioVAEDecode` / `EmptyLTXVLatentVideo` / `LTXVEmptyLatentAudio` / `LTXVImgToVideoConditionOnly` — LTX视频处理全流程节点

#### 可选节点
| 节点 | 用途 | 安装方式 |
|------|------|---------|
| ComfyUI Manager | 节点管理和模型下载 | 推荐安装 |

### 第三步：确认工作流

本脚本**不依赖外部工作流文件**，所有管线通过代码直接构建 API prompt 提交。  
但需要在 ComfyUI 的 `models/` 目录下放置正确的模型文件（见下文）。

### 第四步：启动 ComfyUI

```bash
# 确保在 ComfyUI 根目录
python main.py --listen 0.0.0.0
```

默认地址：`http://127.0.0.1:8188`  
本脚本使用此地址调用 API。

---

## 模型下载

模型文件需要放置在 ComfyUI 的 `models/` 目录下。

### T2I 模型（文生图）

| 模型文件 | 放置路径 | 下载来源 |
|---------|---------|---------|
| `z_image_turbo_bf16.safetensors` | `models/unet/` | [HuggingFace: Z-Image Turbo](https://huggingface.co/Kijai/Z-Image-Turbo-fp16) |
| `qwen_3_4b.safetensors` | `models/clip/` | [HuggingFace: Qwen3-4B CLIP](https://huggingface.co/Kijai/Lumina2-CLIP) |
| `ae.safetensors` | `models/vae/` | [HuggingFace: Lumina2 VAE](https://huggingface.co/Kijai/Lumina2-models) |

### I2V 模型（图生视频）

| 模型文件 | 放置路径 | 下载来源 |
|---------|---------|---------|
| `ltx-2.3-22b-distilled-fp8.safetensors` | `models/checkpoints/` | [HuggingFace: LTX 2.3 fp8](https://huggingface.co/Kijai/LTX-Video-fp16) |
| `gemma_3_12B_it_fp4_mixed.safetensors` | `models/clip/` | [HuggingFace: Gemma3 12B fp4](https://huggingface.co/Kijai/LTX-Video-models) |
| `ae.safetensors` | `models/vae/` | 与 T2I 共用同一 VAE |
| `ltxv_audio_vae.safetensors` | `models/vae/` | [HuggingFace: LTX Audio VAE](https://huggingface.co/Lightricks/LTX-Video) |

> 注：LLM 文本编码器 `gemma_3_12B_it_fp4_mixed.safetensors` 较大（~7GB），请确保硬盘空间充足。

### FFmpeg

FFmpeg 需要放置在 ComfyUI 目录下或系统 PATH 中。  
本项目测试路径：`F:\ComfyUI-aki\.ext\Library\bin\ffmpeg.exe`  
未找到时会使用系统 `ffmpeg` 命令。

---

## 工作流配置

### ComfyUI 模型目录结构

```
ComfyUI/
├── models/
│   ├── checkpoints/
│   │   └── ltx-2.3-22b-distilled-fp8.safetensors  ← LTX 2.3 主模型
│   ├── unet/
│   │   └── z_image_turbo_bf16.safetensors          ← Z-Image Turbo
│   ├── clip/
│   │   ├── qwen_3_4b.safetensors                    ← T2I CLIP
│   │   └── gemma_3_12B_it_fp4_mixed.safetensors    ← I2V 文本编码器
│   └── vae/
│       ├── ae.safetensors                           ← 共用 VAE
│       └── ltxv_audio_vae.safetensors               ← 音频 VAE
└── input/                                           ← 脚本会临时复制图片至此
```

### 管线参数速查

| 参数 | T2I | I2V |
|------|-----|-----|
| 分辨率 | 1920×1088 | 1280×720 |
| 采样步数 | 6 | 9（蒸馏） |
| CFG | 1.0 | 1.0 |
| 采样器 | dpmpp_2m_sde_gpu | euler |
| 调度器 | simple | (手动Sigma) |
| Shift | 3.0 (AuraFlow) | - |

### 修改脚本中的路径

如果 ComfyUI 安装在不同路径，需要修改 `batch_gen_v4.py` 中的常量：

```python
# 你只需要修改这两行
COMFY_URL = "http://127.0.0.1:8188"        # ComfyUI 地址
INPUT_DIR = Path(r"F:\ComfyUI-aki\ComfyUI\input")  # 你的 ComfyUI input 路径
FFMPEG = r"F:\ComfyUI-aki\.ext\Library\bin\ffmpeg.exe"  # FFmpeg 路径
```

---

## 使用方法

### 0. 确保 ComfyUI 正在运行

```bash
# 确认 ComfyUI API 可用
curl http://127.0.0.1:8188/
```

### 1. 创建配置文件

参考 [配置文件格式](#配置文件格式) 编写你的剧本。

### 2. 运行生成

```bash
# 预览（只看分镜列表和总时长，不生成）
python batch_gen_v4.py my_config.json --dry-run

# 正式生成
python batch_gen_v4.py my_config.json
```

### 3. 获取输出

生成的文件保存在配置中 `output_dir` 指定的目录：
- `S01_xxx.mp4` 等单镜视频（带音频）
- `final.mp4` 合并后的完整视频
- `S01_xxx.png` 等 T2I 原图

---

## 配置文件格式

```json
{
  "output_dir": "C:/path/to/output/my_project",
  "merge_output": "final.mp4",
  "neg_prompt": "low quality, worst quality, blurry, distorted...",
  "character_desc": "1boy, 角色外貌描述（自动注入所有提示词）",
  "shots": [
    {
      "scene": "S01_scene_name",
      "seed": 100,
      "frames": 241,
      "fps": 24,
      "t2i_prompt": "文生图提示词（场景+角色姿势+光照+道具）",
      "i2v_prompt": "图生视频提示词（序列动作描述，见下方提示词指南）"
    }
  ]
}
```

### 字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| `output_dir` | ✅ | 输出目录（绝对路径） |
| `merge_output` | 可选 | 合并后的文件名，不填则不合并 |
| `neg_prompt` | ✅ | 通用负面提示词 |
| `character_desc` | 可选 | 角色外貌描述，自动拼接到所有 t2i_prompt 和 i2v_prompt 前 |
| `shots` | ✅ | 分镜数组 |
| ├─ `scene` | ✅ | 场景标识（用于文件名：S01_name.mp4） |
| ├─ `seed` | ✅ | 随机种子（T2I 用此值，I2V 用此值+1） |
| ├─ `frames` | ✅ | 视频帧数（24fps下，帧数÷24 = 秒数） |
| ├─ `fps` | ✅ | 帧率（固定24） |
| ├─ `t2i_prompt` | ✅ | 文生图提示词 |
| └─ `i2v_prompt` | ✅ | 图生视频提示词 |

### 帧数参考

| 时长 | 帧数 | 适用场景 |
|-----|------|---------|
| 3秒 | 73 | 快速转场、反应镜头 |
| 5秒 | 121 | 短动作 |
| 8秒 | 193 | 常规场景 |
| 10秒 | 241 | 中等叙述 |
| 12秒 | 289 | 复杂场景 |
| 14秒 | 337 | 关键情节 |
| 15秒+ | 361-409 | 情绪收尾镜头 |

### 完整示例

参见项目中的 `example-config.json`。

---

## 提示词写作指南

### ⚠️ 核心原则（重要！）

AI 视频模型（LTX 2.3）**不能清晰呈现**：
- ❌ 内心戏："他意识到""他恍然大悟""他感动"
- ❌ 微表情："复杂的表情""若有所思"
- ❌ 屏幕文字：字幕、UI文字、对话框（AI生成文字模糊）

AI 视频模型**能做好的**：
- ✅ 大肢体动作：站起来、坐下、走、扔东西、拍桌
- ✅ 道具状态变化：白板内容填充、抽屉开合、屏幕内容切换
- ✅ 环境和光照变化
- ✅ 单一角色在固定场景中的简单连续动作

### T2I 提示词公式

```
[位置], [角色动作/姿势], [场景详细描述], [关键道具], [光照氛围], [风格标签]
```

**好例子：**
```
"sitting at a desk in a dim university lab late at night, large whiteboard covered in dense math equations behind him, laptop open with code editor, coffee mug, warm desk lamp, tired but focused, realistic cinematic"
```

### I2V 提示词公式

只写观众能亲眼看到的动作。每镜写 3-6 个连续动作：

```
"Medium shot. 他站起来走到白板前. 他拿起粉笔写了几行. 他停下来后退看了看. 他擦掉一部分重写. 他越写越快. 最后他画了个圈, 把粉笔扔到托盘上."
```

**好例子：**
```
"Medium shot close on him at the laptop. His fingers fly across the keyboard, typing code. He finishes a block and immediately alt-tabs to another window. He reads something, backspaces, and rewrites. He runs the code. A progress bar appears: 30%, 45%, 67%. He leans back slightly, eyes fixed on the progress."
```

**坏例子：**
```
"He realizes the AI has been learning from him all along."
"屏幕上的文字显示'你通过了考验'"
```

### 道具驱动剧情

| 剧情推进 → | 物理体现 → |
|-----------|-----------|
| 在解决问题 | 白板上的方程越来越多 |
| 时间流逝 | 窗外的光线变化、咖啡杯空了 |
| 出大事了 | 屏幕内容异常、灯光闪烁 |
| 解出来了 | 扔粉笔、后退叉腰看白板 |
| 新的进展 | 抽屉弹开、新道具出现 |
| 情绪转变 | 放下手机、抬头看向窗外 |

---

## 项目文件结构

```
manju-gen-repo/
├── README.md                        ← 本文件
├── batch_gen_v4.py                  ← 批量生成脚本（核心）
├── example-config.json              ← 配置示例（14镜故事）
├── workflows/                       ← ComfyUI 工作流文件
│   └── manju_t2i_lumina.json        ← T2I工作流（参考）
│   └── manju_i2v_ltx.json           ← I2V工作流（参考）
├── models/
│   └── model_list.txt               ← 模型清单
├── .gitignore
└── LICENSE
```

---

## 常见问题

### Q: ComfyUI 连接不上
确保 ComfyUI 正在运行且地址正确。默认地址为 `http://127.0.0.1:8188`。

### Q: 视频生成很慢
- LTX 2.3 是 22B 模型，对显存和算力要求极高
- RTX 5090 每段视频约 1-2 分钟/秒
- 低端显卡可能无法运行 I2V 阶段

### Q: 生成的视频质量不理想
- AI 视频生成技术目前仍有限制，尤其面部表情和文字渲染
- 建议按本 README 中的提示词指南优化提示词
- 增加帧数可以让动作更平滑

### Q: 报错 "No module named 'xxx'"
脚本仅使用 Python 标准库，无需额外安装。如果报错可能是 Python 环境问题。

### Q: 视频没有声音
确保 LTX 音频 VAE（`ltxv_audio_vae.safetensors`）已放置正确。  
如果不需要音频，可以从 `batch_gen_v4.py` 的 I2V 管线中移除音频相关节点。

### Q: 合并视频时报 FFmpeg 错误
检查 `batch_gen_v4.py` 中的 `FFMPEG` 路径是否正确。  
也可以手动合并：
```bash
ffmpeg -f concat -safe 0 -i concat.txt -c copy output.mp4 -y
```

---

## License

MIT
