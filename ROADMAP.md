# Roadmap

Rough order, open to change. If you want to work on one, open an issue first so we can agree on the shape.

1. **FFmpeg built in**, so nobody has to install it. It makes these possible:
   - automatic subtitles, together with the speech tool behind the Talk button
   - a strip showing where two versions differ
   - small preview copies, so big 4K videos play smoothly
   - finding long silences, black frames and frozen frames, and checking loudness
   - more video formats
2. **Scene finder.** Jump from one scene change to the next, perhaps with PySceneDetect.
3. **Storage control.** Show the size of each version and remove old ones when you say so.
4. **macOS and Linux.** Much of the code is ready for it, but nobody has tested it.

Not planned: a manual timeline editor, required accounts, or uploading videos.
