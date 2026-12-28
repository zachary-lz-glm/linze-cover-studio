# 本机工具和开源方案的取舍

2026-12-28 在 Apple Silicon 上核对。版本号为本机验证版本或下表明示的仓库记录。软件许可、模型权重、字体、伴奏和发布权分开确认。这里只记录选型证据，不据此推定素材可商用。

## 现在可以调用

| 任务 | 已验证的工具 | 使用边界 |
|---|---|---|
| 分离人声组与乐器 | [Demucs](https://github.com/facebookresearch/demucs) 4.0.1，MIT。分离环境加载本机 HTDemucs | 原仓已归档。先沿用已跑通的权重，归档不等于失效。不能把两位现场歌手或伴奏垫音自动当成互相独立的麦 |
| 校音与复听 | [Parselmouth](https://github.com/YannickJadoul/Parselmouth) 0.4.7，GPLv3，调用 Praat。[librosa](https://github.com/librosa/librosa) 1.0.1，ISC，独立的 [pYIN 基频估计](https://librosa.org/doc/dev/auto_tutorials/01-intro/03-f0.html) | Praat 做原有局部处理，pYIN 走 review 环境，只复核单声线。两种方法都可能误判。先按同一元音、可靠帧和谐波间距判断，绝不据参考自动换音 |
| 人像与构图 | macOS Vision（系统能力），[OpenCV](https://github.com/opencv/opencv) 5.1.0.95 与 [MediaPipe](https://github.com/google-ai-edge/mediapipe) 1.5.0，两项目代码为 Apache-2.0 | Vision 取时码和框，OpenCV 取候选局部，[Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker/python) 用本机已有任务模型辅助检查。只回传数值，不输出人脸库。张口与眨眼是线索，话筒遮挡会误判 |
| 字幕与引句 | [pysubs2](https://pysubs2.readthedocs.io/en/latest/) 1.9.1，[MIT](https://github.com/tkarabela/pysubs2) | 对 SRT、ASS、SSA、VTT 做时序和短句检查。说明文字按成片实际发声复核。字幕匹配不证明歌手身份和最终文件一致 |
| 播放响度与成片核验 | [pyloudnorm](https://github.com/csteinmetz1/pyloudnorm) 测量，[FFmpeg](https://ffmpeg.org/ffmpeg-filters.html#ebur128-1) 解码、测真峰、核时间、封装 | 两版对听使用相同有效片段、音量基准和淡入淡出。不同构建支持的编解码器和许可证可能不同 |

## 调研后保留为备选

- [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) 的代码采用 MIT，提供多类模型与 MPS、CoreML 选项。GitHub 有 [0.49.2 发行记录](https://github.com/nomadkaraoke/python-audio-separator/releases/tag/v0.49.2)。仅在现有分离明显漏乐器、吞气口时，另开环境小段盲比。不要静默联网下载模型。
- [torchcrepe](https://github.com/maxrmorrison/torchcrepe) 的 MIT 实现可作第三种音高证据。先用已有缓存和周期性提示，别把低置信度气声校平。[Pedalboard](https://github.com/spotify/pedalboard) 有 [0.9.26 发行记录](https://github.com/spotify/pedalboard/releases/tag/v0.9.26)，GPL-3.0。需要外部音频效果器或宿主自动化再引入。前述两个项目未作为本轮默认运行依赖。
- [WhisperX](https://github.com/m-bain/whisperX) 适合语音时码初定位，唱歌拖音、重叠、现场改词不交给它定稿。[GFPGAN](https://github.com/TencentARC/GFPGAN) 做人脸修复时可能改变细节。本人要求保留真实眼型、轮廓和表情，默认不走人脸重建。
- [Humanizer-zh](https://github.com/op7418/Humanizer-zh) 与 [stop-slop-zh](https://github.com/Fengsh0923/stop-slop-zh) 可以辅助查套话。实际拿否决过的动作解说稿跑本机 human-writing 检查器，通用规则未命中。故加一层翻唱专用检查，并保留人工读稿。只借鉴 [xhs-notes-skill](https://github.com/azlll/xhs-notes-skill) 的平台字段和风险检查。它主攻图文，标题噱头和评论钩子不作为唱歌帖默认项。[灵造](https://github.com/atian-create/lingzao-skill) 的内容研究流程可参考，联网接口、密钥与积分不作默认依赖。未安装这些新文案插件。

## 为什么值得保留人工判断

不同算法可能同时误判八度，交叉验证谐波、复听和有声帧后仍存疑就保留原声。没有一种检测器能代替听审。通过结构与引句检查也不代表使用者已经认可文案。

分享版的跨平台选帧使用 [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)，只给出脸框与检测置信度。显示文字使用 [Noto Sans SC](https://github.com/google/fonts/tree/main/ofl/notosanssc)。语言环境、媒体编解码和字体不同会改变处理结果，详见[安装与迁移](installation.md)。
