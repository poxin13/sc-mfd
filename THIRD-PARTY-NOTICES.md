# Third-party software

SC-MFD.exe has these inside it. Each keeps its own license. Their source code is at the links below, and the app's
own source code is in this repository, so you can build the program yourself with different versions
(see `packaging/sc-mfd.spec`).

| Software | License | Source |
|---|---|---|
| Python | PSF License | https://www.python.org |
| pygame-ce | GNU LGPL 2.1 | https://github.com/pygame-community/pygame-ce |
| SDL 2, SDL_image, SDL_ttf, SDL_mixer (with pygame-ce) | zlib License | https://github.com/libsdl-org |
| FreeType (with pygame-ce) | FreeType License | https://freetype.org |
| libpng, libjpeg, libtiff, libwebp (with pygame-ce) | libpng, IJG, libtiff and BSD licenses | https://github.com/pygame-community/pygame-ce |
| libogg, Opus, opusfile, WavPack, libxmp, PortMidi (with pygame-ce) | BSD, MIT and LGPL licenses | https://github.com/pygame-community/pygame-ce |
| grpcio | Apache License 2.0 | https://github.com/grpc/grpc |
| protobuf | BSD 3-Clause | https://github.com/protocolbuffers/protobuf |
| PyInstaller (its bootloader starts the program) | GPL 2.0 with an exception that allows this | https://github.com/pyinstaller/pyinstaller |

pygame-ce is under the LGPL: you may replace it with your own build of it, by building SC-MFD.exe from this source code.

## Code and data from other projects

### PYAM Executive Hangar Status Tracker, by Xyxyll

The exec hangar widget works out the hangar's cycle the same way as [exec.xyxyll.com](https://exec.xyxyll.com), and
reads its timings from the site's `app.js`. That code is under the MIT License:

```
MIT License

Copyright (c) 2025 Xyxyll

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
```

### Star Citizen Wiki

`scmfd/ships.json`, the list of ship names and ejection seats, is made from the
[Star Citizen Wiki](https://star-citizen.wiki)'s data, which is under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The list is shared under the same license.

Star Citizen is a trademark of Cloud Imperium Rights LLC. This project is not made by, endorsed by or connected to
Cloud Imperium Games, Roberts Space Industries or WINCTRL. It doesn't include anything from the game: the telemetry's
format is read from your own copy of the game when the app runs, and kept only on your PC.
