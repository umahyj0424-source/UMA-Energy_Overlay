# Bundled components and build provenance

UTL Energy Overlay is an independent fan utility. No game assets, recordings or private configuration are included.

- Python (PSF) and Tcl/Tk — https://docs.python.org/3/license.html and https://www.tcl-lang.org/software/tcltk/license.html
- Pillow — https://github.com/python-pillow/Pillow/blob/main/LICENSE
- Python MSS — https://github.com/BoboTiG/python-mss/blob/main/LICENSE.txt
- PyInstaller bootloader — https://pyinstaller.org/en/stable/license.html
- Tesseract OCR and tessdata_fast (Apache 2.0) — https://github.com/tesseract-ocr/tesseract and https://github.com/tesseract-ocr/tessdata_fast . Apache text in packaging_win/Apache-2.0.txt. Model commit 923915d4ced2a7235221788285785a29c4a42d4a.
- Windows OCR binaries and dependent libraries from UB Mannheim 5.4.0.20240606 — https://github.com/UB-Mannheim/tesseract/wiki . Extracted without executing the installer. The build checks the installer, binary and model against SHA-256 values recorded in packaging_win/build.py. Cross-check https://github.com/Tuvima/tuvima-library/blob/main/tools/tesseract/README.md .
- macOS OCR binaries and native dependencies from Homebrew — https://formulae.brew.sh/formula/tesseract
- Windows installer built with Inno Setup — https://jrsoftware.org/isinfo.php
- Android uses bundled ML Kit text recognition — https://developers.google.com/ml-kit/vision/text-recognition/v2/android

These notices do not license the application's original code. Review the actual native and Android dependency notices and redistribution obligations for each target before any public release. Include third-party notices alongside distributed binaries.
