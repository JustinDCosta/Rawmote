# Third-party notices

Rawmote itself is under the MIT licence. It uses the work of others, under their own licences.

## Part of the source code

**Windows classic samples** by Microsoft: `laptop/unlock/RawmoteUnlock.cpp` follows the structure of the credential provider sample.
<https://github.com/microsoft/Windows-classic-samples>

> The MIT License (MIT)
>
> Copyright (c) Microsoft Corporation
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Fetched when Rawmote is built

| Project | Licence | Used for |
| --- | --- | --- |
| [React](https://react.dev) | MIT | The app |
| [B612](https://github.com/polarsys/b612), [Inter](https://github.com/rsms/inter), [Atkinson Hyperlegible Next](https://github.com/googlefonts/atkinson-hyperlegible-next), [IBM Plex Sans](https://github.com/IBM/plex), [Nunito](https://github.com/googlefonts/nunito), [Bitter](https://github.com/solmatas/BitterPro) and [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono), packaged by [Fontsource](https://fontsource.org) | SIL Open Font License 1.1 | The fonts of the app |
| [FastAPI](https://fastapi.tiangolo.com) | MIT | The server |
| [Uvicorn](https://www.uvicorn.org) | BSD 3-Clause | The server |
| [HTTPX](https://www.python-httpx.org) | BSD 3-Clause | Asking the model |
| [py_webauthn](https://github.com/duo-labs/py_webauthn) | BSD 3-Clause | Passkeys |
| [TinyTuya](https://github.com/jasonacox/tinytuya) | MIT | Switching the plug |
| [tuya-device-sharing-sdk](https://github.com/tuya/tuya-device-sharing-sdk) | MIT | Fetching the key of the plug |
| [pywebpush](https://github.com/web-push-libs/pywebpush) | MPL 2.0 | Notifications |
| [Pillow](https://python-pillow.org) | MIT-CMU | Screenshots |
| [cryptography](https://cryptography.io) | Apache 2.0 or BSD 3-Clause | Certificates and signatures |
| [Segno](https://github.com/heuer/segno) | BSD | QR codes |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) | Apache 2.0 | Reading text on screenshots |

Only the build itself uses the stub library of the [Android SDK](https://developer.android.com/studio/terms) (Android SDK licence) and [D8](https://r8.googlesource.com/r8) (BSD 3-Clause), which turns Java into what Android runs. Neither becomes part of Rawmote.

The way to sign in with a QR code from the Smart Life app was worked out by the Tuya integration of [Home Assistant](https://github.com/home-assistant/core) (Apache 2.0).
