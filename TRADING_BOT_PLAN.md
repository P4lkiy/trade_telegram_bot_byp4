# План торгового Telegram-бота с Mini App и отдельным админ-ботом

Дата подготовки: 2026-06-23  
Контекст: публичный Telegram-бот, но оформление заказов доступно только пользователям со специальным кодом. Товарная категория: один тип товаров, связанных с курением/вейп-подами.  
Главная цель MVP: безопасно принять пользователя по коду, показать каталог в Telegram Mini App, собрать корзину, создать заказ, принять подтверждение/оплату и передать заказ в админ-бот.

> Важно: никотиновые/табачные товары регулируются законом и правилами платежных провайдеров. Перед разработкой production-версии нужно письменно подтвердить законность продаж, требования к возрасту, доставке, рекламе и платежам в конкретной стране/регионе. Этот документ не заменяет юридическую консультацию.

## 1. Ключевые решения

### Backend

- Основной backend: `FastAPI`.
- Python: `3.12` как консервативный production-вариант; `3.13` можно рассмотреть после проверки всех библиотек.
- Актуальный FastAPI на 2026-06-23: `0.138.0`, релиз 2026-06-20, требует Python `>=3.10`.
- API стиль: REST + OpenAPI; внутренние сервисные вызовы через HTTP/gRPC только там, где это действительно нужно.
- Валидация: `Pydantic v2`.
- ORM/миграции: `SQLAlchemy 2.x` + `Alembic`.
- Тесты: `pytest`, `pytest-asyncio`, `httpx`, `testcontainers` для PostgreSQL/Redis.

### Telegram-боты

- Фреймворк: `aiogram 3.x`.
- Актуальная стабильная версия на 2026-08-13: `aiogram 3.30.0`, релиз 2026-07-17, Python `>=3.10`, поддержка Telegram Bot API `10.2`.
- Важная оговорка: у aiogram нет отдельной публичной LTS-линейки. Поэтому стратегия такая: пинить стабильную 3.x-версию, например `aiogram>=3.30,<3.31`, и обновлять планово после тестов.
- Production-режим Telegram updates: `webhook`.
- Development-режим: можно использовать `polling`, чтобы быстрее отлаживать.
- FSM/сессии ботов: `RedisStorage` или совместимое Redis-хранилище. Не хранить важное состояние в памяти процесса.

### Frontend для Telegram Mini App

Рекомендация: `React + TypeScript + Vite`.

Почему именно так:

- Mini App должен быть легким, быстрым и mobile-first.
- React проще масштабировать в полноценный магазин: каталог, корзина, checkout, статусы заказов.
- Vite дает быстрый dev-сервер и простой production build.
- Next.js для MVP не нужен, потому что серверный рендеринг внутри Telegram Mini App обычно не дает большой пользы, а усложняет деплой.

Библиотеки:

- `react`, `react-dom`, `typescript`, `vite`.
- `@telegram-apps/sdk-react` или прямое подключение официального `telegram-web-app.js`.
- `TanStack Query` для запросов и кеширования.
- `Zustand` для локального UI-состояния корзины, но серверная корзина должна быть источником истины.
- `React Hook Form` + `Zod` для форм.
- UI: собственные простые компоненты под Telegram theme params, без тяжелой дизайн-системы.

### Хранилища и инфраструктура

- Основная база: `PostgreSQL`.
- Кеш/FSM/rate limits/короткие блокировки: `Redis` или `Valkey`.
- Очереди/события: для MVP можно начать с `PostgreSQL outbox + worker`; если понадобится полноценная шина, взять `NATS JetStream` или `RabbitMQ`.
- Reverse proxy и TLS: `Caddy` или `Nginx`.
- Контейнеризация: `Docker Compose` для MVP и первых 1000 клиентов; Kubernetes пока не нужен.
- Обсервабилити: structured logs, `Sentry`, `Prometheus + Grafana` по мере роста.

### Платежка

Главное решение: не привязывать бизнес-логику к одной платежке. Делать `payment-service` с адаптером провайдера.

Рекомендация по выбору:

- Не использовать Telegram Stars для этого сценария как основной способ оплаты: это физический товар, а не цифровой контент/подписка.
- Использовать Telegram Bot Payments или внешний checkout/payment link только через провайдера, который письменно разрешит никотиновые/табачные товары.
- Если юридическое лицо и рынок позволяют Stripe, то Stripe можно рассматривать только после предварительного одобрения категории: tobacco/e-cigarettes/e-liquid у Stripe находятся в restricted businesses и требуют due diligence. Без одобрения риск блокировки платежей высокий.
- Для РФ/СНГ/локального рынка выбрать провайдера после KYC и письменного ответа по категории: ЮKassa, CloudPayments, T-Bank/Kassa, Robokassa или локальный эквайринг. Архитектурно все они должны подключаться через один интерфейс `PaymentProvider`.

Практический вывод: сначала получить письменное подтверждение от платежного провайдера, потом писать production-интеграцию. Для разработки можно использовать mock-provider и sandbox.

## 2. Целевая архитектура

```mermaid
flowchart TD
    U["Пользователь Telegram"] --> CB["Customer Bot Service\naiogram webhook"]
    U --> MA["Telegram Mini App\nReact + Vite"]
    A["Админ Telegram"] --> AB["Admin Bot Service\naiogram webhook"]

    CB --> API["API Gateway / Backend Edge\nFastAPI"]
    MA --> API
    AB --> API

    API --> Access["Access Service\nкоды, пользователи, возраст"]
    API --> Catalog["Catalog/Inventory Service\nтовар, варианты, остатки"]
    API --> Cart["Cart Service\nкорзина"]
    API --> Order["Order Service\nзаказы, статусы"]
    API --> Payment["Payment Service\nплатежи, webhooks"]
    API --> Notify["Notification Service\nсообщения в боты"]

    Payment <-->|"webhook/callback"| PSP["Payment Provider"]

    Access --> PG["PostgreSQL"]
    Catalog --> PG
    Cart --> PG
    Order --> PG
    Payment --> PG
    Notify --> Redis["Redis/Valkey"]
    CB --> Redis
    AB --> Redis
    Order --> Bus["Outbox / NATS / RabbitMQ"]
    Payment --> Bus
    Notify --> Bus
```

### Принцип независимости слоев

- Пользовательский бот не импортирует backend-код. Он общается с backend по HTTP API.
- Админ-бот не импортирует backend-код. Он общается с отдельными admin endpoints.
- Mini App не доверяется как источник правды. Все важные проверки делает backend.
- Каждый сервис имеет свой Dockerfile, env-конфигурацию и healthcheck.
- Для MVP можно использовать один PostgreSQL-инстанс с отдельными схемами. Внутри кода не делать прямых запросов в чужую схему.
- При росте нагрузки сервисы можно разнести по отдельным базам без переписывания бизнес-логики.

## 3. Минимальный набор сервисов для MVP

### 3.1 Customer Bot Service

Задачи:

- `/start` и первичная навигация.
- Проверка, что пользователь активирован кодом.
- Кнопка открытия Mini App.
- Уведомления о статусах заказа.
- Webhook endpoint для Telegram.

Не делает:

- Не хранит корзину в памяти.
- Не считает финальную стоимость.
- Не подтверждает оплату.
- Не принимает решения по возрасту и доступу без backend.

### 3.2 Admin Bot Service

Задачи:

- Просмотр новых заказов.
- Подтверждение/отмена заказа.
- Управление статусами: `new`, `confirmed`, `paid`, `packing`, `ready`, `delivered`, `cancelled`, `refunded`.
- Создание, отзыв и просмотр кодов доступа.
- Просмотр пользователей и их статусов: `code_activated`, `age_pending`, `age_verified`, `blocked`.
- Управление остатками и доступностью товара.

Защита:

- Доступ только по allowlist Telegram `user_id`.
- Отдельный bot token.
- Все действия пишутся в audit log.
- Для опасных действий использовать inline-подтверждение: например, отмена оплаченного заказа, возврат, блокировка пользователя.

### 3.3 Mini App Frontend

Задачи:

- Показ товара и вариантов.
- Корзина.
- Checkout.
- Отображение статуса доступа: нужен код, ожидается проверка возраста, заказ доступен.
- Отображение статуса заказа и кнопка оплаты.

Важно:

- `initDataUnsafe` нельзя использовать как доверенный источник.
- Frontend передает `Telegram.WebApp.initData` на backend.
- Backend валидирует подпись Telegram и выдает короткоживущий backend session token.
- Все цены, остатки, доступность и финальная сумма считаются на backend.

### 3.4 API Gateway / Backend Edge

Задачи:

- Единая точка входа для Mini App и ботов.
- Валидация Telegram initData.
- Авторизация пользователей и админов.
- Rate limiting.
- Проксирование/оркестрация запросов к доменным сервисам.
- OpenAPI-документация для внутренних клиентов.

### 3.5 Access Service

Задачи:

- Генерация и хранение кодов доступа.
- Привязка кода к Telegram user id.
- Проверка статуса пользователя.
- Возрастная проверка/статус комплаенса.

Коды:

- Хранить только hash кода, не plaintext.
- Код должен иметь `expires_at`, `max_uses`, `used_count`, `status`, `created_by_admin_id`.
- Для инвайтов лучше использовать формат `XXXX-XXXX-XXXX`, но хранить hash.
- Для high-risk режима делать одноразовые коды.
- Утекший код можно отозвать без удаления истории.

### 3.6 Catalog/Inventory Service

Даже если товар один, лучше сразу заложить варианты:

- `product`: общий товар.
- `sku`: вкус/крепость/объем/комплектация.
- `stock`: остатки по SKU.
- `price`: цена по SKU.
- `is_active`: можно ли показывать/продавать.

Нужно:

- Проверка остатка при добавлении в корзину.
- Финальная проверка остатка при создании заказа.
- Резерв на время оплаты, например 15-30 минут.

### 3.7 Cart Service

Задачи:

- Серверная корзина пользователя.
- Добавление/удаление SKU.
- Пересчет totals на backend.
- Синхронизация Mini App с серверным состоянием.

Правила:

- Корзина привязана к `user_id`, а не к устройству.
- Цена в корзине справочная. Финальная цена фиксируется только при создании заказа.
- Если товар закончился или изменился, backend возвращает понятную ошибку и обновленную корзину.

### 3.8 Order Service

Задачи:

- Создание заказа из корзины.
- Фиксация цены и состава заказа.
- Проверка доступа, возраста, остатков.
- Статусная модель заказа.
- Резервация остатков.
- Идемпотентность checkout.

Статусы:

```text
draft -> pending_confirmation -> payment_pending -> paid -> packing -> ready -> delivered
      -> cancelled
      -> expired
      -> refund_pending -> refunded
```

Подтверждение заказа:

- Для MVP лучше сделать admin confirmation до оплаты, если остатки ограничены или требуется ручная проверка.
- Если бизнес хочет быстрее: можно сначала принимать оплату, но тогда нужны четкие правила возврата.
- Более безопасный flow: `cart -> order pending_confirmation -> admin confirms -> payment_pending -> paid`.

### 3.9 Payment Service

Задачи:

- Создать платеж по заказу.
- Получить webhook от платежки.
- Проверить подпись webhook.
- Обновить статус платежа.
- Создать событие `payment.succeeded` или `payment.failed`.
- Поддержать возвраты.

Интерфейс провайдера:

```python
class PaymentProvider:
    async def create_payment(order_id: str, amount: int, currency: str, return_url: str) -> PaymentCreateResult: ...
    async def parse_webhook(headers: dict, body: bytes) -> PaymentWebhookEvent: ...
    async def refund(payment_id: str, amount: int | None = None) -> RefundResult: ...
    async def get_status(payment_id: str) -> PaymentStatus: ...
```

Правила:

- Никогда не хранить карточные данные.
- Везде использовать idempotency key.
- Не считать оплату успешной по redirect пользователя. Только webhook или серверная проверка статуса у провайдера.
- Payment webhook должен быть отдельным публичным endpoint с проверкой подписи и rate limit.

### 3.10 Notification Service

Задачи:

- Отправлять пользователю сообщения через Customer Bot.
- Отправлять админам события через Admin Bot.
- Повторять отправку при временных ошибках Telegram API.
- Хранить историю важных уведомлений.

## 4. Потоки пользователя

### 4.1 Первый вход и код доступа

```mermaid
sequenceDiagram
    participant User as Пользователь
    participant Bot as Customer Bot
    participant API as Backend API
    participant Access as Access Service

    User->>Bot: /start
    Bot->>API: GET /me by telegram_id
    API->>Access: check_user_access
    Access-->>API: no_access
    API-->>Bot: ask_access_code
    Bot-->>User: Введите код доступа
    User->>Bot: CODE
    Bot->>API: POST /access/redeem
    API->>Access: validate + bind code
    Access-->>API: activated / rejected
    API-->>Bot: result
    Bot-->>User: Кнопка открытия Mini App или ошибка
```

Требования:

- Ограничить число попыток ввода кода: например 5 попыток в час на Telegram user id и IP/backend fingerprint.
- После успешной активации код привязывается к Telegram user id.
- Повторное использование кода зависит от `max_uses`.
- Все попытки сохраняются в audit/security log.

### 4.2 Авторизация Mini App

```mermaid
sequenceDiagram
    participant App as Mini App
    participant API as Backend API
    participant Access as Access Service

    App->>API: POST /auth/telegram-miniapp { initData }
    API->>API: validate Telegram HMAC + auth_date TTL
    API->>Access: check access + age status
    Access-->>API: user status
    API-->>App: short-lived session token + user profile
```

Правила:

- Принимать только `initData`, не `initDataUnsafe`.
- Проверять HMAC по алгоритму Telegram.
- Проверять `auth_date`, например не старше 5-15 минут для первичной авторизации.
- Backend session token делать короткоживущим, например 15-30 минут, с refresh через повторную проверку Telegram initData.
- CORS разрешать только домен Mini App.

### 4.3 Корзина и заказ

```mermaid
sequenceDiagram
    participant App as Mini App
    participant Cart as Cart Service
    participant Order as Order Service
    participant Inv as Inventory Service
    participant Admin as Admin Bot

    App->>Cart: add item
    Cart->>Inv: check availability
    Inv-->>Cart: available
    Cart-->>App: cart state
    App->>Order: create order from cart
    Order->>Inv: reserve stock
    Order-->>App: order pending_confirmation
    Order-->>Admin: new order notification
```

### 4.4 Подтверждение и оплата

```mermaid
sequenceDiagram
    participant Admin as Admin Bot
    participant Order as Order Service
    participant Pay as Payment Service
    participant PSP as Payment Provider
    participant User as Пользователь

    Admin->>Order: confirm order
    Order->>Pay: create payment
    Pay->>PSP: create checkout/invoice
    PSP-->>Pay: payment_url/payment_id
    Pay-->>Order: payment_pending
    Order-->>User: payment link/button
    PSP->>Pay: payment webhook
    Pay->>Pay: verify signature
    Pay->>Order: payment succeeded
    Order-->>Admin: order paid
    Order-->>User: order paid
```

## 5. Безопасность

### 5.1 Главная модель угроз

Риски:

- Публичный бот видят все, включая несовершеннолетних.
- Код доступа могут переслать.
- Mini App можно открыть вне Telegram или подменить запросы.
- Webhook Telegram можно попытаться подделать.
- Payment webhook можно попытаться подделать.
- Админ-бот может стать точкой компрометации.
- Заказы могут дублироваться из-за повторных запросов.
- Остатки могут уйти в минус при параллельных заказах.
- Платежный провайдер может заблокировать категорию товара.

### 5.2 Доступ по коду

Код доступа не должен быть единственной защитой.

Нужно:

- Хранить hash кода: `HMAC-SHA256(code, server_pepper)` или Argon2id + pepper.
- Делать TTL и лимит использований.
- Привязывать код к Telegram user id при первом успешном использовании.
- Разделять статусы:
    - `no_access`
    - `code_activated`
    - `age_pending`
    - `age_verified`
    - `blocked`
- Заказы разрешать только при `age_verified`.
- Отдельно логировать все попытки ввода кодов.

### 5.3 Возраст и комплаенс

Для никотиновых/табачных товаров нужно заложить возрастную проверку, даже если на старте она будет ручной.

Минимальный production-подход:

- При первом входе показать age gate и предупреждение, что товар доступен только совершеннолетним по правилам региона.
- До заказа требовать статус `age_verified`.
- Варианты проверки:
    - ручная проверка админом;
    - интеграция с KYC/age verification провайдером;
    - проверка документа при самовывозе/доставке с фиксацией результата.
- Не хранить лишние сканы документов без необходимости.
- Если документы все же нужны, хранить минимально, шифровать, ограничить доступ и настроить срок удаления.
- Доставка должна включать проверку возраста получателя, если это требуется законом.

### 5.4 Telegram webhook security

Для production:

- Использовать HTTPS.
- Указывать `secret_token` в `setWebhook`.
- Проверять header `X-Telegram-Bot-Api-Secret-Token`.
- Использовать непредсказуемый URL webhook.
- Настроить `allowed_updates`, чтобы бот не получал лишние типы updates.
- Не включать `getUpdates` одновременно с webhook.
- Для каждого бота отдельный webhook endpoint и отдельный token.

### 5.5 Mini App security

Нужно:

- Валидировать `Telegram.WebApp.initData` на backend.
- Не доверять `initDataUnsafe`.
- Проверять `auth_date`.
- Проверять, что `telegram_user_id` совпадает с backend-сессией.
- Все цены, скидки, наличие товара и право заказа проверять на backend.
- Не хранить backend session token в `localStorage`; лучше держать в памяти приложения и обновлять при открытии Mini App.
- CORS только для домена Mini App.
- CSP без `unsafe-inline`, если получится; если придется использовать Telegram script, явно разрешить только нужные источники.

### 5.6 Backend API security

- JWT/session token с коротким TTL.
- RBAC для admin endpoints.
- Rate limit:
    - ввод кода;
    - auth;
    - checkout;
    - payment creation;
    - admin actions.
- Idempotency key для создания заказа и платежа.
- SQL-инъекции закрываются ORM/параметризованными запросами.
- Все входные данные валидировать Pydantic-схемами.
- Secrets только в env/secret manager, не в репозитории.
- Логи не должны содержать bot tokens, платежные secrets, документы, полные персональные данные.

### 5.7 Payment security

- Принимать статус оплаты только из webhook с валидной подписью или через server-to-server status check.
- Использовать idempotency.
- Проверять сумму, валюту, order id и payment id.
- Не полагаться на frontend redirect.
- Все refund/cancel действия через админ-бот требуют подтверждения и пишутся в audit log.

### 5.8 Admin security

- Allowlist Telegram user id.
- Отдельные роли:
    - `owner`
    - `manager`
    - `operator`
    - `viewer`
- Ограничить критичные команды только `owner`.
- Для выдачи кодов хранить причину/комментарий.
- Для блокировок, возвратов и отмен оплаченных заказов требовать inline-confirmation.
- Разделить токены user bot и admin bot.

## 6. Модель данных MVP

### users

- `id`
- `telegram_user_id`
- `telegram_username`
- `first_name`
- `language_code`
- `access_status`
- `age_status`
- `blocked_reason`
- `created_at`
- `updated_at`

### access_codes

- `id`
- `code_hash`
- `status`
- `max_uses`
- `used_count`
- `expires_at`
- `created_by_admin_id`
- `note`
- `created_at`

### access_code_redemptions

- `id`
- `code_id`
- `user_id`
- `result`
- `ip_hash`
- `user_agent_hash`
- `created_at`

### products

- `id`
- `name`
- `description`
- `is_active`
- `created_at`
- `updated_at`

### skus

- `id`
- `product_id`
- `title`
- `attributes_json`
- `price_minor`
- `currency`
- `is_active`

### inventory

- `sku_id`
- `available_qty`
- `reserved_qty`
- `updated_at`

### carts

- `id`
- `user_id`
- `status`
- `created_at`
- `updated_at`

### cart_items

- `id`
- `cart_id`
- `sku_id`
- `qty`
- `unit_price_snapshot_minor`

### orders

- `id`
- `user_id`
- `status`
- `total_minor`
- `currency`
- `delivery_method`
- `delivery_payload_json`
- `admin_note`
- `idempotency_key`
- `created_at`
- `updated_at`

### order_items

- `id`
- `order_id`
- `sku_id`
- `title_snapshot`
- `qty`
- `unit_price_minor`
- `total_minor`

### payments

- `id`
- `order_id`
- `provider`
- `provider_payment_id`
- `status`
- `amount_minor`
- `currency`
- `payment_url`
- `raw_status_json`
- `created_at`
- `updated_at`

### audit_logs

- `id`
- `actor_type`
- `actor_id`
- `action`
- `entity_type`
- `entity_id`
- `metadata_json`
- `created_at`

## 7. API MVP

### Public/Mini App API

- `POST /auth/telegram-miniapp`
- `GET /me`
- `POST /access/redeem`
- `GET /catalog/products`
- `GET /cart`
- `POST /cart/items`
- `PATCH /cart/items/{item_id}`
- `DELETE /cart/items/{item_id}`
- `POST /orders`
- `GET /orders/{order_id}`
- `POST /orders/{order_id}/payment`

### Bot internal API

- `POST /bot/customer/users/upsert`
- `GET /bot/customer/users/{telegram_user_id}/access`
- `POST /bot/customer/access/redeem`
- `POST /bot/customer/messages/events`

### Admin API

- `GET /admin/orders`
- `GET /admin/orders/{order_id}`
- `POST /admin/orders/{order_id}/confirm`
- `POST /admin/orders/{order_id}/cancel`
- `POST /admin/orders/{order_id}/mark-packing`
- `POST /admin/orders/{order_id}/mark-ready`
- `POST /admin/orders/{order_id}/mark-delivered`
- `POST /admin/access-codes`
- `GET /admin/access-codes`
- `POST /admin/access-codes/{code_id}/revoke`
- `GET /admin/users`
- `POST /admin/users/{user_id}/verify-age`
- `POST /admin/users/{user_id}/block`
- `PATCH /admin/inventory/{sku_id}`

### Webhooks

- `POST /webhooks/telegram/customer/{secret_path}`
- `POST /webhooks/telegram/admin/{secret_path}`
- `POST /webhooks/payments/{provider}`

## 8. Репозиторий

Рекомендован monorepo с независимыми сервисами:

```text
.
├── services/
│   ├── customer_bot/
│   │   ├── app/
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   └── pyproject.toml
│   ├── admin_bot/
│   ├── api_gateway/
│   ├── access_service/
│   ├── catalog_service/
│   ├── cart_service/
│   ├── order_service/
│   ├── payment_service/
│   └── notification_service/
├── frontend/
│   └── miniapp/
├── packages/
│   └── python_shared/
│       ├── auth/
│       ├── logging/
│       ├── schemas/
│       └── clients/
├── infra/
│   ├── docker-compose.dev.yml
│   ├── docker-compose.prod.yml
│   ├── caddy/
│   └── migrations/
├── docs/
└── README.md
```

Если хочется быстрее стартовать, можно временно объединить доменные сервисы в один `backend_core` FastAPI, но оставить границы модулей и API так, будто это будущие сервисы. Тогда переход к микросервисам будет спокойнее.

## 9. План разработки по этапам

### Этап 0. Юридическая и платежная проверка

Результат: понятно, можно ли продавать товар в выбранном регионе, кому, как принимать оплату и как доставлять.

Шаги:

1. Определить страну/регион продаж.
2. Проверить требования к возрасту, рекламе, маркировке, доставке и хранению данных.
3. Получить письменный ответ платежного провайдера по категории товара.
4. Определить flow age verification.
5. Определить, нужен ли чек/фискализация/касса.

Без этого этапа писать payment production-интеграцию рискованно.

### Этап 1. Каркас проекта

Результат: сервисы запускаются локально.

Шаги:

1. Создать monorepo.
2. Настроить `uv` или `poetry` для Python-зависимостей.
3. Настроить `ruff`, `mypy`, `pytest`.
4. Поднять Docker Compose: PostgreSQL, Redis/Valkey, backend, bots, frontend.
5. Настроить `.env.example`.
6. Добавить structured logging и healthchecks.

### Этап 2. Access Service и базовая безопасность

Результат: пользователь может активироваться кодом, но еще не покупать.

Шаги:

1. Миграции `users`, `access_codes`, `redemptions`, `audit_logs`.
2. Генерация кодов в админ-боте.
3. Ввод кода в пользовательском боте.
4. Rate limit попыток.
5. Hash кодов.
6. Audit log всех попыток.

### Этап 3. Mini App auth

Результат: Mini App безопасно понимает, кто пользователь.

Шаги:

1. Подключить Telegram Web App SDK/script.
2. `POST /auth/telegram-miniapp`.
3. Валидация `initData`.
4. Короткоживущий session token.
5. Экран статуса доступа: нужен код, нужен возраст, доступ разрешен.

### Этап 4. Catalog и Inventory

Результат: товар и варианты управляются с backend.

Шаги:

1. Таблицы `products`, `skus`, `inventory`.
2. Admin bot команды для изменения доступности/остатков.
3. Mini App каталог.
4. Проверка, что неактивные SKU не продаются.

### Этап 5. Cart Service

Результат: серверная корзина.

Шаги:

1. Таблицы `carts`, `cart_items`.
2. API добавления/удаления/изменения количества.
3. Проверка доступности SKU.
4. Серверный пересчет totals.
5. UI корзины в Mini App.

### Этап 6. Order Service

Результат: заказ создается из корзины и уходит в админ-бот.

Шаги:

1. Таблицы `orders`, `order_items`.
2. Создание заказа с idempotency key.
3. Фиксация цены.
4. Резерв остатков.
5. Статусы заказа.
6. Уведомление админов.
7. Админское подтверждение/отмена.

### Этап 7. Payment Service

Результат: заказ можно оплатить через выбранного провайдера или mock-provider.

Шаги:

1. Интерфейс `PaymentProvider`.
2. Mock-provider для dev/test.
3. Sandbox выбранного провайдера.
4. Создание платежа после подтверждения заказа.
5. Payment webhook с проверкой подписи.
6. Идемпотентная обработка webhook.
7. Обновление заказа в `paid`.
8. Уведомления пользователю и админам.

### Этап 8. Admin Bot

Результат: операторы могут обрабатывать заказы без прямого доступа к базе.

Шаги:

1. Allowlist админов.
2. Список заказов.
3. Карточка заказа.
4. Подтверждение, отмена, статусы сборки/выдачи.
5. Выдача/отзыв кодов.
6. Управление остатками.
7. Audit log действий.

### Этап 9. Production webhook и деплой

Результат: сервис работает через HTTPS webhook.

Шаги:

1. Домен для API и Mini App.
2. TLS через Caddy/Nginx.
3. `setWebhook` для customer bot с `secret_token`.
4. `setWebhook` для admin bot с отдельным `secret_token`.
5. `allowed_updates`.
6. Backups PostgreSQL.
7. Sentry alerts.
8. Smoke tests после деплоя.

### Этап 10. Тестирование и приемка

Минимум тестов:

- Unit tests для валидации `initData`.
- Unit tests для hash/verify access code.
- Unit tests для order state machine.
- Integration tests для cart -> order -> payment webhook.
- Integration tests для idempotency.
- Security tests на rate limit и forbidden access.
- E2E smoke: пользователь активирует код, открывает Mini App, кладет товар в корзину, создает заказ, mock payment successful, админ видит paid.

## 10. Масштабирование до 1000 клиентов

Для 1000 клиентов не нужна тяжелая инфраструктура.

Стартовая production-конфигурация:

- 1 VPS/app server: 4 vCPU, 8 GB RAM.
- PostgreSQL: managed или отдельный инстанс с регулярными backup.
- Redis/Valkey: 512 MB - 1 GB достаточно для FSM, rate limits и short locks.
- Uvicorn/Gunicorn workers: 2-4 на сервис, измерять нагрузкой.
- Telegram webhook `max_connections`: оставить 40 по умолчанию или уменьшить, если сервер слабый.
- CDN/Cloudflare для Mini App статики.

Когда масштабировать:

- Если Mini App долго грузится: вынести статику в CDN.
- Если API CPU > 70% стабильно: увеличить workers/replicas.
- Если PostgreSQL медленный: индексы, connection pool, read replicas только при реальной необходимости.
- Если много фоновых задач: добавить NATS/RabbitMQ и отдельные workers.

## 11. Где могут быть проблемы

### P0: Законность продаж и платежка

Проблема: платежный провайдер может отказать или заблокировать аккаунт из-за категории товара.  
Решение: до разработки production payment получить письменное разрешение провайдера и юриста по региону.

### P0: Возрастная проверка

Проблема: один код доступа не доказывает возраст.  
Решение: `code_activated` не равен `age_verified`; заказ доступен только после age verification.

### P0: Доверие к frontend

Проблема: пользователь может подделать цену, количество, user id или заказ через прямой API-запрос.  
Решение: backend пересчитывает все, валидирует Telegram initData, проверяет доступ, возраст, остатки.

### P1: Утечка кодов

Проблема: код можно переслать.  
Решение: одноразовые/лимитированные коды, TTL, привязка к Telegram user id, revoke, rate limit.

### P1: Дубли заказов и оплат

Проблема: Telegram, frontend или платежка могут повторить запрос/webhook.  
Решение: idempotency key, уникальные индексы, идемпотентные обработчики webhook.

### P1: Гонки по остаткам

Проблема: два пользователя покупают последний SKU одновременно.  
Решение: транзакции, row-level lock или атомарное обновление остатков, резерв с TTL.

### P1: Компрометация админ-бота

Проблема: админский Telegram аккаунт или bot token может быть скомпрометирован.  
Решение: allowlist, роли, audit log, подтверждение опасных действий, отдельный token, быстрый revoke.

### P1: Webhook spoofing

Проблема: злоумышленник шлет fake Telegram/payment webhook.  
Решение: Telegram `secret_token`, payment signature verification, rate limits, секретные пути.

### P2: Слишком много микросервисов на старте

Проблема: на 1000 клиентов можно утонуть в DevOps раньше, чем появится MVP.  
Решение: держать независимые слои и контракты, но физически можно стартовать с укрупненного backend core и выделять сервисы постепенно.

### P2: Персональные данные

Проблема: доставка, возраст и платежи создают персональные данные.  
Решение: минимизация данных, шифрование чувствительных полей, сроки удаления, доступ только ролям, audit log.

## 12. Итоговая рекомендация по MVP

Самый безопасный и быстрый MVP:

1. `Customer Bot` на aiogram 3.30.x, локально polling, production webhook.
2. `Admin Bot` на aiogram 3.30.x, отдельный token и allowlist.
3. `FastAPI backend` как независимый backend слой.
4. PostgreSQL + Redis/Valkey.
5. React + TypeScript + Vite для Mini App.
6. Серверная корзина и серверный checkout.
7. Заказ сначала уходит на админское подтверждение, потом создается платеж.
8. Payment Service с mock-provider на старте и реальным провайдером только после письменного подтверждения категории.
9. Коды доступа + отдельная возрастная проверка.
10. Все production updates от Telegram принимать через webhook с secret token.

## 13. Источники, проверенные при подготовке

- FastAPI на PyPI: https://pypi.org/project/fastapi/  
  Проверено: версия `0.138.0`, релиз 2026-06-20, Python `>=3.10`.
- aiogram на PyPI: https://pypi.org/project/aiogram/  
  Проверено: версия `3.30.0`, релиз 2026-07-17, Python `>=3.10`.
- Telegram Mini Apps: https://core.telegram.org/bots/webapps  
  Использовано: Mini App launch modes, `telegram-web-app.js`, `initData`, предупреждение не доверять `initDataUnsafe`, HMAC validation.
- Telegram Bot API `setWebhook`: https://core.telegram.org/bots/api#setwebhook  
  Использовано: HTTPS webhook, `secret_token`, `max_connections`, `allowed_updates`.
- Telegram Bot Payments: https://core.telegram.org/bots/payments  
  Использовано: платежи через сторонних провайдеров, Telegram не хранит карточные данные, нужно соблюдать правила провайдера.
- Stripe restricted businesses: https://stripe.com/legal/restricted-businesses  
  Проверено: страница обновлена 2026-05-13; tobacco/e-cigarettes/e-liquid находятся в restricted category и требуют дополнительной проверки/одобрения.
