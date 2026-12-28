# 安装和排查

需要能访问本地文件和运行命令的 Codex。项目主页的 [ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip) 和完整安装命令使用同一份发行包。用任意一种即可。只有媒体工具由安装器配置，Codex 需要自己准备。

| 系统 | 安装入口 | 验证情况 |
|---|---|---|
| Apple 芯片 Mac，macOS 15 及以上 | 完整解压，打开 `Start-Mac.command` | Apple 芯片 Mac 已完成安装和校准 |
| Windows 10/11 x64 | 完整解压，运行 `Start-Windows.cmd` | 实验支持。需要系统 PowerShell，部分环境还需要微软 Visual C++ 运行库，尚未上机验证 |
| Linux x86_64，glibc 2.28 及以上 | 进入解压目录执行 `bash start-linux.sh` | 实验支持。依赖 bash、curl、unzip、sha256sum 和系统图形音频库，尚未上机验证 |

Intel Mac、手机端以及其他 CPU 架构暂无对应的完整安装包。第一轮先下载两个独立的 Python 解释器，随后由安装器核验音频、画面和复核模块的文件。磁盘建议预留 5 GB，另留录音、原片和工程空间。

## 想先检查脚本再运行

打开 [install.sh](../install.sh)，检查固定版本和 SHA-256。也可以直接从 [v4.1.0](https://github.com/zachary-lz-glm/linze-cover-studio/releases/tag/v4.1.0) 同时下载 `linze-cover-studio.zip` 和 `SHA256SUMS.txt`。Mac 在下载目录运行下面的命令。

```bash
shasum -a 256 -c SHA256SUMS.txt
```

输出为 `linze-cover-studio.zip: OK` 后再完整解压。摘要能发现不完整或误传的文件，不能替代核实来源。脚本没有 Apple 签名或公证。设备限制脚本时按正常流程核实来源，不要关闭安全保护。

若已克隆本仓库且核对过来源，可在仓库根目录执行 `bash skills/Start-Mac.command`，Windows 则用 `skills\Start-Windows.cmd`。GitHub 的 Code → Download ZIP 会多一层源码目录，入口也在 skills 下。

## 从 4.0 更新

想直接拿提示词，可以看[20 个场景](../skills/linze-cover-studio/references/prompts.md)，无需重装。要让新默认句出现在 Codex 里，请更新已安装的 Skill。

Apple 芯片 Mac 在检查[安装脚本](../install.sh)后执行下面这条命令。

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.1.0/install.sh | bash -s -- --upgrade
```

也可以完整解压新版 ZIP，在里面运行 `bash Start-Mac.command --upgrade`。Windows PowerShell 用 `.\Start-Windows.cmd --upgrade`，Linux 用 `bash start-linux.sh --upgrade`。

只接受未经修改的 4.0 正式版。自检通过后旧目录会移入与 skills 平级的 linze-backups，终端会打印备份位置。遇到个人版软链接、新增文件或改过的脚本时保留原样。请保留原目录，让 Codex 比对差异后再决定是否迁移。不要用第三方强制覆盖命令代替备份。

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

其他安装位置请替换为实际技能目录。完整自检会显示 `status=passed` 和 `scope=full`。基础模式只能说明已测环节可运行。

**封面拍到了搭档或路人**

先看一张全景，说明主角所在位置，再分开唱前、间奏、落麦三个时段选择。多人提醒来自人脸检测，同框人数不能说明谁在唱。选帧方法见[运镜与封面](../skills/linze-cover-studio/references/picture.md)。
