# Linze Cover Studio

A Codex skill for street performances, live covers and duets. It helps select a continuous take, check pitch, mix vocals and backing tracks, plan vertical camera moves, find cover frames and write captions for Xiaohongshu and Douyin. The creative workflow and most diagnostics are in Chinese.

## Install

Use Codex with local file and shell access. On an Apple Silicon Mac with macOS 15 or later, inspect [the installer](../install.sh), then run the following command.

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.0.0/install.sh | bash
```

Alternatively, [download the ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip), extract it and run `Start-Mac.command`. The Windows x64 and Linux x86_64 launchers are experimental and have not been tested on those systems. See [installation notes](install.md).

The first Mac setup downloads about 480 MB of additional tools and models. Allow 5 GB of disk space plus storage for media. The installer sets up isolated Python environments and runs a calibration test. No separate model API key is required. Codex itself may require an account and internet access.

Start a new Codex conversation, attach your own material and try this request.

> $linze-cover-studio Review this live take. Keep my phrasing and natural features. Suggest a continuous highlight and three moments for a cover image. Do not render or post anything yet.

The media scripts work locally and do not publish posts. Consider your client's data handling settings before sharing any recordings. Use only material you have permission to use. See [component notices](../skills/THIRD-PARTY.md).
