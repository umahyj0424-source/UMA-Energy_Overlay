#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(python -c 'from runtime import VERSION;print(VERSION)')
if [[ "${GITHUB_REF:-}" == refs/tags/* && "$GITHUB_REF" != "refs/tags/v$version" ]]; then
  echo "Tag must match v$version"; exit 1
fi
python -m unittest discover -s tests -v
if ! brew list --versions tesseract >/dev/null; then brew install tesseract; fi
prefix=$(brew --prefix tesseract)
dll=$(find -L "$prefix/lib" -type f -name 'libtesseract.*.dylib' -print -quit)
test -f "$dll"
mkdir -p build/vendor/ocr/tessdata release
python - <<'PY'
from packaging_win.build import download,DATA_URL,DATA_HASH,OCR
download(DATA_URL, OCR/"tessdata"/"eng.traineddata",DATA_HASH)
PY
python -m PyInstaller --clean --noconfirm --windowed --onedir --noupx \
    --osx-bundle-identifier dev.utl.energy.overlay --name UTL-Energy-Overlay \
    --collect-submodules mss --add-binary "$prefix/bin/tesseract:ocr" \
    --add-binary "$dll:ocr" \
    --add-data 'build/vendor/ocr/tessdata/eng.traineddata:ocr/tessdata' \
    --add-data 'THIRD_PARTY.md:notices' --add-data 'packaging_win/Apache-2.0.txt:notices' energy_overlay.py
app=dist/UTL-Energy-Overlay.app
plist="$app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $version" "$plist" || /usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string $version" "$plist"
codesign --force --deep --sign - "$app"
codesign --verify --deep --strict "$app"
"$app/Contents/MacOS/UTL-Energy-Overlay" --self-test
file="UTL-Energy-Overlay-$version-macOS-$(uname -m).zip"
ditto -c -k --sequesterRsrc --keepParent "$app" "release/$file"
(cd release && shasum -a 256 "$file" > SHA256SUMS-mac.txt)
