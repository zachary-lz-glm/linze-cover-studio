# 安装和排查

需要能访问本地文件和运行命令的 Codex。项目主页的 [ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/download/v4.5.0/linze-cover-studio.zip) 和完整安装命令使用同一份发行包。用任意一种即可。只有媒体工具由安装器配置，Codex 需要自己准备。

| 系统 | 安装入口 | 验证情况 |
|---|---|---|
| Apple 芯片 Mac，macOS 15 及以上 | 完整解压，打开 `完整安装-Mac.command`。标准版打开 `Start-Mac.command` | Apple 芯片 Mac 已完成安装和校准 |
| Windows 10/11 x64 | 完整解压，运行 `Start-Windows.cmd` | 实验支持。需要系统 PowerShell，部分环境还需要微软 Visual C++ 运行库，尚未上机验证 |
| Linux x86_64，glibc 2.28 及以上 | 进入解压目录执行 `bash start-linux.sh` | 实验支持。依赖 bash、curl、unzip、sha256sum 和系统图形音频库，尚未上机验证 |

Intel Mac、手机端以及其他 CPU 架构暂无对应的完整安装包。第一轮先下载两个独立的 Python 解释器，随后由安装器核验音频、画面和复核模块的文件。标准安装预留约 5 GB，完整版预留约 12 GB，原片和工程另计。Apple 芯片 Mac 完整安装需要可用的 Xcode 命令行工具，在本机编译桌面编辑器和人像组件。

## 在 Mac 上选择安装方式

首次完整安装命令如下。解压了发行包也可在对应目录执行 `bash Start-Mac.command --studio`。出现编译进度后等待自检和登记结束。编译日志在默认工具目录的 `studio-cache/build.log`。需要访问 GitHub 发行资源、PyPI、npm、Node.js 以及模型提供方。脚本会检查各阶段的工具和模型，不需要提交你的工程。

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.5.0/install.sh | bash -s -- --studio
```

完整安装完成后用下列命令确认增强组件。只有 `studio_extensions` 为 true 才表示专用环境就绪。公开版不附个人留存的系统安装器，`original_mac_pkg` 为 false 不影响控制版工作。

```bash
S="$HOME/.agents/skills/linze-cover-studio/scripts/studio"
"$S" doctor
"$S" selftest --require-studio
```

标准版去掉 `--studio`，仍有分轨、混音、本地柔肤和跟拍。增强安装可在同一版基础上补齐。选项 `--core-only` 只安装部分工具。不同模式与升级的说明见[组件和迁移](../skills/linze-cover-studio/references/installation.md)。

## 4.5 安装包里有什么

约 81 MB 的 ZIP 包含工作流、安装入口、27 个场景的离线选句页、Smule Renaissance Small 原件及两款新增中文字体。已有安装包仍需联网获取其余组件。原始修复权重和中文字体都由本地脚本检查摘要，遇到不匹配时重新下载官方 ZIP。

标准版和完整版都能做整幅现场调色。完整安装另含姿态跟踪、GPUPixel 和 RVM 等组件。RVM 用于额外舞台补光试验，常规出片不会按人像轮廓把背景压黑。见[组件清单](../skills/THIRD-PARTY.md)。

## 想先检查脚本再运行

打开 [install.sh](../install.sh)，检查固定版本和 SHA-256。也可以直接从 [v4.5.0](https://github.com/zachary-lz-glm/linze-cover-studio/releases/tag/v4.5.0) 同时下载 `linze-cover-studio.zip`、`linze-prompts.html` 和 `SHA256SUMS.txt`。Mac 在下载目录运行下面的命令。

```bash
shasum -a 256 -c SHA256SUMS.txt
```

确认 ZIP 和离线提示词页两项都显示 `OK`，再完整解压 ZIP。如果只下载了 ZIP 和校验文件，运行 `shasum -a 256 linze-cover-studio.zip` 并与清单中同名文件那一行对照。摘要能发现不完整或误传的文件，不能替代核实来源。脚本没有 Apple 签名或公证。设备限制脚本时按正常流程核实来源，不要关闭安全保护。

若已克隆本仓库且核对过来源，可在仓库根目录执行 `bash skills/Start-Mac.command --studio`，Windows 则用 `skills\Start-Windows.cmd`。GitHub 的 Code → Download ZIP 会多一层源码目录，入口也在 skills 下。

## 从 4.0 至 4.4 更新

想直接拿提示词，可以看[27 个场景](../skills/linze-cover-studio/references/prompts.md)，无需重装。要使用新的现场调色、握麦留边和复查图，请升级已安装的 Skill。

Apple 芯片 Mac 在检查[安装脚本](../install.sh)后执行下面这条命令。

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.5.0/install.sh | bash -s -- --studio --upgrade
```

也可以完整解压新版 ZIP，在里面运行 `bash Start-Mac.command --studio --upgrade`，标准安装去掉 `--studio`。Windows PowerShell 用 `.\Start-Windows.cmd --upgrade`，Linux 用 `bash start-linux.sh --upgrade`。

只接受未经修改的 4.0 至 4.4 官方发行目录。自检通过后旧目录会移入与 skills 平级的 linze-backups，终端会打印备份位置。遇到个人版软链接、新增文件或改过的脚本时保留原样。请保留原目录，让 Codex 比对差异后再决定是否迁移。不要用第三方强制覆盖命令代替备份。

## 安装到哪里

- 用户级 Skill 通常位于 `~/.agents/skills/linze-cover-studio`。相同版本已在 Codex 的用户目录里时可直接复用。
- 工具和缓存默认保存在 `~/.linze-cover-studio/v4`。Windows 的 `~` 指当前用户主目录。安装不替换系统 Python，不需要提供 GitHub 密钥。
- 有不同版本或同名软链接时，安装器保留原目录并停止登记。若仅想安装媒体工具，确认适用的代码版本后，用解压目录的安装入口加 `--no-register`。只装基础工具可加 `--core-only`，完整安装随后可补齐。详细选项见[安装与迁移](../skills/linze-cover-studio/references/installation.md)。

## 常见问题

**安装中断或模型下载失败**

重试同一个命令。已校验的文件会复用，未完成的文件会重新下载。检查终端显示的失败域名是否能从当前网络访问。文件校验失败时请重新从上游获取，不能跳过校验。普通安装包首次需要联网。

**Codex 没找到工作室**

安装完成后新开会话，输入 `$linze-cover-studio`。如果仍未出现，检查 Codex 已启用该技能，且安装和使用的是同一操作系统账户。请勿把身份信息、账号、私人素材或完整本机路径粘贴进公开 Issue。

**技能已出现，运行时提示找不到独立环境**

`npx skills` 只复制工作流。运行首页的完整安装命令，或用 ZIP 里的入口补齐。然后在 Mac 或 Linux 上运行以下两条命令。

```bash
bash "$HOME/.agents/skills/linze-cover-studio/scripts/studio" doctor
bash "$HOME/.agents/skills/linze-cover-studio/scripts/studio" selftest
```

Windows PowerShell 可用下面的命令。

```powershell
& "$HOME\.agents\skills\linze-cover-studio\scripts\studio.cmd" doctor
& "$HOME\.agents\skills\linze-cover-studio\scripts\studio.cmd" selftest
```

其他安装位置请替换为实际技能目录。标准自检会显示 `status=passed` 和 `scope=full`。增强组件另查 `studio_extensions`。基础模式只能说明已测环节可运行。

**封面拍到了搭档或路人**

先看一张全景，说明主角所在位置，再分开唱前、间奏、落麦三个时段选择。多人提醒来自人脸检测，同框人数不能说明谁在唱。选帧方法见[运镜与封面](../skills/linze-cover-studio/references/picture.md)。
