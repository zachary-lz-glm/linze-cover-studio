# 从新电脑启动

## 给第一次用的人

在支持本地 Skill 和命令执行的 Codex 中使用。首次安装包含工具和配置，无需注册第三方模型账号。把完整 ZIP 解压到本机，不要把压缩包当成成片工程，保留外层安装器。把解压目录交给 Codex，告诉它“请安装这里的林泽翻唱工作室，执行完整自检，先不要处理任何作品”。也可以直接运行对应入口。

| 电脑 | 运行入口 | 验证范围 |
|---|---|---|
| Apple 芯片 Mac，macOS 15 起 | `Start-Mac.command` | 标准安装。需增强组件时用 `完整安装-Mac.command`，见下文 |
| Windows 10/11 x64 | `Start-Windows.cmd` | 实验支持，未在 Windows 上实测。需要系统 PowerShell，部分机器需要微软 Visual C++ 运行库 |
| Linux x86_64，glibc 2.28 及以上 | `bash start-linux.sh` | 实验支持，未在 Linux 上实测。需要 bash、curl、unzip、sha256sum、图形与音频动态库 |

Mac 首次下载的脚本可能受系统安全策略限制。先核对来源和校验值。按设备的正常许可流程操作，不移除隔离标记、不关闭保护。若仅是没有执行位，确认来源后在解压目录执行 `bash Start-Mac.command`。没有支持的 CPU 或系统先说明限制，不强装其他平台文件。

## 工具如何就位

- 分享包自带工作流脚本、盲听页面、YuNet、Noto Sans SC、Noto Serif SC、马善政楷书及许可文件，以及[一键制作](onecut.md)所用的原始工具包、人物分区模型和本地索引适配。首次联网安装按平台下载独立的 uv、两版 Python、三套隔离库、FFmpeg 与 ffprobe、HTDemucs 及 MediaPipe 人像模型。仅安装入口取网，不上传原片、音轨或发布数据。大模型推理用 CPU。预留 5 GB 安装空间，工程另计。实际模型和依赖版本见 `scripts/locks`、`scripts/runtime.py` 与安装包说明。
- 个人离线恢复包只匹配 Apple 芯片 Mac，含 `offline` 目录。安装器自动禁止联网。一般分享版首次联网，安装后分析与制作脚本可脱网使用。对话模型、授权网页查询、系统组件另计，不承诺整个 Codex 离线。
- 使用者级目录为 `~/.agents/skills/linze-cover-studio`。工具在 `~/.linze-cover-studio/v4`，Windows 对应用户主目录。安装完成新开会话，输入 `$linze-cover-studio` 并附原片。脚本路径以当前实际载入的 Skill 为准。不要把其他人的私有工作区、素材路径或配置复制过来。
- 用 `scripts/studio doctor`（Windows 用 `scripts/studio.cmd doctor`）查看版本和缺项。首次、换机或修复后用 `selftest` 实跑。验收用临时校准信号，不读取用户的作品。工具验收不能替代实听、看动作、核对人物和手机检查。
- 安装只测试工具，加 `--no-register`。只安装基础处理、混音、局部修音和选帧，加 `--core-only`，之后可补齐。该模式不能声称分轨、pYIN、MediaPipe 和字幕复核已通过。加 `--offline` 只用已缓存的资源，不联网补缺。中断后同一入口重试，校验成功的缓存可复用。已有同名不同版本、个人版软链接或目录冲突时保留旧版。需要迁移时先备份并明确切换范围，不擅自清空用户目录。
- 高级设置可用绝对路径 `LINZE_HOME` 另设安装位置，安装和运行保持一致。已有独立环境可用 `LINZE_RUNTIME` 指向包含 core、review、separation 的根目录，`LINZE_FFMPEG_DIR` 指向成套可执行文件，`LINZE_CHECKPOINTS` 和 `LINZE_FACE_MODEL` 分别指向已核验的权重目录和模型文件。环境不同要复跑自检。使用独立环境时不要修改全局 Python。
- 后续只转发原始分享包。已用过的安装目录、缓存、离线恢复包、项目资料和手机包不是通用分发件。个人偏好记录归使用者本机所有。

### 完整安装与复测

公开版在 Apple 芯片 Mac 上优先用 `完整安装-Mac.command`，等同于在解压目录运行 `bash Start-Mac.command --studio`。需要 macOS 15 或更高版本、可用的 Apple 开发者命令行工具、网络和约 12 GB 可用空间。脚本核对上游文件摘要，创建独立声音环境，从固定的源码构建 OpenTune 和 Signalsmith，安装姿态模型、GPUPixel 与 RVM 连续人物分区，运行校准后才登记。编译日志在工具目录的 `studio-cache/build.log`。若中断，检查错误后原样重试。不要混用 --studio、--offline 和 --core-only。

标准安装也默认用录音棚级混音，可用本地柔肤与人物跟拍。它不主动下载额外的专用模型、桌面宿主和 GPUPixel。要补齐时，重新从同版完整 ZIP 运行上面的完整安装。仅复制 Skill 目录不能配置媒体工具。个人离线恢复包已带这些原件和专用宿主，按普通入口离线安装，无需运行原厂系统安装器。

```bash
S="$HOME/.agents/skills/linze-cover-studio/scripts/studio"
"$S" doctor
"$S" selftest --require-studio
```

检查 doctor 的 `vocal_tools.host`、`inference_environment`、`signalsmith`、`picture_tools.pose`、`picture_tools.gpupixel` 和 `temporal_matte` 的两项布尔值。完整自检须返回 `studio_extensions: true`。公开环境的 `original_mac_pkg` 可以是 false，表示没有个人留档用的官方安装器。控制宿主从固定源码构建，不依赖该留档。实际编辑、声音采用和人像跳过数量查[本地工程记录](onecut.md)。

## 已装 4.0、4.1、4.2、4.3 或 4.4，怎么升级

在 4.5 完整解压目录中，Mac 完整版运行 `bash Start-Mac.command --studio --upgrade`，标准版去掉 `--studio`，Windows 用 `.\Start-Windows.cmd --upgrade`，Linux 用 `bash start-linux.sh --upgrade`。首次安装无需加这个参数。已装相同版本会复用。只想用提示词可直接打开安装包内的 `linze-prompts.html`，不用升级。

升级仅接受未改动的 4.0、4.1、4.2、4.3 或 4.4 发行目录。工具自检通过后，旧技能移到与 skills 并列的 linze-backups 下，保留终端打印的备份路径。切换失败会尝试还原。个人版、额外文件、链接或内容不匹配时停止，不要删除旧版来绕过检查。原片和项目不在迁移范围。

## 第一次使用

选择「林泽翻唱工作室」后，附原片，直接用默认提示。

```text
$linze-cover-studio 把这段路演做成录音棚级精修的翻唱短视频。保留我本人的音色、唱法、真实五官和现场感，完成修音、混音、运镜、封面和发布文案。
```

对唱补一句哪位是你，多首同录说清想做哪首。只选唱段、只修一句、只做封面或发帖时，从[使用场景和提示词](prompts.md)挑一句。实际用法见[工具说明](tools.md)。

4.5 分享包内有 Smule Renaissance Small 的原始修复权重、源码及 MIT 许可。完整安装核对并复制本地原件，其他声音和画面组件仍按清单获取。在安装器提示原件被改动时，请重新解压可信原包，不要跳过摘要核对。网络断线会有限重试，中断后可从原入口复用已验证的缓存。
