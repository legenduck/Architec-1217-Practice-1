# 데이터 파일 형식

송다은 / 2026-08-25

`--data-dir`로 준 폴더를 읽는다. 없으면 `PARKFEE_DATA_DIR`, 둘 다 없으면 현재 위치의 `data/`. 모두 UTF-8.

| 파일 | 내용 | 공급하는 쪽 |
|---|---|---|
| fee_schedules.json | 주차장별 요금표, 감면율, 절사 단위 | 기획 승인 후 정산플랫폼팀 |
| coupons.json | 발급된 쿠폰 | 제휴운영 시스템, 매일 05:00 |
| season_passes.json | 등록 차량의 정기권 기간 | 운영팀, 매일 05:00 |

## fee_schedules.json

```json
{
  "version": "2026-08-01",
  "rounding_unit": 100,
  "reduction_rates": {"disabled": 50, "veteran": 50, "compact": 30, "low-emission": 30},
  "lots": [
    {
      "lot_id": "HJ-01",
      "name": "연세타워",
      "charge": {"type": "standard", "base_minutes": 30, "base_fee": 2000, "unit_minutes": 10, "unit_fee": 500, "daily_max": 25000},
      "grace_minutes": 10,
      "membership_rate": 10
    },
    {
      "lot_id": "HJ-03",
      "name": "연세역 환승주차장",
      "charge": {"type": "daily-flat", "daily_fee": 6000},
      "grace_minutes": 10,
      "membership_rate": 0
    }
  ]
}
```

두 주차장만 발췌했다. `version`은 배포 묶음 이름이고 규정의 판 번호와는 상관없다. 금액은 원, 시간은 분, 할인율은 퍼센트. 계산 방식은 `charge.type`으로 고른다.

## coupons.json

```json
[
  {
    "code": "HJM-2609-0001",
    "kind": "time",
    "value": 60,
    "lot_id": "HJ-02",
    "partner": "연세시네마",
    "valid_from": "2026-09-01T00:00:00",
    "valid_until": "2026-09-30T23:59:59"
  }
]
```

| 항목 | 값 |
|---|---|
| kind | time 또는 amount |
| value | time이면 분, amount이면 원 |
| lot_id | 발급 주차장 |
| valid_from, valid_until | KST, 타임존 표시 없음 |

사용 여부는 들어 있지 않다. 제휴운영 시스템이 따로 관리한다.

## season_passes.json

```json
[
  {"plate": "34나5678", "lot_id": "HJ-01", "start_date": "2026-09-01", "end_date": "2026-09-30"}
]
```

파일이 없으면 정기권이 없는 것으로 본다.

## 일일 집계 CSV

첫 줄은 헤더. 샘플은 `data/samples/sessions_2026-09-01.csv`.

| 열 | 필수 | 값 |
|---|---|---|
| lot_id | 예 | 주차장 ID |
| plate | 예 | 차량번호 |
| entry_at | 예 | 입차 시각 |
| exit_at | 예 | 출차 시각 |
| vehicle_type | 아니오 | general, compact, low-emission |
| reduction | 아니오 | none, disabled, veteran |
| member | 아니오 | Y 또는 N |

비워 두면 일반 차량, 감면 없음, 비회원.
