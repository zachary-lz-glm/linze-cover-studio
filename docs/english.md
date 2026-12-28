# Linze Cover Studio

[Website](https://zachary-lz-glm.github.io/linze-cover-studio/) · [Prompt picker](https://zachary-lz-glm.github.io/linze-cover-studio/#prompts) · [Install](https://zachary-lz-glm.github.io/linze-cover-studio/#install)

A Codex skill for street performances, live covers and duets. It helps select a continuous take, check pitch, mix vocals and backing tracks, plan vertical camera moves, find cover frames and write captions for Xiaohongshu and Douyin. The creative workflow and most diagnostics are in Chinese.

[Browse 20 prompts in Chinese](../skills/linze-cover-studio/references/prompts.md) or [download the offline prompt picker](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-prompts.html). Select a task, edit the text and copy the full request. Choose the text-only button if the skill is already selected.

## Install

Use Codex with local file and shell access. On an Apple Silicon Mac with macOS 15 or later, inspect [the installer](../install.sh), then run the following command.

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.1.0/install.sh | bash
```

Alternatively, [download the ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip), extract it and run `Start-Mac.command`. The Windows x64 and Linux x86_64 launchers are experimental and have not been tested on those systems. See [installation notes](install.md).

The first Mac setup downloads about 480 MB of additional tools and models. Allow 5 GB of disk space plus storage for media. The installer sets up isolated Python environments and runs a calibration test. No separate model API key is required. Codex itself may require an account and internet access.

Start a new Codex conversation, attach your own material and try this request.

> $linze-cover-studio Turn this street performance into a polished short cover video. Keep my phrasing and facial features natural. Handle pitch correction, mixing, camera moves, a cover image and post copy.

For a review only, try “Listen to the last sustained note and tell me what you hear. Give me timestamps. Do not edit the recording or export a video.”

The media scripts work locally and do not publish posts. Consider your client's data handling settings before sharing any recordings. Use only material you have permission to use. See [component notices](../skills/THIRD-PARTY.md).
