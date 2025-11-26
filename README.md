# Discord Channel Capture Tool

이 도구는 Discord 채널의 채팅 내역을 스크롤하며 자동으로 캡처하고, 텍스트를 추출하여 Markdown으로 저장하는 Python 스크립트입니다.

## 주요 기능

*   **자동 스크롤 및 캡처**: 과거 내역을 자동으로 로딩하고 위에서부터 아래로 스크롤하며 캡처합니다.
*   **스마트 로딩**: 네트워크 지연이나 로딩 정체를 감지하여 자동으로 재시도하고 스크롤을 조절합니다.
*   **중복 방지 및 이어쓰기**: 이전에 캡처한 지점을 기억하여 중복 캡처를 방지하고, 마지막 지점부터 이어서 캡처합니다.
*   **데이터 추출**:
    *   스크린샷 (`.png`)
    *   채팅 내역 텍스트 (`.md`)
    *   페이지 원본 소스 (`.mhtml`, JS/CSS 포함)
*   **에러 핸들링**: 캡처 중 오류 발생 시 로그와 당시 화면을 별도 폴더에 저장합니다.

## 설치 방법

1.  Python 3.8 이상이 필요합니다.
2.  필요한 패키지를 설치합니다.

```bash
pip install -r requirements.txt
playwright install chromium
```

## 사용 방법

```bash
python discord_capture.py -u <DISCORD_CHANNEL_URL> -d <OUTPUT_DIRECTORY>
```

*   `-u`, `--url`: 캡처할 Discord 채널의 URL (예: `https://discord.com/channels/123.../456...`)
*   `-d`, `--dir`: 결과물을 저장할 폴더 경로 (생략 시 `discord_YYYYMMDD_HHMMSS` 형식으로 자동 생성)
*   `-o`, `--out`: (선택) 기본 파일명 접두사 (기본값: `capture.png`)

### 예시

```bash
python discord_capture.py -u https://discord.com/channels/123456789/987654321 -d my_channel_backup
```

## 주의 사항

*   **로그인**: 스크립트 실행 시 브라우저가 열리면 Discord에 로그인을 해야 합니다. 로그인 세션은 `discord_session` 폴더에 저장되어 다음 실행 시 유지됩니다.
*   **창 크기**: 캡처 품질을 위해 브라우저 뷰포트 높이가 5000px로 설정되어 있습니다.

## 결과물 구조

지정한 출력 폴더 내에 다음과 같은 파일들이 생성됩니다.

*   `capture_001.png`, `capture_002.png` ... : 스크린샷
*   `capture.md` : 추출된 채팅 텍스트 (Markdown)
*   `capture_final.mhtml` : 최종 페이지 소스 (MHTML)
*   `capture_meta.json` : (루트 폴더) 캡처 상태 저장 파일

## 라이선스

MIT License
