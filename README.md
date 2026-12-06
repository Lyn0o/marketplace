# Marketplace «Ритм» — магазин товаров по подписке

Восемь бизнес-сервисов: Auth, Catalog, Subscription, Order, Payment, Delivery, Notification и Analytics. Subscription хранит события и стадии Saga, планировщик формирует регулярные заказы, Payment выполняет учебное списание и возврат, Delivery оформляет и завершает доставку. Уведомления проходят постоянный Outbox/Inbox и RabbitMQ.

Локальный магазин — http://127.0.0.1:8766. Запуск из PowerShell командой .\start-store.ps1. Подробный сценарий покупателя, администратора и тестов находится в [demo/README.md](demo/README.md). Результаты функциональных, восстановительных, нагрузочных, стрессовых и пиковых тестов сохранены в reports/course.

**Измерения**: 8162 HTTP-запроса, 0 HTTP-ошибок, 80 завершённых циклов. Порог p95 < 2 с выполнен для базового и короткого длительного профилей, нарушен при стрессе и пике. Полные численные данные находятся в reports/course/load-results.json.

## Исходный стенд лабораторных работ

# Marketplace — запуск и проверка ЛР8 и ЛР9

Ветка `labs-7-9` содержит интегрированный стенд. Нужны Docker Desktop с Linux-контейнерами и Compose v2. Для сквозного теста на хосте нужен Python 3 со стандартной библиотекой.

```powershell
git clone --branch labs-7-9 https://github.com/Lyn0o/marketplace.git
cd marketplace
Copy-Item .env.example .env
```

При первом запуске задайте в `.env` случайный JWT_SECRET длиной не менее 32 символов, ADMIN_PASSWORD от 12 символов и POSTGRES_PASSWORD. Существующий файл сохраняйте. Для нагрузочного теста установите RATE_LIMIT=20000 и RATE_WINDOW=60, затем примените конфигурацию Compose.

```powershell
docker compose up -d --build
docker compose ps
python scripts/check_labs.py
docker compose exec order python -m pytest -q tests
```

## Заказ в Swagger UI

1. Откройте [Auth](http://127.0.0.1:18080/auth/docs), выполните POST /register с email и паролем. Скопируйте поле id.
2. В [каталоге](http://127.0.0.1:18080/catalog/docs) выберите Authorize, введите email в username и пароль. GET /products возвращает товары с идентификаторами и ценами.
3. Откройте [заказы](http://127.0.0.1:18080/orders/docs), авторизуйтесь так же. Выполните POST / с полученным userId, идентификатором товара, количеством и общей стоимостью. Пример для одной единицы первого товара:

```json
{"userId":"<id из регистрации>","items":[{"productId":"1","quantity":1}],"totalAmount":1500}
```

4. Ответ 201 содержит orderId, CREATED и version=1. Payment обрабатывает OrderCreated через Kafka. Учебная оплата моделируется внутри стенда. После PaymentCompleted сервис Order записывает OrderPaid. GET /{order_id} возвращает CONFIRMED, version=2 и paidAmount. Проекция обновляется асинхронно, поэтому сразу после POST возможны CREATED или 404. Повторите GET. Отдельная команда /pay относится к прежнему сценарию ЛР6.
5. С учётной записью admin откройте [аналитику](http://127.0.0.1:18080/analytics/docs) и выполните GET /summary. В статистике оплаченный заказ входит в группу PAID. Скрипт проверки сравнивает сумму до и после покупки, ищет уведомление по orderId и проверяет ошибочный запрос. Для чистого сравнения запускайте его отдельно от k6.

## Наблюдаемость

| Что проверить | Где и как |
|---|---|
| Сбор метрик | [Prometheus Targets](http://127.0.0.1:19090/targets), девять HTTP-экспортёров. Запрос `sum by(job) (http_requests_total)` показывает накопленные счётчики. |
| Нагрузка и бизнес-события | [Технический дашборд](http://127.0.0.1:13000/d/technical) и [бизнес-дашборд](http://127.0.0.1:13000/d/business). |
| Ошибка чтения | Запросите в Swagger отсутствующий UUID, затем в [Grafana Explore](http://127.0.0.1:13000/explore) выберите Loki и фильтр `{service_name="order"} \| json \| level="error"`. |
| Трейс заказа | В [Jaeger](http://127.0.0.1:16686) выберите order и create_order. В одном трейсе видны Gateway, Order, Payment и Notification. |
| Здоровье и события | [Consul](http://127.0.0.1:18500/ui/) показывает реплики и health checks, [Kafka UI](http://127.0.0.1:18081) — топики и группы потребителей. |

## Нагрузочный тест и отказ каталога

```powershell
docker run --rm --network labs79_default --mount "type=bind,source=$($PWD.Path)/load,target=/load,readonly" grafana/k6:0.55.0 run /load/order.js
```

За 120 секунд нагрузка проходит стадии 1→20→50→0 виртуальных пользователей. Каждая итерация включает вход, чтение реального товара и создание заказа, затем паузу в одну секунду. k6 возвращает ненулевой код при любой ошибке HTTP или проверки. Для проверки отказа выполните `docker compose stop catalog-1`, повторите сквозной и нагрузочный тесты и восстановите реплику командой `docker compose start catalog-1`. При выполнении на стенде с пользовательскими данными учитывайте, что тесты добавляют пользователей, заказы и события.

[Архитектура и порты](ARCHITECTURE.md) · [Отчёт ЛР8](reports/labs79/Dankov_V.E_8I42_arch_IS_LB8.docx) · [Отчёт ЛР9](reports/labs79/Dankov_V.E_8I42_arch_IS_LB9.docx)
