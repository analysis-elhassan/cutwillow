# Free software inside Cutwillow

Everything here runs on your computer.

## FFmpeg

Cutwillow uses FFmpeg (https://ffmpeg.org) to compare versions, to find and cut silences, to put captions on a video, and to read the length and frame rate of videos. FFmpeg belongs to its authors, not to Cutwillow, and is licensed under the GNU Lesser General Public License, version 3. The license is in `cutwillow/ffmpeg/LICENSE.txt` inside the app.

- It is an unchanged build, without GPL or nonfree parts, run as a separate program. You may replace the files in that folder with your own build.
- Source code: https://github.com/FFmpeg/FFmpeg/tree/7adfbe40dc, also attached to each Cutwillow release as `ffmpeg-source.tar.gz`.
- Build, with its options and the libraries it includes: https://github.com/BtbN/FFmpeg-Builds/releases/tag/autobuild-2026-10-31-12-59

The Talk button and captions use the next two.

## whisper.cpp

https://github.com/ggml-org/whisper.cpp

MIT License

Copyright (c) 2023-2026 The ggml authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Whisper models, by OpenAI

https://github.com/openai/whisper, converted for whisper.cpp at https://huggingface.co/ggerganov/whisper.cpp

The base model is in the app. The small model is only downloaded when you ask for better words in captions.

MIT License

Copyright (c) 2022 OpenAI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

The Windows app also includes Microsoft's Visual C++ runtime files, which whisper.cpp needs.
