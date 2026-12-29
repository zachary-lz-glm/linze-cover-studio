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

## 完整安装的声音工具

[录音棚级路径](studio.md)保留基础分轨混音。Apple 芯片 Mac 上用 `--studio` 按摘要获取以下原件和编译依赖。官方程序、模型和实际工程分开保留。默认只在本机调用。

- [OpenTune](https://github.com/YuFeng926/OpenTune/tree/8b2f7497b4f7cdeb6f56273d5af99314cdb3716b) 的 [官方 MCP](https://github.com/YuFeng926/OpenTune/blob/8b2f7497b4f7cdeb6f56273d5af99314cdb3716b/Integrations/opentune-mcp/README.md) 和本机独立宿主实测导入、预演、改音、撤销、恢复、保存、重开、导出。原安装包只留档。Apple Silicon 专用宿主单独编译，开控制接口，外部兼容层处理编译类型和首九条撤销记录，未改变音频算法。应用和 [OpenVPI 声码器](https://github.com/YuFeng926/OpenTune/blob/8b2f7497b4f7cdeb6f56273d5af99314cdb3716b/Installer/NOTICE.md)各有许可，个人离线包不作为对外分发件。
- [Smule Renaissance Small](https://github.com/smulelabs/smule-renaissance) 与[原权重](https://huggingface.co/smulelabs/Smule-Renaissance-Small)提供修复候选。输出会重建音色细节，默认只混回一部分。原声中置、侧声和配器均有对照。
- [FCPE](https://github.com/CNChTu/FCPE) 协助保护换声，[TorchCREPE](https://github.com/maxrmorrison/torchcrepe) 独立抽查修复对音高的影响。二者的报告仅针对同一人声轨。伴奏和残余扩声都会造成误判。
- [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch) 配合 [Linear](https://github.com/Signalsmith-Audio/linear) 独立试算短元音。双声道共享控制点，测量延时并回写选区。检测分数只用于筛查，声音由同响度复听判断。

## 调研后保留为备选

- [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) 的代码采用 MIT，提供多类模型与 MPS、CoreML 选项。GitHub 有 [0.49.2 发行记录](https://github.com/nomadkaraoke/python-audio-separator/releases/tag/v0.49.2)。仅在现有分离明显漏乐器、吞气口时，另开环境小段盲比。不要静默联网下载模型。
- [torchcrepe](https://github.com/maxrmorrison/torchcrepe) 的 MIT 实现可作第三种音高证据。先用已有缓存和周期性提示，别把低置信度气声校平。[Pedalboard](https://github.com/spotify/pedalboard) 有 [0.9.26 发行记录](https://github.com/spotify/pedalboard/releases/tag/v0.9.26)，GPL-3.0。需要外部音频效果器或宿主自动化再引入。前述两个项目未作为本轮默认运行依赖。
- [WhisperX](https://github.com/m-bain/whisperX) 适合语音时码初定位，唱歌拖音、重叠、现场改词不交给它定稿。[GFPGAN](https://github.com/TencentARC/GFPGAN) 做人脸修复时可能改变细节。本人要求保留真实眼型、轮廓和表情，默认不走人脸重建。
- [Humanizer-zh](https://github.com/op7418/Humanizer-zh) 与 [stop-slop-zh](https://github.com/Fengsh0923/stop-slop-zh) 可以辅助查套话。实际拿否决过的动作解说稿跑本机 human-writing 检查器，通用规则未命中。故加一层翻唱专用检查，并保留人工读稿。只借鉴 [xhs-notes-skill](https://github.com/azlll/xhs-notes-skill) 的平台字段和风险检查。它主攻图文，标题噱头和评论钩子不作为唱歌帖默认项。[灵造](https://github.com/atian-create/lingzao-skill) 的内容研究流程可参考，联网接口、密钥与积分不作默认依赖。未安装这些新文案插件。

## 为什么值得保留人工判断

不同算法可能同时误判八度，交叉验证谐波、复听和有声帧后仍存疑就保留原声。没有一种检测器能代替听审。通过结构与引句检查也不代表使用者已经认可文案。

分享版的跨平台选帧使用 [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)，只给出脸框与检测置信度。显示文字使用 [Noto Sans SC](https://github.com/google/fonts/tree/main/ofl/notosanssc)。语言环境、媒体编解码和字体不同会改变处理结果，详见[安装与迁移](installation.md)。

## 随包工具与复现方式

[一键制作](onecut.md)用脚本串联这些组件。原始 wheel、上游源码存档、模型及许可均在 assets/vendor 下，文件清单固定版本、来源、字节数和 SHA-256。先跑 doctor 检查完整性，再用 selftest 运行各组件。上游文件独立留存，改动在工作室适配层完成。

| 环节 | 实际调用 | 使用边界 |
|---|---|---|
| 曲库 | [TinyTag](https://pypi.org/project/tinytag/) 2.3.4、[go-music-dl 本地索引](https://github.com/guohuiyuan/go-music-dl/blob/4c9828b583ccb2403e7e487e3462363b3ceb603a/internal/web/local_music_index.go) | 附带 go-music-dl 的完整上游源码存档。适配只读 local_music_index，未启动服务或获取平台音频。曲库根和索引由使用者明确指定。 |
| 原版对听 | 现有 librosa 环境做[动态时间规整](https://librosa.org/doc-playground/latest/auto_examples/plot_music_sync.html) | 先按音乐上下文找重复段，人声再复核。去掉自动纠音路径，时间对应只用于提示复听。 |
| 场地反射 | [NARA-WPE](https://github.com/fgnt/nara_wpe) 0.0.11 的 NumPy 实现 | 设计用途是远场语音，唱歌持续音易受损。只在分离人声试并行混合，保留旁路。整段听到音色变化才决定取舍。 |
| 景别与舞台 | [PySceneDetect](https://www.scenedetect.com/docs/latest/api/detectors.html) 0.7.4 的 AdaptiveDetector、[PP-HumanSeg](https://huggingface.co/opencv/opencv_zoo/blob/main/models/human_segmentation_pphumanseg/README.md) 2023mar 浮点模型 | 不跨原片硬切追人。多人、跟丢、肤色与背景相近时回查。模型只提供近似遮罩，不代表人像身份、动作语义或每个指尖都已保护。 |

## 4.4 人像与镜头

- [GPUPixel 1.3.1](https://github.com/pixpark/gpupixel/releases/tag/v1.3.1) 的 Mac 归档原样校验保留在 picture 下。配套进程只调用 BeautyFaceFilter，回传的像素差分经过工作室自己的皮肤、器官、遮挡和时序保护。没有启用瘦脸、大眼或第三方人脸识别模块。平台与实际架构以本机校验为准。
- [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) 保护面部区域，[Pose Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker) 提供肩、腕和足部参考。工作室的运镜程序计算整段取景路径，处理器不会生成身体或替换人脸。
- [Wink](https://wink.cn/) 的分区补光思路和 [PixelFree](https://github.com/uu-code007/PixelFreeEffects) 的独立 SDK 授权提示用于选型。没有附带它们的商业程序、滤镜、模型或授权文件，也不需要它们的账号。

## 4.5 演唱现场

- [Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) 的 [MobileNetV3 浮点模型](https://github.com/PeterL1n/RobustVideoMatting/releases/tag/v1.0.0) 按原件校验。完整安装用独立的 ONNX Runtime 进程传递相邻帧状态。整幅自然调色不需要分区模型。RVM 只在需要连续分区的选项中使用，PP-HumanSeg 保留给兼容模式。模型不识别身份，不提供商业授权保证。
- [AutoFlip](https://research.google/blog/autoflip-an-open-source-framework-for-intelligent-video-reframing/) 提供按场景区分静止与平滑跟拍的参考。实际运镜由本地代码结合乐句、手势、视线和机位规划，未引入整套框架。
- [马善政楷书和 Noto Serif SC](https://github.com/google/fonts/tree/d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl) 保留原始字体和 OFL 文件。分别用于短标题、短句和封面。排字前核对文字和时码。
- [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) 仍只作为对照。远距离的脸、持麦与发丝在连续放大中容易改变，未加入默认流程。原片局部反差处理有幅度上限，不合成五官。
