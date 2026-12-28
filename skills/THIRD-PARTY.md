# 版本与来源

林泽翻唱工作室 4.4。转载时请保留组件原有声明。这里列出软件与配套文件的来源，未授予任何音视频、字体以外的品牌、歌曲、肖像或平台发布权限。

## 分享包随附

- [Noto Sans SC 可变字体](https://github.com/google/fonts/tree/main/ofl/notosanssc) 原文件随包保留，文件名为 NotoSansSC.ttf。Copyright 2014–2021 Adobe。SIL Open Font License 1.1 全文见 `linze-cover-studio/assets/OFL.txt`。
- [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) 的 face_detection_yunet_2023mar.onnx 原文件随包保留，文件名为 yunet.onnx。Copyright (c) 2020 Shiqi Yu。MIT 全文见 `linze-cover-studio/assets/yunet-LICENSE.txt`。

- 另附 assets/vendor 内的 [PySceneDetect](https://github.com/Breakthrough/PySceneDetect) 0.7.4（BSD 3-Clause）、[NARA-WPE](https://github.com/fgnt/nara_wpe) 0.0.11（MIT）、[TinyTag](https://github.com/tinytag/tinytag) 2.3.4（MIT）、click、platformdirs、colorama 和 tqdm 原始 Python wheel，许可与署名在各 wheel 的 dist-info 内。这里直接读取纯 Python 包，不向系统安装。只使用 NARA 的 NumPy WPE 函数，不运行其命令行、训练或额外后端。
- [PP-HumanSeg](https://huggingface.co/opencv/opencv_zoo/tree/main/models/human_segmentation_pphumanseg) 浮点 ONNX 模型及许可原文 PPHumanSeg-LICENSE.txt（Apache-2.0）。配套的 [go-music-dl](https://github.com/guohuiyuan/go-music-dl/tree/4c9828b583ccb2403e7e487e3462363b3ceb603a) 是 AGPL-3.0 的独立完整源码存档，含其原始授权与第三方声明。工作室仅读本地索引格式，不启动或链接上游服务。所有新增上游包的原始来源与完整性摘要见 assets/vendor/manifest.json。

## 首次安装使用的上游文件

- [uv 0.12.13](https://pypi.org/project/uv/0.12.13/) 一个平台一套校验值。[uv 的 Python 发行版](https://docs.astral.sh/uv/concepts/python-versions/)提供独立的 CPython 3.12.14 与 3.11.16，不改系统 Python。
- [FFmpeg 与 ffprobe](https://github.com/zackees/ffmpeg_bins/tree/main/v8.0) 按平台读取静态包。目录名 v8.0 不能代表实际二进制版本，运行 doctor 查看结果。Apple 芯片包中 ffmpeg 实测为 7.0，含 libx264。[FFmpeg 组件与许可](https://ffmpeg.org/legal.html)随编译选项而异。
- [Meta Demucs](https://github.com/facebookresearch/demucs) 4.0.1 和 [HTDemucs 955717e8](https://github.com/facebookresearch/demucs/blob/main/demucs/remote/files.txt)，PyTorch、torchaudio 2.5.1。仅用本地已校验权重。原仓已归档。
- [Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) 使用官方 float16 版本 1。本地数值用于复看，不保存人脸库。Apple Vision 为可选系统功能。
- 依赖来源、精确版本和摘要见 `linze-cover-studio/scripts/locks/`。分离环境使用 [PyTorch CPU 发行版](https://pytorch.org/get-started/previous-versions/)。分离以外的工具包括 [Parselmouth](https://github.com/YannickJadoul/Parselmouth)、[librosa](https://librosa.org/)、[MediaPipe](https://github.com/google-ai-edge/mediapipe) 与 [pysubs2](https://pysubs2.readthedocs.io/)。第三方组件沿用各自条款。
- 普通分享 ZIP 不附本节需另行安装的依赖。已预热的离线缓存仅供本机恢复，不作为公开发行包。各软件、模型和素材的使用范围单独核对。未提供任何商业授权保证。

安装会验证各下载项的 SHA-256。包内清单用于检查完整性，不替代可信来源或数字签名。

## Mac 增强组件与个人离线备份

公开版使用 --studio 从固定上游取件并在本机构建，不运行系统安装程序。完整源码、依赖和版本摘要见 scripts/locks。原版 macOS 安装器仅在个人恢复包留档。专用宿主运行在独立进程中，控制 API 只用本机回环连接。原始源码、许可及上游出处随个人包保留。源码声明 AGPL-3.0-or-later，特定 OpenVPI 声码器权重另附 CC BY-NC-SA 4.0 声明。查看 [官方说明](https://github.com/YuFeng926/OpenTune/blob/8b2f7497b4f7cdeb6f56273d5af99314cdb3716b/Installer/NOTICE.md)。原始程序与模型不作为付费内容或一般分享附件。

Smule Renaissance Small 源码与权重、torchfcpe、torchcrepe 发行包、Signalsmith Stretch 和 Linear 的头文件与声明见 `scripts/locks/vocal-assets.json`。Node.js 的声明与 OpenTune 文档随专用宿主保留。宿主通过源码编译，并在构建层处理 Apple 编译器类型转换与单数字撤销编号，具体见 `scripts/opentune_build.py`。私人工程和演唱数据不在恢复包里。

[GPUPixel](https://github.com/pixpark/gpupixel) 项目采用 Apache-2.0，许可原文见 assets/beauty/GPUPixel-LICENSE.txt。Mac 完整安装直接从发布方取得 [1.3.1 原件](https://github.com/pixpark/gpupixel/releases/tag/v1.3.1) 和 [MediaPipe 姿态模型](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker)。固定地址和摘要在 scripts/picture_setup.py。第三方模型及 SDK 的适用范围另计。未使用商业美颜 SDK 或授权文件。

公开版附构建和适配代码。工程以外的授权请逐项核对上游条款。使用 OpenTune 前尤其注意其专用声码器的非商业限制。
