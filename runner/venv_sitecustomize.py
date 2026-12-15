"""실습 가상환경(.venv)에 sitecustomize.py로 복사해 넣는 파일. 러너가 import하지 않는다.

start.py가 윈도우에서 이 Python의 mkdir(mode=0o700)이 "만든 사람만 접근" 폴더를 만드는 것을 확인했을 때만
.venv/Lib/site-packages/sitecustomize.py로 복사한다.
그러면 가상환경의 Python이 시작할 때마다 이 파일을 읽는다.

까닭: 윈도우의 일부 Python(3.12.10과 3.14에서 확인, 공식 문서에는 3.13부터라고 적혀 있다)에서 mkdir(mode=0o700)은
위 폴더의 권한을 물려받지 않고 "만든 사람과 관리자만 접근" 권한을 붙인다. Codex의 unelevated 샌드박스는 Codex가 작업 폴더와 %TEMP%에
붙여 둔 샌드박스 허용 권한을 물려받은 폴더만 쓸 수 있어서, pytest가 이렇게 만드는 임시 폴더(tmp_path)를
샌드박스 안에서 쓰지 못하고 테스트가 PermissionError로 막힌다.
이 파일은 mode=0o700일 때 mode를 빼고 만들게 해서, 위 폴더의 권한을 물려받게 한다.
다른 mode 값은 윈도우에서 원래 무시되므로 그대로 넘긴다.
"""

import os
import sys

if sys.platform == "win32":
    _original_mkdir = os.mkdir

    def _mkdir(path, mode=0o777, *, dir_fd=None):
        if mode == 0o700:
            mode = 0o777
        return _original_mkdir(path, mode, dir_fd=dir_fd)

    os.mkdir = _mkdir
