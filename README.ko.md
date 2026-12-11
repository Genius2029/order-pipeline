

https://github.com/user-attachments/assets/e7185ce0-d272-47dc-b3f6-8f92b851743b

# Order Pipeline

[English](README.md)

주문을 즉시 접수하고, 결제·재고 처리·고객 알림은 RabbitMQ를 통해 비동기로 처리하는 이벤트 기반 주문 처리 백엔드입니다. 재시도, 데드 레터 큐(DLQ), 멱등성을 갖추고 있어 일부 구성 요소가 실패해도 시스템은 계속 동작합니다.

![CI](https://github.com/Genius2029/order-pipeline/actions/workflows/ci.yml/badge.svg)

<!-- 데모 영상 -->

**데모(약 60초):** 주문을 생성하면 고객에게 텔레그램 알림이 도착합니다. 이어서 RabbitMQ를 중지해도 주문은 계속 접수되고, 브로커가 복구되면 모든 알림이 전달됩니다.

## 만든 이유

결제, 재고 확보, 고객 알림을 하나의 HTTP 요청 안에서 처리하면 응답이 느려지고, 한 단계만 실패해도 주문 전체가 실패합니다. 이 프로젝트는 그 문제의 일반적인 해결 방식과, 그 과정에서 생기는 실제 장애 상황(이벤트 유실, 중복 전달, 재시도, 동시 구매)을 직접 구현하고 테스트하기 위해 만들었습니다.

결제 게이트웨이는 모의 구현이며 장애 발생 비율을 설정할 수 있습니다. 그 외의 부분은 모두 실제로 동작합니다.

## 주문 처리 흐름

```mermaid
flowchart LR
    Client["고객"] -->|"POST /orders"| API["API
https://github.com/user-attachments/assets/0cb86cff-3502-49f8-b623-0013b31db160

    API -->|"주문 + 이벤트<br/>(한 트랜잭션)"| DB[("PostgreSQL")]
    Relay["아웃박스 릴레이"] -->|"미발행 이벤트 조회"| DB
    Relay -->|"발행"| MQ{{"RabbitMQ"}}
    MQ --> Payment["결제 워커"]
    Payment -->|"상태 변경 + 이벤트"| DB
    MQ --> Stock["재고 워커"]
    MQ --> Notify["알림 워커"]
    Notify -->|"sendMessage"| Telegram["텔레그램"]
```

1. `POST /orders`: 재고를 원자적으로 확보하고, 주문과 `order.created` 이벤트를 한 트랜잭션으로 저장한 뒤 `201`로 응답합니다.
2. 아웃박스 릴레이가 이벤트를 RabbitMQ에 발행합니다.
3. 결제 워커가 결제를 처리하고 주문 상태를 갱신하며, 결과 이벤트(`order.paid` 또는 `order.failed`)를 기록합니다.
4. 결제에 실패하면 재고 워커가 확보했던 재고를 되돌리고, 결과와 관계없이 알림 워커가 텔레그램으로 고객에게 알립니다.
5. 제한 시간 안에 결제되지 않은 주문은 자동으로 만료 처리됩니다.

## 주요 기능

- 주문은 즉시 접수하고, 결제·재고·알림은 비동기로 처리
- 주문 시 재고를 원자적으로 확보하고, 결제 실패 또는 주문 만료 시 재고 반환
- 설정한 시간 안에 결제되지 않은 주문 자동 만료
- 가격은 서버에서 계산해 주문 항목마다 저장 (이후 가격이 바뀌어도 과거 주문은 그대로)
- 일회용 링크로 텔레그램 계정을 연결하고 주문 알림 수신
- 지연 재시도, 처리하지 못한 메시지를 따로 보관하는 데드 레터 큐(DLQ)
- Redis 상품 캐시, 로그인·가입·주문 생성 요청 횟수 제한
- 상태 확인 엔드포인트(`/health`, `/ready`)와 `order_id`가 포함된 구조화된 JSON 로그
- 관리자 전용 상품 관리, 고객은 본인 주문만 조회
- Alembic 마이그레이션, pytest, 실제 PostgreSQL·RabbitMQ를 사용하는 GitHub Actions CI

## 설계 결정

- **트랜잭셔널 아웃박스(Transactional Outbox).** 주문 저장과 이벤트 발행은 서로 다른 시스템에 대한 쓰기라서 하나의 트랜잭션으로 묶을 수 없습니다. 그 사이에 프로세스가 종료되면 아무도 처리하지 않는 주문이 남습니다. 그래서 이벤트를 비즈니스 변경과 같은 트랜잭션으로 DB에 기록하고, 별도의 릴레이가 발행합니다. RabbitMQ가 꺼져 있어도 주문은 접수됩니다.
- **최소 한 번 전달(at-least-once)과 멱등한 소비자.** 릴레이나 브로커는 같은 이벤트를 두 번 전달할 수 있습니다. 모든 이벤트에는 변하지 않는 `message_id`가 있고, 소비자는 중복을 안전하게 처리합니다. 결제는 조건부 `UPDATE ... WHERE status = 'new'`를, 재고 반환과 알림은 처리한 메시지 ID 기록을 사용합니다.
- **재고 초과 판매 방지.** `UPDATE product SET stock = stock - n WHERE id = ... AND stock >= n` 한 문장으로 확인과 차감을 동시에 처리합니다. 교착 상태(데드락)를 막기 위해 상품 ID 순서대로 처리하며, 주문이 거절되면 그 과정에서 확보한 재고는 모두 롤백됩니다.
- **오류를 종류별로 구분.** 카드 거절은 정상적인 결과입니다(주문 실패, 재고 반환, 고객 알림). 결제 게이트웨이 타임아웃은 일시적인 오류라서 지연 큐에서 최대 3회 재시도합니다. 형식이 잘못된 메시지나 존재하지 않는 주문은 영구 오류이므로 곧바로 DLQ로 보냅니다.
- **TTL과 데드 레터링으로 만든 지연 큐.** 소비자 큐마다 `.retry` 큐(메시지가 5초 뒤 원래 큐로 돌아감)와 사람이 확인해야 하는 `.dlq` 큐가 있습니다.
- **얇은 이벤트.** 이벤트에는 `order_id`만 담고, 소비자는 처리하는 시점의 최신 상태를 DB에서 읽습니다.
- **외부 호출 중에는 DB 연결을 점유하지 않습니다.** (결제 게이트웨이, 텔레그램)
- **Redis는 선택 사항(fail-open).** Redis가 없어도 API는 DB만으로 동작하며, 요청 횟수 제한만 건너뜁니다.

## 장애 시 동작

| 장애 상황 | 동작 |
|---|---|
| RabbitMQ 중단 | 주문은 계속 접수되고, 이벤트는 아웃박스에 쌓였다가 복구 후 전달됩니다 |
| 릴레이가 발행 직후 종료 | 같은 `message_id`로 다시 발행되며, 소비자가 중복을 무시합니다 |
| 결제 게이트웨이 타임아웃 | 5초 뒤 재시도, 3회 실패하면 DLQ로 이동 |
| 카드 거절 | 주문 `failed`, 재고 반환, 고객에게 알림 |
| 워커가 처리 중 종료 | 확인(ack)되지 않은 메시지가 큐로 돌아오고, 처리는 멱등합니다 |
| 중복 전달 | 조건부 업데이트 또는 처리 기록으로 건너뜀 |
| 고객이 봇을 차단 | 텔레그램 연결을 해제하고 재시도하지 않음 |
| 마지막 재고 1개에 구매자 2명 | 정확히 한 건만 성공 |
| 결제되지 않은 주문 | 제한 시간 후 만료, 재고 반환, 고객에게 알림 |
| Redis 중단 | 캐시와 요청 횟수 제한만 건너뛰고 API는 DB로 계속 동작 |

## 기술 스택

Python 3.13, FastAPI(비동기), SQLModel / SQLAlchemy 2 + asyncpg, PostgreSQL 16, Alembic, RabbitMQ(aio-pika), Redis, aiogram 3, pytest, Docker Compose, GitHub Actions

## 실행 방법

```bash
cp .env.example .env          # 값을 채워 넣습니다
docker compose up --build -d
```

API 문서: http://localhost:8000/docs · RabbitMQ 관리 화면: http://localhost:15672

회원가입 후 관리자로 지정하려면:

```bash
docker compose exec db psql -U postgres -d orders_db \
  -c "UPDATE \"user\" SET is_admin = true WHERE email = 'you@example.com';"
```

텔레그램 연결: `POST /me/telegram-link`로 받은 링크를 열고 Start를 누릅니다.

결제 워커를 3개로 늘리려면: `docker compose up -d --scale payment-worker=3`

## 테스트

```bash
pip install -r requirements-dev.txt
pytest                  # 별도의 *_test 데이터베이스가 필요합니다
pytest -m integration   # 실행 중인 RabbitMQ가 필요합니다
```

푸시할 때마다 GitHub Actions가 마이그레이션을 빈 DB에 적용하고, 모델과 마이그레이션이 일치하는지 확인하고, 테스트와 통합 테스트(실제 RabbitMQ)를 실행한 뒤 Docker 이미지를 빌드합니다.
