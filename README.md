# ComfyUI-H3-AudioDuration

面向 MiniMax H3 / Seed-VC 等工作流的音频时长工具集：把音频（或音频文件路径）换算成**秒数（FLOAT）**和**帧数（INT）**，可直接接到 H3 的 `length` / `Duration` 输入端；附带演唱区间检测和 17 帧网格对齐。

节点目录分类：`MiniMax H3/Audio`。

---

## 效果与接线示例

下图为最常用的「音频时长 (FLOAT)」节点接法：左侧音频加载节点把 `audio` 接到时长节点，时长节点输出 `duration`（秒）、`frames`（帧数）、`report`（文字报告）；原始 `audio` 仍可继续接到下游语音替换节点。

![音频时长节点接线示例](docs/usage-audio-duration.png)

### 按图操作步骤

1. **加载音频**：用音频加载节点（图中「歌唱节奏 / 选择文件上传」）选好 mp3/wav，输出 `audio`。
2. **接入时长节点**：把加载节点的 `audio` 连线到「音频时长 (FLOAT)」节点的 `audio` 输入。
3. **设置裁剪与帧率**：
   - `trim_head`：从开头扣掉多少秒（去掉 mp3 自带的气口 / 留白），默认 `0.00`。
   - `trim_tail`：从结尾扣掉多少秒，默认 `0.00`。
   - `fps`：换算帧数用的帧率，默认 `24`。
4. **读取输出**：
   - `duration`：有效时长（秒，FLOAT），可接下游 `Duration` / `length`。
   - `frames`：按 `fps` 折算后的帧数（INT）。
   - `report`：一段文字报告，便于核对原始时长、采样率、裁剪量与最终帧数。
5. **接下游**：`audio` 本身不受影响，可继续连到语音替换 / 后续生成节点（如图中的 Seed-VC Voice Swap）。

---

## 节点清单

| 节点显示名 | 内部类名 | 输入 | 输出 | 作用 |
|---|---|---|---|---|
| 音频时长 (FLOAT) | `H3AudioDuration` | `audio`(AUDIO)，可选 `trim_head`、`trim_tail`、`fps` | `duration`(FLOAT)、`frames`(INT)、`report`(STRING) | 音频对象 → 秒数，可剪头尾静音 |
| 音频文件时长 (路径) | `H3AudioFileDuration` | `path`(STRING)，可选 `fps` | `duration`(FLOAT)、`frames`(INT)、`report`(STRING) | 不经过音频对象，直接读文件路径取时长 |
| 音频有效演唱区间 | `H3AudioSingSpan` | `audio`(AUDIO)、`threshold_db`，可选 `pad`、`fps` | `start`、`end`、`span`(FLOAT)、`frames`(INT)、`report`(STRING) | 按 RMS 电平去静音，找出真正有人声的起止区间 |
| 时长对齐 17 帧网格 | `H3DurationAlign` | `duration`(FLOAT)，可选 `fps`、`block`、`offset` | `aligned_seconds`(FLOAT)、`frames`(INT)、`report`(STRING) | 预览 H3 帧数取整后真正会渲出来的秒数 |

### 1. 音频时长 (FLOAT)

- **输入**
  - `audio`：ComfyUI 的 AUDIO 对象（含 `waveform` 与 `sample_rate`）。
  - `trim_head` / `trim_tail`：首尾各裁掉多少秒，范围 `0 ~ 600`，步进 `0.01`。
  - `fps`：帧数换算帧率，范围 `1 ~ 120`，默认 `24`。
- **输出**
  - `duration`：`总时长 - trim_head - trim_tail`，保留 4 位小数。
  - `frames`：`round(有效秒数 × fps)`。
  - `report`：形如 `file=13.000s sr=44100Hz trim=-0.00-0.00 effective=13.000s frames@24=312`。

### 2. 音频文件时长 (路径)

- **输入**
  - `path`：音频文件路径。支持绝对路径，也支持 `ComfyUI/input` 下的相对路径。
  - `fps`：帧数换算帧率，默认 `24`。
- **说明**：优先用 `soundfile` 读取，失败后用 `av` 兜底；两者都读不到会直接报错，不猜时长。

### 3. 音频有效演唱区间

- **输入**
  - `audio`：AUDIO 对象。
  - `threshold_db`：低于该电平算静音，默认 `-40 dB`，干声素材够用；范围 `-80 ~ 0`。
  - `pad`：在检测到的首尾各向外留多少秒余量，默认 `0.0`。
  - `fps`：帧数换算帧率，默认 `24`。
- **输出**
  - `start` / `end`：有声段起止秒数。
  - `span`：有效演唱跨度（秒）。
  - `frames`：按 `span` 折算的帧数。
  - `report`：含阈值、文件总时长、演唱区间、头尾静音长度。
- **适用场景**：判断 mp3 的「文件长度」和「实际该唱的长度」差多少，避免把首尾静音也算进生成时长。

### 4. 时长对齐 17 帧网格

- **输入**
  - `duration`：想设定的秒数，默认 `11.43`。
  - `fps`：帧率，默认 `24`。
  - `block`：网格块大小，默认 `17`（H3 的帧网格）。
  - `offset`：网格偏移，默认 `5`。
- **输出**
  - `aligned_seconds`：对齐到网格后真正渲出来的秒数。
  - `frames`：对齐后的帧数。
  - `report`：记录输入秒数 → 原始取整帧数 → 对齐帧数 → 最终秒数及偏差。
- **说明**：H3 会按帧网格取整，填 `11.43` 不代表真出 `11.43`；用这个节点先预览实际时长。

---

## 安装

1. 把本目录放到 ComfyUI 的 `custom_nodes/` 下。
2. 安装依赖（节点核心计算用 `numpy`；读文件时长可选 `soundfile` / `av`）：

```bash
pip install numpy soundfile av
```

3. 重启 ComfyUI，在节点菜单 `MiniMax H3/Audio` 下即可找到上述节点。

## 测试

不依赖 ComfyUI 包，可单独运行：

```bash
python tests/test_audio_duration.py
```
