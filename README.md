<p align="center"><img src="assets/social-preview.png" alt="Cutwillow: grow every version of your AI-edited video" width="720"></p>

# Cutwillow

**Grow every version of your AI-edited video.**

You ask an AI assistant to edit a video. It gives you a new file, then another, and soon nobody knows which one was best or what you asked for. Cutwillow keeps it all in order: mark what's wrong on the exact frame, hand the notes to your assistant, and keep every version with the request that made it.

A willow can grow a whole new tree from one cutting. Your video can grow from any version, too.

- **Notes on exact frames.** Pause, press `N`, write what's wrong. Draw an arrow, box or pen mark to show exactly where. A still is saved with each note.
- **Every version kept.** Each one has its prompt, what changed, and which notes it fixed.
- **Compare two versions** side by side, playing together.
- **Go back any time.** An old version returns as a new file. Nothing is overwritten.
- **Works with any assistant that can run commands,** such as Claude Code or Codex.
- **Private.** No account, no upload, no tracking. Everything stays on your computer.

<p align="center"><img src="assets/screenshot.jpg" alt="The Cutwillow window: a video on the left, and its versions with prompts and changes on the right" width="860"></p>

Cutwillow doesn't cut video itself. Your assistant makes the edit; Cutwillow carries your feedback and remembers the results.

> **Early release.** It has been tested with short clips on Windows 11. Keep your own copy of anything you can't lose.

## Install (Windows 10 and 11)

> The installer is being tested. Until it appears under Releases, [run Cutwillow from the code](#or-run-it-from-the-code).

Download `Cutwillow-Setup.exe` from [Releases](../../releases) and open it. You don't need Python or an administrator account.

Windows may say "Windows protected your PC", because the installer isn't signed yet. You can compare its SHA-256 with the one on the release page before choosing **More info**, then **Run anyway**.

Optional: with [ffmpeg](https://ffmpeg.org/download.html) installed, the frame-step keys move by exactly one frame at any frame rate.

### Or run it from the code

With Python 3.10 or newer, and nothing else to install:

    python cutwillow.pyw

## How it works

1. Open a video and press **Save as version**. That's V1.
2. Pause where something is wrong, press **N**, and write a note. Press **D** to draw on the frame.
3. Press **Ask for a new version** and paste the message into your assistant.
4. Your assistant renders a new file and saves it as V2, naming the notes it fixed. The window updates by itself.
5. **Compare versions**, or **Bring back** an earlier one.

## Commands

Your assistant learns these from `guide`. In the installed app, use `cutwillow-cli.exe`; from the code, `python cutwillow.pyw`.

| Command | What it does |
|---|---|
| `guide` | Explains the workflow to an assistant |
| `notes "video.mp4"` | Lists open notes, their stills and what was drawn on them |
| `save "new.mp4" --video <key> --prompt "..."` | Keeps a video as the next version |
| `log "folder"` | Lists versions, newest first |
| `restore "folder" <key> 1` | Brings version 1 back as a new file |
| `verify "folder"` | Checks that every saved copy is intact |

## Where your things are

- **Notes** are in a `Review Notes` folder next to the video.
- **Versions** are in a `.cutwillow` folder next to the video. Each different version is a full copy, so ten versions of a 1 GB video use about 10 GB. If a cloud drive syncs that folder, it syncs the copies too.
- **Uninstalling** removes the app and leaves your notes and versions alone.

A version holds the finished video. It doesn't include project files or footage yet; that's on the [roadmap](ROADMAP.md).

## Help it grow

Ideas, bug reports and code are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Use it, change it and share it.

Cutwillow is an independent project. The idea of version control for AI-edited video was inspired by [v2](https://github.com/agentnativeinc/v2); no code is shared with it.
