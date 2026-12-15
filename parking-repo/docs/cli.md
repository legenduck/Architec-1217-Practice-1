# CLI 메모

송다은 / 1.6.0 기준.

정산기와 앱은 JSON을 바로 파싱한다. 필드 이름을 바꾸거나 지우려면 연동하는 쪽과 먼저 얘기해야 한다.

## 실행과 옵션

설치한 환경에서는 `parkfee`, 소스 경로를 잡은 환경에서는 `python -m parkfee`.

```powershell
parkfee --data-dir data --log-level DEBUG calc --lot HJ-01 --plate 12가3456 --entry 2026-09-01T09:00 --exit 2026-09-01T11:05 --format json
```

`--data-dir`와 `--log-level`은 명령 이름 앞에 쓴다. `--data-dir`를 생략하면 `PARKFEE_DATA_DIR`, 그것도 없으면 `data`를 본다. 로그 수준 기본값은 WARNING.

## calc

필수 인자: `--lot`, `--plate`, `--entry`, `--exit`

| 선택 인자 | 값 | 생략하면 |
|---|---|---|
| `--vehicle-type` | general, compact, low-emission | general |
| `--reduction` | none, disabled, veteran | none |
| `--member` | 값 없는 플래그 | 비회원 |
| `--format` | text, json | text |

시각은 `2026-09-01T09:00`, `2026-09-01 09:00:30` 형태를 받는다. 공백이 있으면 따옴표로 감싼다. 모두 KST.

연세타워 125분, 경형 차량, 멤버십:

```
[연세파킹 주차 영수증]
주차장   : 연세타워 (HJ-01)
차량번호 : 12가3456
입차     : 2026-09-01 09:00
출차     : 2026-09-01 11:05
주차시간 : 2시간 5분
주차요금 : 7,000원
할인     : 경형 자동차 감면 30% -2,100원
할인     : 연세 멤버십 10% -490원
결제금액 : 4,400원 (공급가액 4,000원 / 부가세 400원)
```

```json
{
  "lot_id": "HJ-01",
  "lot_name": "연세타워",
  "plate": "12가3456",
  "entry_at": "2026-09-01T09:00:00",
  "exit_at": "2026-09-01T11:05:00",
  "parked_minutes": 125,
  "charge": 7000,
  "discounts": [
    {"type": "reduction", "name": "경형 자동차 감면 30%", "amount": 2100},
    {"type": "membership", "name": "연세 멤버십 10%", "amount": 490}
  ],
  "total": 4400,
  "vat": {"supply": 4000, "tax": 400},
  "grace": false,
  "season_pass": false
}
```

`charge`는 할인 전 요금, `total`은 최종 결제 금액. 회차나 정기권이면 charge도 0이다.

## batch

```powershell
parkfee batch data/samples/sessions_2026-09-01.csv --format json
```

출력 `lots`에는 주차장별 `lot_id`, `lot_name`, `sessions`, `free_sessions`, `charge`, `discount`, `revenue`가 들어가고, 최상위에 `total_sessions`, `total_revenue`가 있다. 순서는 주차장 ID 순. 입력 열은 data-model.md에 있다.

## coupon show

```powershell
parkfee coupon show HJM-2609-0001 --format json
```

`code`, `kind`, `value`, `lot_id`, `partner`, `valid_from`, `valid_until`, `description`. 1.6.0에서 추가했다.

## 종료 코드

결과는 stdout, 로그와 오류는 stderr.

| 종료 코드 | 구분 |
|---|---|
| 0 | 정상 |
| 2 | 옵션 누락, 잘못된 선택값 |
| 3 | 입력 및 조회 오류, E1xxx·E2xxx |
| 4 | 데이터 파일 오류, E3xxx |
