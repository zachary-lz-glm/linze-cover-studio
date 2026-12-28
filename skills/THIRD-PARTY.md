# 版本与来源

林泽翻唱工作室 4.1。转载时请保留组件原有声明。这里列出软件与配套文件的来源，未授予任何音视频、字体以外的品牌、歌曲、肖像或平台发布权限。

## 分享包随附

- [Noto Sans SC 可变字体](https://github.com/google/fonts/tree/main/ofl/notosanssc) 原文件随包保留，文件名为 NotoSansSC.ttf。Copyright 2014–2021 Adobe。SIL Open Font License 1.1 全文见 `linze-cover-studio/assets/OFL.txt`。
- [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) 的 face_detection_yunet_2023mar.onnx 原文件随包保留，文件名为 yunet.onnx。Copyright (c) 2020 Shiqi Yu。MIT 全文见 `linze-cover-studio/assets/yunet-LICENSE.txt`。

## 首次安装使用的上游文件

- [uv 0.12.13](https://pypi.org/project/uv/0.12.13/) 一个平台一套校验值。[uv 的 Python 发行版](https://docs.astral.sh/uv/concepts/python-versions/)提供独立的 CPython 3.12.14 与 3.11.16，不改系统 Python。
- [FFmpeg 与 ffprobe](https://github.com/zackees/ffmpeg_bins/tree/main/v8.0) 按平台读取静态包。目录名 v8.0 不能代表实际二进制版本，运行 doctor 查看结果。Apple 芯片包中 ffmpeg 实测为 7.0，含 libx264。[FFmpeg 组件与许可](https://ffmpeg.org/legal.html)随编译选项而异。
- [Meta Demucs](https://github.com/facebookresearch/demucs) 4.0.1 和 [HTDemucs 955717e8](https://github.com/facebookresearch/demucs/blob/main/demucs/remote/files.txt)，PyTorch、torchaudio 2.5.1。仅用本地已校验权重。原仓已归档。
- [Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) 使用官方 float16 版本 1。本地数值用于复看，不保存人脸库。Apple Vision 为可选系统功能。
- 依赖来源、精确版本和摘要见 `linze-cover-studio/scripts/locks/`。分离环境使用 [PyTorch CPU 发行版](https://pytorch.org/get-started/previous-versions/)。分离以外的工具包括 [Parselmouth](https://github.com/YannickJadoul/Parselmouth)、[librosa](https://librosa.org/)、[MediaPipe](https://github.com/google-ai-edge/mediapipe) 与 [pysubs2](https://pysubs2.readthedocs.io/)。第三方组件沿用各自条款。
- 普通分享 ZIP 不附上面这些二进制、模型或 Python 库。已预热的离线缓存仅供本机恢复，不作为公开发行包。各软件、模型和素材的使用范围单独核对。未提供任何商业授权保证。

安装会验证各下载项的 SHA-256。包内清单用于检查完整性，不替代可信来源或数字签名。
