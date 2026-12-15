# 환경 설정 안내

`setup.bat`은 실습에 필요한 프로그램이 설치되어 있는지 확인하고, 프록시 설정을 넣어 줍니다. 프로그램을 대신 설치하지는 않습니다.

창에 **조치 필요**로 나온 항목은 아래 안내대로 직접 해결한 뒤, **새 창에서** `setup.bat`을 다시 실행하세요.

## setup.bat이 하는 일

| 묶음 | 확인하는 것 | 없으면 넣는 설정 |
|---|---|---|
| 사용자 환경 변수 | | `HTTP_PROXY`, `HTTPS_PROXY` |
| Python | 3.10 이상이 설치되어 있는지 | pip 프록시 |
| Codex CLI | 설치되어 있는지, 버전 | |
| Node.js | 22.15.0 이상이 설치되어 있는지 | `NODE_OPTIONS`, npm 프록시 |
| PowerShell | | 실행 정책(RemoteSigned) |

- 이미 들어 있는 설정은 바꾸지 않습니다. 프록시 환경 변수에 같은 주소가 `http://` 없이 들어 있을 때만 `http://`를 붙여 다시 넣습니다. 다른 주소가 들어 있을 때 바꾸는 방법은 아래 "설정 불일치"에 있습니다.
- Node.js 묶음은 Node.js가 필요한 경우에만 나옵니다. Codex CLI가 npm으로만 설치되어 있는데 Node.js가 없거나 낮은 버전일 때, 그리고 npm으로 설치한 Codex CLI가 낮은 버전일 때입니다.
- 새로 넣은 설정은 새로 여는 창부터 적용됩니다.

## 조치 필요가 나왔을 때

### Python: "미설치" 또는 "버전 미달"

1. <https://www.python.org/downloads/windows/>에서 Python 3.10 이상의 Windows installer (64-bit)를 받아 설치합니다.
2. 설치 첫 화면에서 **Add python.exe to PATH**를 선택합니다.
3. 새 창에서 `setup.bat`을 다시 실행합니다.

### Codex CLI: "미설치"

아래 두 방법 중 하나로 설치합니다.

| 방법 | 명령 | Node.js |
|---|---|---|
| 설치 스크립트 | `powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 \| iex"` | 필요 없음 |
| npm | `npm install -g @openai/codex` | 필요함 |

설치한 뒤 새 창에서 `codex login`을 실행해 로그인합니다. 그다음 `setup.bat`을 다시 실행합니다.

### Codex CLI: "낮은 버전"

0.166.0 이하는 파일 수정이 실패하는 문제가 보고된 버전입니다. 설치한 방법에 맞춰 업데이트합니다.

| 설치한 방법 | 명령 |
|---|---|
| 설치 스크립트 (창에 `exe`로 나옴) | `codex update` |
| npm (창에 `npm`으로 나옴) | `npm install -g @openai/codex@latest` |

### Codex CLI: "실행 안 됨"

`codex --version`이 실패한 것입니다. 위의 "미설치" 방법으로 다시 설치합니다.

### Node.js: "미설치" 또는 "버전 미달"

둘 중 하나를 합니다.

- <https://nodejs.org/ko/download>에서 LTS(22.15.0 이상)를 설치하고, 새 창에서 `setup.bat`을 다시 실행합니다.
- Codex CLI를 설치 스크립트로 다시 설치합니다. 이 방법은 Node.js가 필요 없습니다.

### "설정 불일치"

프록시 설정(`HTTP_PROXY`, `HTTPS_PROXY`, pip proxy, npm proxy)에 다른 주소가 이미 들어 있다는 뜻입니다. `setup.bat`을 그냥 실행해서는 이 값이 바뀌지 않습니다.

1. 기존 값이 다른 용도로 필요한 것인지 먼저 확인합니다.
2. 바꿔도 되면 `setup.bat`이 있는 폴더에서 CMD 창을 엽니다. 탐색기의 주소 칸에 `cmd`를 입력하고 Enter를 누르면 됩니다.
3. 불일치로 나온 항목에 맞는 명령을 실행합니다.

| 불일치로 나온 항목 | 명령 |
|---|---|
| `HTTP_PROXY`, `HTTPS_PROXY` | `setup.bat --set-proxy http` |
| pip proxy | `setup.bat --set-proxy pip` |
| npm proxy, npm https-proxy | `setup.bat --set-proxy npm` |

- 여러 개는 이어 적습니다. 예: `setup.bat --set-proxy http pip`
- 바꾼 항목은 창에 "변경 완료"로 나오고, 이전 값이 함께 나옵니다. 되돌려야 할 때를 위해 적어 두세요.

### "적용 실패"

pip 또는 npm의 프록시 설정을 넣지 못한 것입니다. 창의 **조치 사항**에 나온 명령을 직접 실행합니다.

### "점검 오류"

점검하는 중에 예상하지 못한 오류가 난 것입니다. 창의 화면을 조교에게 보여 주세요.

## 조치 필요가 아닌 표시

| 표시 | 뜻 |
|---|---|
| 적용 완료 | 이번에 새로 넣은 설정입니다. 새 창부터 적용됩니다. |
| 변경 완료 | `--set-proxy`로 실행해서 다른 주소를 실습용 프록시로 바꾼 설정입니다. 새 창부터 적용됩니다. |
| 보류 | 앞의 항목(Python이나 Node.js 설치)이 해결되어야 진행되는 항목입니다. 해결한 뒤 다시 실행하면 진행됩니다. |
| 참고 | PowerShell 실행 정책을 바꾸지 못한 경우입니다. 실습 진행에는 영향이 없습니다. PowerShell 창에서 `codex`를 직접 실행할 때 막히면 CMD 창을 쓰세요. |

## 그래도 안 될 때

`setup.bat` 창의 화면을 조교에게 보여 주세요.
