# MARKJANE Mini App

Клиентское приложение Telegram для каталога, корзины и оформления заказа.

## Local development

```bash
cd /Users/p4lkiy/Documents/mARKJANEBOT/services/miniapp
cp .env.example .env
npm install
npm run dev
```

Укажи в локальном `.env` Mini App публичный адрес API Gateway:

```dotenv
VITE_API_BASE_URL=http://localhost:8000
```

Ссылки для кнопок поддержки и отзыва указываются в корневом `.env` проекта:

```dotenv
MINIAPP_SUPPORT_URL=https://t.me/your_support_account
MINIAPP_FEEDBACK_URL=https://t.me/your_feedback_account
```

Допускаются только HTTPS-ссылки. Эти два адреса видны пользователям Mini App,
поэтому не помещай в них токены и другие секреты. После изменения перезапусти
Vite; без ссылок приложение сообщит, что они пока не настроены.

Для запуска без Telegram есть изолированный режим с тестовыми товарами:

```bash
VITE_DEMO_MODE=true npm run dev
```

Он работает только в development-среде, не отправляет запросы в API и не попадает в production-сборку.

## Checks

```bash
npm run lint
npm run build
```

## Production notes

- Mini App должна открываться по HTTPS URL, который указан у бота в BotFather.
- `VITE_API_BASE_URL` должен указывать на HTTPS API Gateway.
- В `MINIAPP_ALLOWED_ORIGIN` API Gateway указывается точный origin фронтенда.
- Telegram `initData` валидируется только на API Gateway; браузер не хранит сессию в `localStorage`.

## Telegram development preview

Для запуска в обычном Telegram Mini App нужен публичный HTTPS-адрес. В development
можно открыть только фронтенд через временный туннель, а Vite направит запросы `/api`
на локальный API Gateway:

```dotenv
VITE_API_BASE_URL=/api
```

Временный URL туннеля укажи как `CUSTOMER_MINIAPP_URL` в корневом `.env`, затем
перезапусти Customer Bot. Не включай `VITE_DEMO_MODE` в этом режиме: Mini App должна
получить и проверить Telegram `initData` через настоящий API Gateway.

При запуске Vite добавь hostname текущего туннеля в разрешённые хосты:

```bash
__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=your-tunnel.trycloudflare.com \
VITE_API_BASE_URL=/api npm run dev -- --host 127.0.0.1 --port 5173
```

Указывай только конкретный hostname без `https://`. Не используй
`server.allowedHosts: true`, поскольку это отключает защиту Vite от DNS rebinding.
