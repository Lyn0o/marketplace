# Marketplace «Ритм»: магазин товаров по подписке

Магазин: http://127.0.0.1:8766. NGINX/API Gateway: http://127.0.0.1:18080. Запуск: `./start-store.ps1`. Порты сервисов ниже внутренние для Compose.

```mermaid
flowchart LR
 Browser[Магазин HTML/CSS/JS] --> Proxy[Локальный proxy :8766] --> NGINX --> Gateway
 Gateway --> Auth & Catalog & Subscription & Order & Payment & Delivery & Notification & Analytics
 Gateway --> GraphQL --> Order
 Gateway --> Redis
 Auth --> PostgreSQL
 Catalog --> Products[(catalog.db)]
 Subscription --> Subscriptions[(subscriptions.db: events, projection, cycles)]
 Subscription -->|REST: durable Saga| Order
 Subscription -->|REST: charge / refund| Payment
 Subscription -->|REST: booking| Delivery
 Subscription -->|REST: message| Notification
 Payment -->|gRPC + Circuit Breaker| Provider[Локальный провайдер оплаты]
 Payment --> Charges[(payments.db)]
 Delivery --> Deliveries[(deliveries.db)]
 Delivery -->|DeliveryCompleted| Notification
 Order --> Events[(orders.db: events, outbox, projection)]
 Order -->|Outbox: orders-events| Kafka --> Analytics
 Analytics --> Stats[(analytics.db)]
 Notification --> Messages[(notifications.db: messages, inbox)]
 Notification -->|Outbox / confirms| RabbitMQ
 RabbitMQ -->|ACK после записи Inbox| Notification
 Services[Сервисы] -->|JSON| Promtail --> Loki
 Prometheus -->|GET /metrics| Services
 Services -->|OTLP| Jaeger
 Consul -.->|health| Services
 Grafana --> Prometheus & Loki & Jaeger
```

| Сервис | Ответственность | Порт | Хранилище |
|---|---|---|---|
| Auth | Регистрация, JWT, роли | 8001 | PostgreSQL: users, roles |
| Catalog × 2 | Товары и цены | 8002 | SQLite: products |
| Subscription | Event Sourcing подписки, расписание, координатор Saga | 8008 | SQLite: events, subscriptions, cycles |
| Order | Заказ, CQRS, журнал событий, Outbox | 8003 | SQLite: events, outbox, orders_view |
| Payment | Идемпотентное списание, возврат, Circuit Breaker | 8004, gRPC 50051 | SQLite: charges |
| Delivery | Бронирование и завершение доставки | 8009 | SQLite: deliveries |
| Notification | Доставка сообщений в кабинет через RabbitMQ | 8006 | SQLite: messages, inbox |
| Analytics | Проекция статистики заказов | 8007 | SQLite: processed, analytics_orders |

## Регулярный заказ и Saga

Subscription вычисляет цену по Catalog и атомарно записывает SubscriptionCreated, CycleScheduled и цикл. Рабочий процесс каждые 0,5 секунды выбирает активные подписки с наступившим nextAt и обрабатывает открытые циклы. Номер периода и UUID подписки образуют детерминированный orderId. UNIQUE(subscription_id, cycle_number) исключает повтор одного периода.

Успешная цепочка: NEW → ORDER_CREATED → CHARGED → ORDER_PAID → DELIVERY_BOOKED → COMPLETED. Для каждого шага состояние сохранено на диске. Повтор команды оплаты и доставки возвращает прежний результат. Следующий nextAt назначается после завершения цикла с интервалом 7, 14 или 30 дней. Пауза/отмена блокирует будущие периоды; уже начатая операция завершается.

При отказе оплаты или доставки Saga переходит через COMPENSATING и CANCELLED в COMPENSATED: возврат проведённого платежа, отмена заказа, сообщение пользователю, состояние подписки PAST_DUE. Временная ошибка оплаты повторяется с задержкой; после четырёх попыток начинается компенсация. Ошибки самой компенсации остаются повторяемыми. После перезапуска рабочий процесс продолжает сохранённые циклы. Платёжный Circuit Breaker открывается после трёх ошибок gRPC и допускает пробу через 10 секунд.

## Брокеры и наблюдаемость

Kafka переносит события Order из Outbox в Analytics. Старый поток одиночных заказов с PaymentCompleted сохранён; заказы с subscriptionId исключены из автоматического списания этого потока, чтобы не дублировать работу Saga. RabbitMQ обслуживает постоянную очередь subscription.notifications. Notification сначала сохраняет сообщение в Outbox, затем публикует с confirms. Потребитель в одной транзакции фиксирует Inbox и SENT и только после этого подтверждает сообщение брокеру.

Контекст трассировки сохраняется в цикле и передаётся по REST. Grafana: :13000, Prometheus: :19090, Jaeger: :16686, Consul: :18500, Kafka UI: :18081, RabbitMQ: :18672. orderId связывает цикл, заказ, платёж, доставку и уведомление. Analytics.paid_amount — накопленная сумма оплат; возвраты проверяются по реестру Payment.

## Границы стенда и проверка

Оплата — локальный gRPC-провайдер, доставка завершается администратором, сообщения доставляются в кабинет. Внешний эквайринг, перевозчик и email не подключены. SQLite-файлы сервисов находятся на одном томе app-data. Планировщик Subscription запускается в одном экземпляре; несколько реплик потребуют lease/координации. Catalog использует две реплики и общую SQLite.

Протоколы находятся в reports/course. Функциональные, браузерные и восстановительные проверки прошли. В измеренном нагрузочном прогоне 8162 HTTP-запроса, 80 завершённых циклов, 0 HTTP-ошибок. При этом стрессовый и пиковый профили **не прошли** критерий p95 < 2000 мс: 2183,71 и 4954,79 мс. Это измерения локального стенда с ограничением числа записывающих операций; они не устанавливают промышленную пропускную способность.

Команды воспроизведения и сценарий защиты: [demo/README.md](demo/README.md). Контракты: `/auth/docs`, `/catalog/docs`, `/subscriptions/docs`, `/orders/docs`, `/payments/docs`, `/delivery/docs`, `/notifications/docs`, `/analytics/docs` через порт 18080.
