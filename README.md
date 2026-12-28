[![林泽翻唱工作室 · 留住现场，听清你的声音](docs/studio.svg)](https://zachary-lz-glm.github.io/linze-cover-studio/)

[**打开官网**](https://zachary-lz-glm.github.io/linze-cover-studio/)　·　[**在线挑提示词**](https://zachary-lz-glm.github.io/linze-cover-studio/#prompts)　·　[**一键安装**](https://zachary-lz-glm.github.io/linze-cover-studio/#install)　·　[下载 ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip)　·　[English](docs/english.md)

用 Codex 做路演和街唱翻唱。整条交给工作室，也可以只处理你在意的一句歌、一个镜头或一张封面。

## 附上原片，说这一句

```text
$linze-cover-studio 帮我把这段路演制作成高质量翻唱短视频，保留我的唱法和真实五官，从修音、混音到运镜、封面和发布文案全部完成。
```

只有手机原片就能开始。有当晚的伴奏、单独录的人声或实唱字幕，可以一起给。默认交一条连续的 **9:16 竖屏主片**、封面、小红书和抖音各一份文案，发布由你决定。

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

[在线搜索、编辑和复制](https://zachary-lz-glm.github.io/linze-cover-studio/#prompts) · [打开全部提示词](skills/linze-cover-studio/references/prompts.md) · [下载选句页](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-prompts.html) 后用浏览器打开，搜“垫音”“只听”或“封面”，改好再复制。页面离线使用，录音和视频留在你自己的电脑上。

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

## 第一次安装

**有 Codex，不想敲命令**　把下面这句话发给能操作本机的 Codex。

```text
请从 https://github.com/zachary-lz-glm/linze-cover-studio 安装林泽翻唱工作室。
请先检查系统、脚本和安装包，再装好完整工具并自检。保留旧版，先不处理作品。
```

**Apple 芯片 Mac · macOS 15 起**　也可在终端运行这一行。先看[安装脚本](install.sh)和[所需组件](skills/THIRD-PARTY.md)。

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.1.0/install.sh | bash
```

**手动安装**　[下载 ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip) → 完整解压 → 在 Mac 上打开 `Start-Mac.command`。Windows x64 用 `Start-Windows.cmd`，Linux x86_64 用 `bash start-linux.sh`。后两端是实验支持，[查看要求和限制](docs/install.md)。

首次在 Mac 上还要下载约 480 MB，建议预留 5 GB，作品另计。安装器会配置独立的 Python 环境并运行自检。安装成功后新开 Codex 会话，附上原片，用本页第一句开始。

**已装 4.0**　[查看备份升级方法](docs/install.md)。只想试提示词，直接下载上方选句页即可。

<details>
<summary><strong>只装 Skill，用 npx skills</strong> · 适合先试文案、策划或已有媒体环境的人</summary>

```bash
npx -y skills@1.12.2 add zachary-lz-glm/linze-cover-studio --skill linze-cover-studio -a codex -g --copy -y
```

这个命令复制工作流、脚本和配套资源，不下载媒体运行环境。要修音或分析视频，继续运行上方完整安装命令即可，版本相同会复用。已有自己修改过的同名 Skill，请先保留副本。第三方命令的配置与遥测见 [Skills CLI](https://github.com/vercel-labs/skills)。

</details>

## 制作与复核

[挑唱段](skills/linze-cover-studio/references/editorial.md) · [分轨与自然修音](skills/linze-cover-studio/references/sound.md) · [人像、跟拍与封面](skills/linze-cover-studio/references/picture.md) · [发帖与手机包](skills/linze-cover-studio/references/posting.md) · [练唱复盘](skills/linze-cover-studio/references/practice.md) · [命令与参数](skills/linze-cover-studio/references/tools.md)

媒体脚本在本机运行，不会自行投稿。Codex 自身可能需要联网，向模型提供的素材受所选客户端和账户设置影响。只处理你有权使用的材料。工具不能保证流量，公开反馈请勿附私人录音、人像、账号或令牌。

[自检与发布包复核](docs/verify.md) · [第三方组件与许可](skills/THIRD-PARTY.md) · [反馈安装问题](https://github.com/zachary-lz-glm/linze-cover-studio/issues/new)
