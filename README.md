[![林泽翻唱工作室 · 留住现场，听清你的声音](docs/studio.svg)](https://zachary-lz-glm.github.io/linze-cover-studio/)

[**打开官网**](https://zachary-lz-glm.github.io/linze-cover-studio/)　·　[**在线挑提示词**](https://zachary-lz-glm.github.io/linze-cover-studio/#prompts)　·　[**一键安装**](https://zachary-lz-glm.github.io/linze-cover-studio/#install)　·　[下载 ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/download/v4.5.0/linze-cover-studio.zip)　·　[English](docs/english.md)

把一段路演或街唱剪成连续的竖屏现场。**4.5 默认用录音棚级精修处理声音，整幅调色保留现场光。** 你可以让镜头跟着乐句和手势走，也可以锁住同段成片的声音，只改画面。

[查看 4.5 更新说明](https://github.com/zachary-lz-glm/linze-cover-studio/releases/tag/v4.5.0) · [试试比较两个开头](https://zachary-lz-glm.github.io/linze-cover-studio/#scene-27) · [从 4.4 升级](docs/install.md#从-40-至-44-更新)

## 附上原片，说这一句

```text
$linze-cover-studio 把这段路演做成录音棚级精修的翻唱短视频。保留我本人的音色、唱法、真实五官和现场感，完成修音、混音、运镜、封面和发布文案。
```

只有手机原片就能开始。有当晚的伴奏、单独录的人声或实唱字幕，可以一起给。默认交一条连续的 **9:16 竖屏主片**、小红书和抖音各一张封面与一份文案，发布由你决定。

**对唱**加一句“开场我站左边，间奏会换位置”。**整场录像**告诉它“只做第二首”。已经选了工作室标签，只粘贴正文即可。

## 先选这次想做的事

| 你的情况 | 可以怎么说 | 交付到哪一步 |
|---|---|---|
| 还没决定发哪段 | 比较从副歌进和提前一句进，直接选一个。 | 原片起止时码和理由 |
| 最后一个长音听着怪 | 分清是唱得不稳、伴奏盖住了，还是现场录音的问题。 | 先给听感判断，不改音轨 |
| 音高没问题，人声太远 | 只混音，把字听清楚，别动我的音准。 | 同段音频，说明哪些处理作用于人声 |
| 脸有点白，怕越修越假 | 用同一帧对比原片、舞台调色和局部轻修。 | 先看静帧，不出整片 |
| 高音唱得好，截图不好看 | 唱段不动，另看开唱前、间奏和落麦。 | 封面候选和取舍理由 |
| 抖音那句已经满意 | 只重写小红书，封面已经有歌名。 | 只给小红书定稿 |

[在线搜索、编辑和复制](https://zachary-lz-glm.github.io/linze-cover-studio/#prompts) · [查看 27 个场景](skills/linze-cover-studio/references/prompts.md) · [下载选句页](https://github.com/zachary-lz-glm/linze-cover-studio/releases/download/v4.5.0/linze-prompts.html) 后用浏览器打开，搜“垫音”“只听”或“封面”，改好再复制。页面离线使用，录音和视频留在你自己的电脑上。

<details>
<summary><strong>复制一条只听、不修的请求</strong></summary>

```text
$linze-cover-studio 只听这遍现场。哪一句最值得原样留下？哪一句最影响听感？帮我分清是没唱稳、伴奏盖住了，还是现场录音的问题。标出时间和理由，先别修，也不出片。
```

</details>

<details>
<summary><strong>复制一条只改封面的请求</strong></summary>

```text
$linze-cover-studio 只换封面。先让人一眼看到我的表情，歌名放在画面自然留白处。想要现场音乐摄影的感觉，字少一点，不用大描边、红章和装饰英文。分别做小红书和抖音封面，成片别动。
```

</details>

<details>
<summary><strong>复制一条两端分开写文案的请求</strong></summary>

```text
$linze-cover-studio 只帮我写这条翻唱的帖子。小红书标题和封面别重复，没什么要补充就只留话题。抖音写一句我会随口发的话。两边分别给能直接复制的成稿，别写剪辑过程，也别替我编故事。
```

</details>

## 4.5 的画面变化

- **现场光色**　人物和舞台共用一套调色，避免沿衣服、发丝和栏杆把背景压暗。浅色边缘明显变暗时，工程里会多一张带时间点的对照图。红点只出现在检查图上。
- **乐句与手势**　单人横拍根据起唱、停顿、俯身和伸手安排景别。近景收麦时，根据手腕和食指给话筒多留空间。转身和遮挡仍需看最终成片。
- **字幕与封面**　有实唱字幕时，新构图默认省去片头大字。为小红书、抖音分别选帧和排字，检查 3:4 与 9:16 缩略图。

## 安装 4.5

**交给 Codex**　复制这段请求。安装过程不需要演唱素材或 GitHub 密钥。

```text
请从 https://github.com/zachary-lz-glm/linze-cover-studio 安装林泽翻唱工作室 4.5.0。核对系统、脚本和发行包摘要。兼容的 Apple 芯片 Mac 用 --studio 并执行 selftest --require-studio。保留已有版本和项目，先不处理作品。其他系统先说明限制。
```

**Apple 芯片 Mac 完整安装**　需要 macOS 15 或更新版本、Xcode 命令行工具、网络和约 12 GB 可用空间。首次会从各项目上游校验并安装组件，在本机编译。先读[安装脚本](install.sh)与[第三方声明](skills/THIRD-PARTY.md)。

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.5.0/install.sh | bash -s -- --studio
```

也可以[下载 4.5.0 ZIP，约 81 MB](https://github.com/zachary-lz-glm/linze-cover-studio/releases/download/v4.5.0/linze-cover-studio.zip)，完整解压，打开 `完整安装-Mac.command`。已安装未修改的 4.0 至 4.4 官方版，按[备份升级说明](docs/install.md)操作。安装完成后新开 Codex 会话。只需提示词可直接[在线选一句](https://zachary-lz-glm.github.io/linze-cover-studio/#prompts)。

| 安装方式 | 得到什么 |
|---|---|
| 完整安装 | 标准功能加上 OpenTune 1.8.4、本地声音修复、FCPE、TorchCREPE、Signalsmith、GPUPixel 1.3.1、姿态跟踪，以及可选舞台补光所用的 RVM。仅验证过 Apple 芯片 Mac |
| 标准安装 | Mac 运行 `Start-Mac.command`。预留约 5 GB。分轨、混音、局部校音、自动运镜、整幅调色、本地柔肤、双封面。Windows x64 和 Linux x86_64 安装入口为实验支持，尚未实机验证 |
| 只装 Skill | 可用制作指导、文案和提示词。处理媒体还需要对应运行环境 |

ZIP 附带 Smule Renaissance Small 的原始修复模型及配套文件、中文字体和对应许可。完整安装仍会从上游取得其他组件。可下载[校验文件](https://github.com/zachary-lz-glm/linze-cover-studio/releases/download/v4.5.0/SHA256SUMS.txt)并参照[安装说明](docs/install.md)检查。

**怎样一键试剪**　从解压目录打开 `一键剪片.command`，选一条单人、单曲原片。首次会建立独立工程，默认放在影片目录。自动选段不超过六分钟输入。需要逐句选音、歌词校订或确定对唱对象，把素材交给 Codex 并用上面的完整制作请求。

**怎样复现**　固定同一份原片、同一段和相同参数。完整安装使用版本固定的工具，保留编辑点和镜头计划。工作室不会自动把未审的音吸附到音阶，机器、素材和听审决定都可能改变结果。[复测说明](docs/verify.md)给出从自检到 `compare-runs` 的命令。

<details>
<summary><strong>只装 Skill，用 npx skills</strong> · 适合先试文案、策划或已有媒体环境的人</summary>

```bash
npx -y skills@1.12.2 add zachary-lz-glm/linze-cover-studio --skill linze-cover-studio -a codex -g --copy -y
```

这个命令复制工作流、脚本和配套资源，不下载媒体运行环境。要修音或分析视频，继续运行上方完整安装命令即可，版本相同会复用。已有自己修改过的同名 Skill，请先保留副本。第三方命令的配置与遥测见 [Skills CLI](https://github.com/vercel-labs/skills)。

</details>

## 制作与复核

[挑唱段](skills/linze-cover-studio/references/editorial.md) · [录音棚级精修](skills/linze-cover-studio/references/studio.md) · [一键出片和锁音](skills/linze-cover-studio/references/onecut.md) · [人像、跟拍与封面](skills/linze-cover-studio/references/picture.md) · [发帖与手机包](skills/linze-cover-studio/references/posting.md) · [练唱复盘](skills/linze-cover-studio/references/practice.md) · [命令与参数](skills/linze-cover-studio/references/tools.md)

媒体脚本在本机运行，不会自行投稿。Codex 自身可能需要联网，向模型提供的素材受所选客户端和账户设置影响。只处理你有权使用的材料。工具不能保证流量，公开反馈请勿附私人录音、人像、账号或令牌。

[自检与发布包复核](docs/verify.md) · [第三方组件与许可](skills/THIRD-PARTY.md) · [反馈安装问题](https://github.com/zachary-lz-glm/linze-cover-studio/issues/new)
