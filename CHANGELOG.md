# Changelog

## Next version

- New: automatic captions in six styles, free and on your computer. Press Automatic captions in the Quick edits row: Cutwillow writes down what is said, you read and correct the words, and it puts them on the picture as the next version. It was tested in English, Spanish, Portuguese, German, Indonesian, Turkish, French, Arabic and Urdu. It makes mistakes, so read every line.
- Six caption styles to choose with one click: Highlight, Plain, Calm, Box, One word and Word by word. In four of them something follows the voice, such as the color of the word that is being spoken. You see the style live on your own video before anything is saved.
- Change this style lets you choose the font, the colors, how captions come in, their size and their place. Your style is remembered for the next video. Arabic and Urdu have fonts of their own.
- You can add a line that was missed, correct them again later, or save them as a subtitle file (.srt).
- For languages other than English and Spanish there is an optional download (190 MB, once) that got more words right in our tests. Nothing is downloaded until you press the button.
- New: My rules. Switch on what must stay in every version, and Cutwillow checks it: your logo is always there, your ending stays the same, and the video never gets longer than you want. You see what broke and where, and the next request tells your assistant to put it right.
- You can also write rules in your own words, as many as you need. They go to your assistant with every request, and Cutwillow says that it can't check those.
- Keep sets of rules with a name, such as Short videos and Lessons, and choose one for any video. One switch turns all rules of a video off and on again.
- New: Copy notes, beside Your notes. It copies them as a simple list with times, to send to a client or an editor.
- The check no longer says "no change found" for a change inside a part that was just added, such as a caption on a sentence that came back. It says that this wasn't checked. Earlier results are checked again.
- Undo now also works on changes from earlier versions: open your newest version and look under Changes from earlier versions. What you did after that change, such as adding captions, stays.
- A request to undo something now tells your assistant to keep captions on their words, also when a trimmed part comes back.
- Captions and Cut silences also work on an older version, in one step. The result is saved as your newest version, and the others stay as they are.
- When you ask for changes on an older version, Cutwillow says that what came after it won't be included.
- Cut silences is now a button of its own, in a Quick edits row under the video. It works right away: a video you haven't saved yet is kept as the original first, by itself.
- A new video is called Original (V1) as soon as you open it, and your first edit becomes V2. Cutwillow keeps a copy of the original by itself at your first edit, or when you copy a request for your assistant. Nothing in your saved versions changes.
- When you open the same video again under another name in the same folder, Cutwillow says so and offers to open the one you already have.
- Each new tool shows you how it works the first time you open it, in two or three short steps on your own video. After an update you see once what is new. Help has all of it again.
- The one-minute tour now also shows Undo, and where the new tools are.
- Saving a version says more clearly when to keep the files your assistant used.

## 0.5.3

- New: Find silences, under the new Tools button beside Play. It shows the long pauses in your video on a picture of the sound. Keep the ones you want, listen to the result, and save the shorter video as a new version. It's free and uses no AI, and the video you had stays as it was.
- After such a cut, the next request tells your assistant which parts were taken out, so a new render doesn't bring the silences back.
- Update now: from the next version on, one click downloads the new version, checks it, installs it and opens Cutwillow again. This time you still install it yourself.
- A video folder you copied or moved to another disk no longer looks changed.
- The message about a new version is smaller, in the app's own dark green. The steps after a download now also cover the warning that Microsoft Edge can show.

## 0.5.2

- The check now sees small changes, such as a different word in a title or caption. Before, only larger ones were found. Earlier results are checked again.
- It can still miss tiny words, a small change in something that moves or is on screen for only about a second, and a small change of color alone. Checking a long video takes about a third longer.

## 0.5.1

- Cutwillow tells you when a new version is out, with a Download button. Not now keeps it quiet for three days, and nothing installs by itself.
- A new tour: arrows point at the real buttons, and the light glides from one step to the next.
- The check no longer says "change found" for a missing change just because the change beside it is there. Earlier results are checked again.
- Help is now a small menu with the tour, a check for a new version, and a switch to turn that check off.
- After your third version, Cutwillow asks once whether you'd like to give it a star on GitHub.
- The installer closes a copy of Cutwillow that is still running, so updating doesn't stop halfway.

## 0.5.0

- Cutwillow now checks your assistant's list of changes against the video. Under each change it says whether a change was seen or heard there, and whether the length matches. It also points out what changed without being mentioned.
- Look: compares such a moment with the version before.
- `check` does the same for assistants, and the guide asks them to run it after saving.
- Opening a new version works after Cutwillow has been in the background for a while. Before, its helper could stop, and the window had to be closed and opened again.
- FFmpeg comes with the app. Nothing to install for exact frame steps.
- Times from ten minutes on no longer break onto two lines.

## 0.4.0

- New window: versions as a tree with pictures, changes and notes on one strip under the video, and the story of each version beside it.
- Compare in the same window with a slider, side by side or by flipping. After a cut, the older version stays in step.
- Ask to undo a single change. Mark the best version, or say why one didn't work; later requests mention it.
- Open notes follow along to the next version until they are fixed.
- A message with "See it" and "Compare" when an assistant saves a new version.
- Talk instead of typing: press T, say what should change, and Cutwillow writes it down. It is free and works without internet; your voice stays on your computer.
- A short tour on a sample film the first time you open Cutwillow. Press Help to see it again.
- Quick words for notes and larger text.
- A version can say how it was made (`--made`).
- Draw arrows, boxes and pen marks on a frame. They are saved on the note's still, and described in words for the assistant.
- Keep the project files with each version. Passwords and keys are left out.
- Bring back a version together with its project files. Unsaved work that gets replaced is kept.
- Start a separate video from any version. The original lists the videos that grew from it.
- Changes keep their place in the video, the seconds they cut or added, and the note they fix.
- A library of requests and templates with blanks to fill in.
- Set up a project so its assistant saves versions by itself.

## 0.3.0

First public release.

- Timed notes with stills, and a ready-made request for your assistant.
- Versions with prompts, changes and the notes they fixed.
- Side-by-side comparison, and bringing back any version as a new file.
- Commands and a guide for AI assistants.
- Opens notes made with Frame Notes, the private tool Cutwillow grew from.
