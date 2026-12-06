# parkfee 구조

김민준, 2026-08-25. 1.6.0 소스 보면서 갱신.

parkfee는 입출차 기록과 차량 조건을 받아 금액을 계산하고, 그 결과를 출력하거나 일별로 모은다. 카드 승인, 차단기, 쿠폰 발급은 다른 시스템이 한다. 라이브러리와 CLI로 배포하지만 계산 코드는 하나다.

```
정산기 ─┐
앱 ─────┼─> parkfee (CLI / 라이브러리) ─> 금액
배치 ───┘        ^
                 └ data/ (요금표, 쿠폰, 정기권)
```

## 코드 찾을 때

| 위치 | 담당하는 것 |
|---|---|
| `presentation/cli.py` | argparse 인자 정의, 저장소와 서비스 조립 |
| `presentation/formatters.py` | 텍스트와 JSON 출력 |
| `application/checkout.py` | 출차 한 건의 정산 |
| `application/settlement.py` | 출차 결과를 주차장별로 집계 |
| `application/ports.py` | 쿠폰·정기권 저장소 인터페이스 |
| `pricing/charge.py` | 시간제·정액제 요금 방식 |
| `pricing/discount.py`, `pipeline.py` | 할인 정책과 순차 적용 |
| `pricing/rounding.py` | 결제 금액 절사, 부가세 분리 |
| `pricing/schedule.py` | 요금표와 주차장 설정 타입 |
| `domain/` | Money, 세션, 쿠폰, 정기권, 영수증, 오류 |
| `infrastructure/` | JSON·CSV를 읽고 도메인 객체로 변환 |

모두 `src/parkfee/` 아래다.

## 계층

domain은 다른 계층을 모른다. pricing은 domain을, application은 domain, pricing, ports를 쓴다. infrastructure가 파일 형식을 맡고, presentation이 구체적인 구현을 연결한다.

계산 중에는 파일을 열거나 현재 시각을 보지 않는다. 같은 세션과 같은 설정이면 같은 결과가 나온다. 정산기가 인터넷 없이도 계산해야 해서 외부 패키지는 쓰지 않는다.

## 출차 한 건이 지나가는 길

1. `calc`에서 ParkingSession을 만든다.
2. `CheckoutService.checkout()`이 주차장 설정을 찾는다.
3. 정기권과 회차를 확인하고, 해당하면 0원 Receipt를 돌려준다.
4. 요금 방식으로 요금을 계산하고 할인 파이프라인을 돌린다.
5. 절사와 부가세 분리를 거쳐 Receipt를 돌려준다.
6. formatter가 Receipt를 텍스트나 JSON으로 바꾼다.

## 일일 집계

DailySettlementService는 각 세션을 같은 CheckoutService에 넘긴다. LotSummary가 건수와 금액을 모은다.
