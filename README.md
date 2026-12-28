![林泽翻唱工作室 · 留住现场，听清你的声音](docs/studio.svg)

[**下载完整安装包**](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip)　·　[版本记录](https://github.com/zachary-lz-glm/linze-cover-studio/releases)　·　[安装排查](docs/install.md)　·　[English](docs/english.md)

把一段街唱或路演原片交给 Codex。先听哪一句最想让人重播，再处理人声、伴奏和镜头，最后挑封面，写小红书和抖音文案。可以只做其中一步。

> 比如副歌最后一个长音有点刺。工作室会先听现场和伴奏，比较只调混音、再修音高的两个版本。要是问题出在伴奏和人声挤在了一起，就保留你唱出的颤音。

## 开始使用

**有 Codex，不想敲命令**　把下面这句话发给能操作本机的 Codex。

```text
请从 https://github.com/zachary-lz-glm/linze-cover-studio 安装林泽翻唱工作室。
请先检查系统、脚本和安装包，再装好完整工具并自检。保留旧版，先不处理作品。
```

**Apple 芯片 Mac · macOS 15 起**　也可在终端运行这一行。先看[安装脚本](install.sh)和[所需组件](skills/THIRD-PARTY.md)。

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.0.0/install.sh | bash
```

**手动安装**　[下载 ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip) → 完整解压 → 在 Mac 上打开 `Start-Mac.command`。Windows x64 用 `Start-Windows.cmd`，Linux x86_64 用 `bash start-linux.sh`。后两端是实验支持，[查看要求和限制](docs/install.md)。

首次安装在 Mac 上还会下载约 480 MB，请预留 5 GB。原片和工程另计。无需预装 Python、剪辑软件或额外模型密钥。自检通过后新开 Codex 会话，附上原片，试试这句话。

```text
$linze-cover-studio 帮我选一段有完整起伏的现场。保留我的唱法和五官，做 9:16 竖屏、自然的封面和两份发帖文案。只交给我看，先不发。
```

<details>
<summary><strong>只装 Skill，用 npx skills</strong> · 适合先试文案、策划或已有媒体环境的人</summary>

```bash
npx -y skills@1.12.2 add zachary-lz-glm/linze-cover-studio --skill linze-cover-studio -a codex -g --copy -y
```

这个命令复制工作流、脚本和配套资源，不下载媒体运行环境。要修音或分析视频，继续运行上方完整安装命令即可，版本相同会复用。已有自己修改过的同名 Skill，请先保留副本。第三方命令的配置与遥测见 [Skills CLI](https://github.com/vercel-labs/skills)。

</details>

## 手里有什么，就从哪一步开始

| 手上的材料 | 工作室能做什么 | 需要你知道的边界 |
|---|---|---|
| 只有手机原片 | 选连续唱段，分出人声组和底声，检查何处值得修 | 扩声、观众与合唱可能串音，无法保证拆出每个人的干声 |
| 原片加同版伴奏 | 核对编曲和时钟，分开处理伴奏、和声和现场人声 | 含预录人声时先辨认，参考原唱只用于私下对听 |
| 已有成片 | 从同一首歌里找开唱前、间奏、落麦等封面时刻 | 人脸分数不能决定谁是主唱，更不能决定哪张最好看 |
| 已有封面和歌名 | 按演唱关系和实际内容写两份能直接粘贴的文字 | 不编观众反应、个人经历或现场没有唱过的词 |

## 三种常用请求

**只听唱得怎么样**

> 把这一句原声、只混音、加修音放在同一响度下对比。告诉我哪里要练，哪里可以保留，不出片。

**只找封面**

> 我是左边那位。先看整首，找几帧放低麦克风、眼神自然的瞬间。先给时码和理由，不瘦脸、不换背景。

**只改一端文案**

> 抖音版保持原样。小红书封面已有歌名，标题短一点。没有新内容就只留话题，别写后期过程。

## 制作与复核

[挑唱段](skills/linze-cover-studio/references/editorial.md) · [分轨与自然修音](skills/linze-cover-studio/references/sound.md) · [人像、跟拍与封面](skills/linze-cover-studio/references/picture.md) · [发帖与手机包](skills/linze-cover-studio/references/posting.md) · [练唱复盘](skills/linze-cover-studio/references/practice.md) · [命令与参数](skills/linze-cover-studio/references/tools.md)

媒体脚本在本机运行，不会自行投稿。Codex 自身可能需要联网，向模型提供的素材受所选客户端和账户设置影响。只处理你有权使用的材料。工具不能保证流量，公开反馈请勿附私人录音、人像、账号或令牌。

[自检与发布包复核](docs/verify.md) · [第三方组件与许可](skills/THIRD-PARTY.md) · [反馈安装问题](https://github.com/zachary-lz-glm/linze-cover-studio/issues/new)
