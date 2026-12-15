# 러너 테스트

러너(`runner/`)가 제대로 동작하는지 확인하는 개발용 테스트입니다. 수강생과 Codex는 쓰지 않습니다.

실행: 실습 레포 최상위에서 `python -m pytest runner-tests -q`

- `fake_codex.py`: 실제 Codex 대신 쓰는 가짜 실행기. 모델을 부르지 않고 같은 형식의 이벤트를 내보냅니다.
- `real-logs/`: Windows에서 실제 Codex를 실행해 받은 기록. 이벤트 형식의 기준입니다.
  세션 기록은 호출별 token 숫자만 남기고 나머지(계정 식별자, 시스템 안내문)는 저장하지 않았습니다.
  기록에 있던 Windows 계정 이름은 `codexuser`로 바꿨습니다.
