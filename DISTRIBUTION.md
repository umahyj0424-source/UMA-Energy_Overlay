# GitHub 첫 배포 안내

## 1. 빈 저장소에 올리기

추천 저장소 이름은 UTL-Energy-Overlay입니다. 첫 빌드와 실기기 검증 전에는 비공개 저장소를 권장합니다. GitHub에서 README, .gitignore, LICENSE를 추가하지 않고 빈 저장소를 만듭니다.

ZIP을 풀고 README.md와 .github가 있는 폴더에서 PowerShell을 엽니다. 아래 명령은 빈 저장소를 위한 것입니다. 마지막 두 줄은 입력한 주소로 소스를 올립니다.

```powershell
git init -b main
git add .
git status --short
git ls-files .github/workflows/build.yml
git commit -m "Prepare UTL Energy Overlay 0.9.1 for three platforms"
$repo = Read-Host "GitHub HTTPS repository URL"
git remote add origin $repo
git push -u origin main
```

git ls-files 결과에 .github/workflows/build.yml이 있어야 합니다. ZIP 자체를 업로드하거나 최상위 폴더를 한 단계 더 넣으면 워크플로가 인식되지 않습니다. 개인 파일이 git status에 보이면 커밋 전에 제외하세요. 기존 저장소라면 먼저 복제한 후 그 안에 소스를 복사하고 차이를 검토하세요. 강제 푸시는 필요 없습니다.

## 2. 빌드 확인

main 또는 master에 push하면 GitHub의 Actions → Build apps가 시작됩니다. Actions 사용이 허용된 저장소에서 수동 Run workflow로도 실행할 수 있습니다. 호스팅 러너는 계정의 Actions 사용량을 소비할 수 있습니다. 세 작업은 독립적으로 실행합니다. 완료된 실행의 Artifacts에서 성공한 결과를 받으세요.

- Windows-x64에 일반 exe와 Setup.exe, 고지문, 체크섬이 들어갑니다. OCR과 언어 데이터는 빌드 도중 검증 후 포함합니다. 원본 다운로드에 실패하면 주소와 상위 배포처를 확인하고 해시 검사를 유지하세요.
- Android-preview는 테스트용 디버그 서명입니다. 러너마다 키가 달라질 수 있어 이전 테스트 APK에 덮어쓰기 설치가 실패할 수 있습니다. 일반 배포에 쓰려면 아래의 고정 서명 키로 별도 빌드하세요.
- macOS-preview 안의 ZIP이 앱 번들입니다. 앱 내부 링크를 보존하기 위해 안쪽 ZIP을 그대로 사용하세요. 기본 빌드 대상은 macos-15 러너의 CPU입니다.
- workflow 권한은 contents read입니다. 자동 공개, GitHub Releases 생성, 저장소 변경은 없습니다.

## 3. 로컬에서 빌드하기

- Windows x64는 Python 3.13, 7-Zip, Inno Setup 6.3 이상을 준비한 후 BUILD_WINDOWS.bat를 실행합니다. 결과물은 release 폴더에 생성됩니다. INSTALL.bat와 START.bat는 개발용 소스 실행에만 씁니다.
- macOS는 Homebrew와 Tk를 포함한 Python 3.13 환경에서 python -m pip install -r requirements-build.txt 실행 후 bash packaging_mac/build.sh를 실행합니다. 필요한 경우 Homebrew로 Tesseract를 설치합니다.
- Android는 Android Studio에서 android 폴더를 열거나, JDK 17과 Android SDK 35, Gradle 8.11.1로 gradle -p android :app:testDebugUnitTest :app:assembleDebug를 실행합니다. 프로젝트는 설치된 Gradle을 사용합니다. GitHub에서는 Actions가 버전을 맞춥니다.

## 4. 공개 전 확인

1. Windows에서 Python과 Tesseract가 없는 PC를 사용해 일반 EXE 실행, 설치, 새로 시작, 설정 유지, 제거를 점검합니다. 현재 코드 서명 인증서는 포함되어 있지 않습니다.
2. Android 실제 기기에서 화면 공유 시작과 종료, 다른 앱 위에 표시, 패널 위치, 체력 변동, 회전 시 정리, 공유 중지 후 캡처 해제를 확인합니다. 동일한 키로 서명한 업데이트 설치도 시험합니다.
3. macOS에서 권한 허용 후 Retina 배율과 영역 좌표가 맞는지 확인합니다. Developer ID 서명과 Apple 공증 및 최종 파일의 체크섬은 공개 전에 별도로 처리합니다.
4. 71→56→44는 소모 27, 60→45→55→35는 소모 35, 83→103은 회복 20입니다. 파란 예상치, 0 오판, 연속 미세 변화도 함께 점검합니다.
5. 각 플랫폼의 배포 대상 라이브러리 고지와 원본 코드 공개 범위를 검토합니다. 이 프로젝트 자체의 라이선스는 소유자가 결정할 수 있도록 미지정했습니다.
6. 확인한 플랫폼만 GitHub Releases → Draft a new release에서 v0.9.1 태그를 선택하거나 새로 만들고 Pre-release로 시작합니다. 테스트한 파일, 필요한 고지문과 체크섬을 첨부합니다. 새 태그 push도 빌드를 실행하므로 이미 검증한 산출물과 혼동하지 마세요.

## Android 정식 서명

android/app/build.gradle은 UTL_STORE(키 저장소 절대 경로), UTL_STORE_PASSWORD, UTL_ALIAS, UTL_KEY_PASSWORD 환경변수가 설정된 개발자 환경에서 release 빌드에 서명을 적용합니다. Android Studio의 Generate Signed Bundle or APK도 사용할 수 있습니다. 비밀번호, 키 파일 또는 환경변수 덤프는 Git에 넣지 마세요. 키는 안전하게 백업하고 업데이트에서도 유지하세요.

```sh
gradle -p android :app:assembleRelease
```

출력은 android/app/build/outputs/apk/release에 있습니다. unsigned 결과물은 배포하지 마세요. 다음 버전은 runtime.py의 VERSION, android/app/build.gradle의 versionName과 versionCode를 함께 갱신하세요.

## iPhone 검토 항목

이번 버전에 iOS 코드는 없습니다. 우선 화면 녹화 파일을 가져와 숫자 변화를 기기 안에서 분석하는 방안을 검토합니다. 실시간 기능은 ReplayKit 확장, 사용자 동의, 다른 앱 사용 중 결과 표시 가능 범위, 리소스와 심사 요건을 별도 실험한 뒤 결정합니다. Android의 자유 이동 패널과 같은 사용 경험은 아직 확인되지 않았습니다.

## 참고 문서

- https://pyinstaller.org/en/stable/
- https://developer.android.com/media/grow/media-projection
- https://developers.google.com/ml-kit/vision/text-recognition/v2/android
- https://developer.android.com/build/releases/past-releases/agp-8-9-0-release-notes
- https://developer.apple.com/documentation/replaykit
