<p align="center"><img src="assets/social-preview.png" alt="Cutwillow: grow every version of your AI-edited video" width="720"></p>

# Cutwillow

**Grow every version of your AI-edited video.**

You ask an AI assistant to edit a video. It gives you a new file, then another, and soon nobody knows which one was best or what you asked for. Cutwillow keeps it all in order: mark what's wrong on the exact frame, hand the notes to your assistant, and keep every version with the request that made it.

A willow can grow a whole new tree from one cutting. Your video can grow from any version, too.

- **Notes on exact frames.** Pause, press `N`, write what's wrong. Draw an arrow, box or pen mark to show exactly where. A still is saved with each note.
- **Every version kept.** Each one has its prompt, what changed, and which notes it fixed.
- **See changes and notes under the video,** on one strip. Click one to jump there.
- **Check what your assistant says it did.** Cutwillow compares each version with the one before. It tells you where a listed change can't be found, and what changed without being mentioned.
- **Compare two versions** with a slider, side by side or by flipping, playing in step even after a cut.
- **Undo just one change,** mark the best version, and say why another didn't work. It all goes into the next request.
- **Go back any time.** An old video returns as a new file. If you keep the project files too, they go back to how they were, and today's copies are kept first.
- **Start new videos from old ones.** Copy any version into a separate video, or save it as a template with blanks to fill in.
- **A library of requests** you use again and again, such as "Make a {seconds}-second Short about {topic}".
- **Works with any assistant that can run commands,** such as Claude Code or Codex.
- **Talk instead of typing.** Press Talk and say what should change. Cutwillow writes it down on your computer, free and without internet, in about 100 languages (English works best).
- **Private.** No account, no upload, no tracking. Your videos, notes and versions stay on your computer.

<p align="center"><img src="assets/screenshot.jpg" alt="The Cutwillow window: versions as a tree on the left, the video with its changes and notes in the middle, and what was asked on the right" width="860"></p>

Your assistant makes the creative edits; Cutwillow carries your feedback and remembers the results. Two simple jobs it does itself, when you ask for them: cutting long silences and adding captions.

> **Early release.** It has been tested on Windows 11 with short clips and a real seven-minute video, and on Linux with a made-up one-hour video. 4K hasn't been tested. Keep your own copy of anything you can't lose.

## Install (Windows 10 and 11)

Download [Cutwillow-Setup.exe](https://github.com/analysis-elhassan/cutwillow/releases/latest/download/Cutwillow-Setup.exe) and open it. You don't need Python or an administrator account.

Windows may say "Windows protected your PC", because the installer isn't signed yet. You can compare its SHA-256 with the one on the [release page](../../releases/latest) before choosing **More info**, then **Run anyway**.

### New versions

When you open Cutwillow, it asks GitHub for the newest version number. If there is a newer one, you see a message with **Update now** and **What's new**, and an X to close it for now. Nothing is downloaded or installed until you press **Update now**. Then Cutwillow downloads the new version, checks that it is exactly the file published here, installs it and opens again. If that doesn't work, you can download it in your browser instead, and your notes and versions stay as they are.

The question has nothing in it about you or your videos. Like any website you visit, GitHub sees your internet address. You can turn this off under **Help**, and then Cutwillow doesn't go online at all unless you press a button that does. Versions before 0.5.1 don't have this message, so download the newest one once yourself.

### Or run it from the code

With Python 3.10 or newer, and nothing else to install:

    python cutwillow.pyw

For the **Talk** button and captions, also run this once. It fetches the free speech tool (about 65 MB) from its authors and checks it:

    python packaging/get_speech.py

Checking changes needs [FFmpeg](https://ffmpeg.org/download.html). If you don't have it, this fetches it for Cutwillow (about 80 MB):

    python packaging/get_ffmpeg.py

## How it works

The first time you open Cutwillow, a one-minute tour shows you these steps on a sample film. It is always there under **Help**. Cut silences, Automatic captions and My rules each have a small tour of their own, the first time you open them.

1. Open a video. It's your **Original (V1)**. Cutwillow keeps a copy by itself at your first edit, or when you copy a request.
2. Pause where something is wrong, press **N**, write a note, and draw on the picture if it helps. Or press **T** and say it.
3. Press **Copy request for your assistant** and paste it there.
4. Your assistant renders a new file and saves it as V2, naming the notes it fixed. The window tells you when it's there.
5. **Compare** the two, mark the best one, or bring an earlier one back. Notes that aren't fixed yet follow along.

| Key | What it does |
|---|---|
| `Space` | Play or pause |
| `N`, `D` | Write a note, or start by drawing |
| `T` | Talk: say your note, and press again when you're done |
| `,` and `.` | One frame back or forward |
| `←` and `→` | Five seconds back or forward |
| `X` | Flip between two versions while comparing |
| `F` | Hide or show the side panels |
| `M` | Sound |
| `Ctrl` with `+` or `-` | Make everything larger or smaller |

## Commands

Your assistant learns these from `guide`. In the installed app, use `cutwillow-cli.exe`; from the code, `python cutwillow.pyw`.

| Command | What it does |
|---|---|
| `guide` | Explains the workflow to an assistant |
| `notes "video.mp4"` | Lists open notes, their stills and what was drawn on them |
| `save "new.mp4" --video <key> --prompt "..."` | Keeps a video as the next version |
| `check "folder" <key>` | Compares the newest version with the one before, and holds it to your rules |
| `captions "video.mp4"` | Prints the captions that Cutwillow put on a video |
| `save ... --made "..."` | Adds how it was made: assistant, model and settings |
| `save ... --project "folder"` | Keeps the project files too (remembered next time) |
| `log "folder"` | Lists versions, newest first |
| `restore "folder" <key> 1` | Brings version 1 back as a new file |
| `fork "folder" <key> 1 --title "..."` | Starts a separate video from version 1 |
| `library` | Lists saved requests and templates; also `add`, `use` and `remove` |
| `setup "folder"` | Teaches the assistants in a project to save versions |
| `verify "folder"` | Checks that every saved copy is intact |

### Your rules

**My rules** keeps what must hold in every version of a video. Your assistant gets the rules with every request, and Cutwillow checks three kinds on your computer:

- **My logo is always there.** Stop where the logo is easy to see and draw a box closely around it. Cutwillow looks for it in that place, four times a second. It can't tell when only a part of the logo is missing or when it is faded, and a logo that blends into the picture behind it counts as not seen. A logo that moves or changes shape can't be checked.
- **Keep my ending.** The picture and sound of the last seconds are compared with the version you made the rule on. Something very small, or on screen for a moment, can be missed.
- **Never longer than** a time you choose.

Under **Write your own rules** you can add as many as you need. Those go to your assistant only; Cutwillow can't check them.

Do you make different kinds of videos? Press **Rules for** and give your rules a name, such as "Short videos". Then you can choose that set on any other video. A change you make goes into the set too, and other videos keep the rules they have. A logo that was learned in a wide video is left out in a tall one, so draw the box there once more. The switch at the top turns all rules of a video off, and keeps them for later.

Under a broken rule, **It's fine here** accepts it for that version.

### Cutting silences

**Cut silences**, under **Quick edits** below the video, shows the pauses longer than half a second, one second or two. Untick the ones you want to keep, and play the result before you decide. Cutwillow keeps your video as a version if it isn't one yet, then writes a new file and saves it as the next version; the video you had doesn't change. It needs no AI and works on your computer. The whole video is written again, so a one-hour video can take a quarter of an hour or more, and only its first sound track is kept. A pause with other sound in it, such as loud traffic, isn't found.

### Automatic captions

**Automatic captions**, also under **Quick edits**, writes down what is said, on your computer. Read every line, click one to hear it, and type over what is wrong. Yellow words are the ones it was unsure about; others can be wrong too. If words are missing, stop where they begin and press **Add a missing line**. Then open **Style** and click one of the six styles to see it on your own video. Some show the word that is being spoken, or one word at a time. **Change this style** has the font, colors, movement, size and place, and your style is remembered for the next video. When you are ready, Cutwillow writes a new file with the captions on the picture and saves it as the next version. Your video before that doesn't change, and **Correct captions** lets you fix the words or change the style again later. **Save as a subtitle file** writes an `.srt` file for YouTube and other programs.

It was tested in English, Spanish, Portuguese, German, Indonesian, Turkish, French, Arabic and Urdu. In our tests about one word in ten was wrong in English and Spanish, and more in the others. For those, a button offers a larger speech model: a download of 190 MB from huggingface.co, once. Cutwillow checks that it is exactly the file it was tested with. Nothing about your video is sent.

### What the check can and can't tell

It compares the picture and the loudness of the sound, four times a second, on your computer. So it can say that something changed at a moment, not whether the change is right or good. It finds another price or word in text that stands still, down to about a twentieth of the height of the picture, and often smaller. It can miss tiny words, a small change in something that moves or is on screen for only about a second, and a small change of color alone. It doesn't check a change without a time. When two listed changes happen at the same time, it can't tell which of them it saw. A one-hour video takes a few minutes.

## Where your things are

- **Notes** are in a `Review Notes` folder next to the video.
- **Versions** are in a `.cutwillow` folder next to the video. Each different version is a full copy, so ten versions of a 1 GB video use about 10 GB. If a cloud drive syncs that folder, it syncs the copies too.
- **Uninstalling** removes the app and leaves your notes and versions alone.

- **Your library** of requests and templates is in `%LOCALAPPDATA%\Cutwillow`. A template points to a saved version, so it needs that video's folder to stay where it is.

### Project files

Tick **Also keep the files my AI assistant used to make this video** when you save a version, or have your assistant add `--project "folder"`. Then the code, footage and sound behind the video are kept as well. Files that didn't change are stored once.

- **Passwords and keys are left out.** Files such as `.env`, and text files that seem to contain a key, are skipped and listed. This check catches common cases, not all of them.
- **Leave out more** with a `.cutwillowignore` file in the project folder: one name or folder per line, such as `renders/` or `*.wav`.
- **When you bring a version back,** files that changed are replaced and newer files stay where they are. If a replaced file was in no version yet, you can get it back.
- `node_modules`, `venv`, `.git` and similar folders are skipped, so install those again after copying a project.

## Help it grow

Ideas, bug reports and code are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Use it, change it and share it.

Cutwillow is an independent project. The idea of version control for AI-edited video was inspired by [v2](https://github.com/agentnativeinc/v2); no code is shared with it.

Cutwillow uses FFmpeg, licensed under the LGPL version 3, as a separate program. Its [source code](https://github.com/FFmpeg/FFmpeg/tree/7adfbe40dc) is also attached to each release.

The Talk button and captions use whisper.cpp and OpenAI's Whisper model, both MIT. The caption fonts are under the SIL Open Font License. See [THIRD-PARTY.md](THIRD-PARTY.md).
