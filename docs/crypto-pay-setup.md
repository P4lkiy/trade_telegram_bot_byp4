# Crypto Pay setup

The API gateway creates invoices through Crypto Pay and changes an order to
`paid` only after receiving a signed `invoice_paid` webhook. A successful
browser redirect is never treated as payment confirmation.

## Testnet

1. Open `@CryptoTestnetBot` in Telegram.
2. Open **Crypto Pay**, create an app, and copy its API token.
3. Generate a webhook path secret locally:

   ```sh
   python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
   ```

4. Add these values to the local `.env` file. Do not put the token in the Mini
   App frontend or commit it to Git.

   ```dotenv
   PAYMENT_PROVIDER=crypto_pay
   CRYPTO_PAY_API_TOKEN=token_from_cryptotestnetbot
   CRYPTO_PAY_BASE_URL=https://testnet-pay.crypt.bot/api
   CRYPTO_PAY_ACCEPTED_ASSETS=USDT,TON
   CRYPTO_PAY_REQUEST_TIMEOUT_SECONDS=10
   CRYPTO_PAY_WEBHOOK_PATH_SECRET=generated_urlsafe_secret
   ```

5. Publish the API through HTTPS and enable webhooks in the Crypto Pay app.
   Configure this exact URL in the app settings:

   ```text
   https://api.example.com/webhooks/payments/crypto-pay/generated_urlsafe_secret
   ```

## Production

Create a separate production Crypto Pay app and use its production token. Set
`CRYPTO_PAY_BASE_URL=https://pay.crypt.bot/api`. Never reuse a testnet token,
webhook path secret, or API token in production.

Crypto Pay signs every webhook with HMAC-SHA-256 over the raw request body. The
server derives the HMAC key from `SHA256(CRYPTO_PAY_API_TOKEN)` and also checks
the secret URL path, the invoice ID, fiat amount, fiat currency, and the UUID
stored in the invoice payload. Webhook delivery is intentionally idempotent;
duplicate signed requests return success without decrementing stock twice.
