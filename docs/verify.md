# 如何复核工作室

## 哪些结果值得信任

1. `doctor` 查工具、模型、字体和依赖是否可用。只有 `selftest` 会实际运行校准程序。
2. 完整校准使用临时测试信号和空白画面，检查中文排版、编解码、分轨回加、局部修音、基频、字幕时码、人像模型和文案拦截。不会读取用户的演唱作品。
3. 声音复核要使用同一时窗、同一响度。分轨能回加到原声只说明采样对齐，不能据此评价人声是否干净。拿不准的修音先保留原声。见[练唱复盘](../skills/linze-cover-studio/references/practice.md)。
4. 封面先确认人物，再查表情和遮挡。选帧工具给线索，缩略图以及整段回放需要实际观看。最后单独检查投稿文案、封面与所选版本。见[验收方法](../skills/linze-cover-studio/references/review.md)。

## 4.5 如何复现同一条片

完整安装 Mac 版后，先检查 OpenTune 控制宿主、模型环境、GPUPixel 和姿态模型。两次导出必须使用同一个本地原片和相同设置。下面使用终端变量，先把 `RAW` 设为你有权处理的单人原片，`CASE` 设为一份已核准的参数文件。参数示例见[一键试片](../skills/linze-cover-studio/references/onecut.md)。同一次录制中有多首歌时，务必限定本曲。不同设备可以将两个目录复制到同一台本机后再核对。

```bash
S="$HOME/.agents/skills/linze-cover-studio/scripts/studio"
"$S" selftest --require-studio
"$S" onecut "$RAW" --brief "$CASE" --out "$HOME/Movies/复测一"
"$S" onecut "$RAW" --brief "$CASE" --out "$HOME/Movies/复测二"
"$S" compare-runs "$HOME/Movies/复测一" "$HOME/Movies/复测二"
```

读 `same_input_and_take`、`matching`、`different` 和 `identical_file`。程序核对记录与交付件是否一致。视频、AAC 数据和封装分开核验，WAV 母带按采样内容核对。音源、编辑点、字幕、字体、计算硬件、编译器、模型和编码器都有可能影响结果。封面和文案另看，身份、授权和创作决定不能用摘要判断。不要把包含私人内容的工程发到 Issue。

盯着三个地方验收。先听自然的换声和尾音，查看 `work/pitch-choices.json` 里实际采用的处理。再看 `work/clearance.json` 标出的手势、脸部和宽景脚尖。最后从头播放编码成片。若只换画面，用 `--lock-audio` 指定同段已审成片，结果中的 `locked_aac` 证明两版声音数据相同。对照页会把画面对齐成一个并排预览文件，单独保存两份原视频。

4.5 提供六组共 27 句。增强安装的原件清单位于 scripts/locks 及 picture_setup.py，编辑器源文件经校验后保留，两个编译兼容点在 opentune_build.py。可在仓库根目录运行 `python3 scripts/build_release.py` 核对清单。使用与发行时相同的 Python 3.12 和压缩库运行 `python3 scripts/build_release.py --zip linze-cover-studio.zip` 可重建分享包。输出文件必须尚不存在。

### 4.5 实测范围

在同一台 Apple 芯片 Mac、同一段单人现场和同一组剪辑参数下，使用本机环境、分享版一键入口和离线测试环境重剪。三次导出的 1,561 帧竖屏视频、两张封面和亮边复查图分别逐字节一致。画面复剪锁定了已有的 AAC 音轨。另测了不指定剪点的自动试剪，不能把自动试剪当作逐字听审过的定稿。

- 看 `work/film/plan.json` 里的 `light.look` 和 `light.segmented` 核实灯光路径。默认为 `live`，常规出片不使用人物分区调光。
- 有 `edge_review.moments` 时，对照 `work/film/亮边复查.jpg` 复看所在时刻。灯带和舞台字也会触发提醒。红点只标出明暗变化，不能据此断定衣缘有问题。
- 看 `work/motion.json` 中的 `grip_room` 和手势记录，检查话筒离嘴、手臂伸展以及切镜前后。握姿只用于预留空间，握把的真实末端需看压制画面。
- 在隔离目录中验证了从 4.4 升级、备份、重复执行和完整自检。Windows、Linux、实体手机及跨电脑一致性尚未验证。

### 4.4 实测范围

在同一台 Apple 芯片 Mac 上，用两个独立用户目录分别验证从 4.1 升级的完整安装与个人环境。对同一段 67.1 秒、2011 帧的单人现场，固定两处音块、同一组镜头参数和字幕，分别从原片分离并导出。两次的母带采样、H.264 视频、AAC 音轨和整个 MP4 均一致。标准安装也能完成试剪，采用本地人像处理，取景和画面会与完整版不同。

这是同一台设备、同一素材的复测结果。尚未验证跨设备逐字节一致。为保护演唱者和作品，演唱原片、参数和试听工程不在仓库内，可用自己的录音复核。

## v4.1.0 的提示词与升级

安装包内的默认提示、技能说明、入门示例和离线页面来自同一套核对过的提示。五组共 20 条。测试覆盖完整复制、只复制正文、搜索和清空、编辑后切换再回来、恢复原句。升级测试包括未授权升级时保留旧版、备份、重复安装、已修改目录保护和切换失败恢复。

## v4.0.0 的制作工具基线

Apple 芯片 Mac 上用隔离用户目录完成安装。校准信号在指定区间移动 18 音分，复测约 17.8 音分，区间外采样保持不变。227 Hz 测试信号的独立复测为 227.1 Hz。人声分离后两轨回加的最大绝对误差小于 0.000001。不同平台可能有微小差异。

只把这些读数用于排查工具。它们无法预测真实歌声经过修音后的效果，也无法保证平台播放表现。Windows、Linux 尚未实机验证。

## 从源码核验安装包

以下命令使用 Python 3.12 的标准库。在仓库根目录运行。第一行检查文件名单和每个 Skill 文件的校验值，第二行运行分发测试，第三行生成全新的 ZIP，不覆盖同名文件。

```bash
python3 scripts/build_release.py
python3 -m unittest discover -s tests -v
python3 scripts/build_release.py --zip linze-cover-studio.zip
```

打包入口只读取 `skills/files.json` 中列出的内容和十个外层文件（含清单本身）。打包时还会检查安装脚本锁定的 SHA-256。压缩库版本变化可能改变 ZIP 的字节序列，请同时核验各文件。发布包和源码不含演唱素材。第三方软件与资源的版本、来源和许可详见[清单](../skills/THIRD-PARTY.md)。
