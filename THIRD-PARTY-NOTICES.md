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

Star Citizen is a trademark of Cloud Imperium Rights LLC. This project is not made by, endorsed by or connected to
Cloud Imperium Games, Roberts Space Industries or WINCTRL. It doesn't include anything from the game: the telemetry's
format is read from your own copy of the game when the app runs, and kept only on your PC.
