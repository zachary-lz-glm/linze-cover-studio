# Linze Cover Studio

[Website](https://zachary-lz-glm.github.io/linze-cover-studio/) · [Prompt picker](https://zachary-lz-glm.github.io/linze-cover-studio/#prompts) · [Install](https://zachary-lz-glm.github.io/linze-cover-studio/#install)

A Codex skill for street performances, live covers and duets. It helps select a continuous take, check pitch, mix vocals and backing tracks, plan vertical camera moves, find cover frames and write captions for Xiaohongshu and Douyin. The creative workflow and most diagnostics are in Chinese.

[Browse 26 prompts in Chinese](../skills/linze-cover-studio/references/prompts.md) or [download the offline prompt picker](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-prompts.html). Select a task, edit the text and copy the full request. Choose the text-only button if the skill is already selected.

## Install

Use Codex with local file and shell access. On an Apple Silicon Mac with macOS 15 or later and the Xcode Command Line Tools, inspect [the installer](../install.sh), then run the following command.

```bash
curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.4.0/install.sh | bash -s -- --studio
```

Alternatively, [download the ZIP](https://github.com/zachary-lz-glm/linze-cover-studio/releases/latest/download/linze-cover-studio.zip), extract it and run `完整安装-Mac.command`. The Windows x64 and Linux x86_64 launchers are experimental and have not been tested on those systems. See [installation notes](install.md).

The first full Mac setup downloads pinned components and builds OpenTune and the GPUPixel bridge locally. Allow 12 GB plus space for media. The standard installer, `Start-Mac.command`, needs about 5 GB and omits those extensions. The installer sets up isolated Python environments and runs a calibration test. No separate model API key is required. Codex itself may require an account and internet access.

Start a new Codex conversation, attach your own material and try this request.

> $linze-cover-studio Turn this street performance into a polished short cover video. Keep my phrasing and facial features natural. Handle pitch correction, mixing, camera moves, a cover image and post copy.

For a review only, try “Listen to the last sustained note and tell me what you hear. Give me timestamps. Do not edit the recording or export a video.”

The media scripts work locally and do not publish posts. Consider your client's data handling settings before sharing any recordings. Use only material you have permission to use. See [component notices](../skills/THIRD-PARTY.md).

## Matching a previous run

Use `selftest --require-studio` after a full Mac setup. Run `compare-runs RUN_A RUN_B` on two local onecut project folders to check source and timing, mix samples, encoded streams and final file hashes. For picture-only changes, use `--lock-audio` with a matching H.264/AAC cut. The same workflow can produce different results with different recordings, review decisions, hardware or tool versions. [Verification notes](verify.md) cover the individual checks.
