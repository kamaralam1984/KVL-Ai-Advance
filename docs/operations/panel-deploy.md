# Deploying with the KVL hosting panel

The panel (Admin → **Docker apps**) runs `docker-compose.prod.yml` on the panel Mac. No terminal is needed.

## 1. Create the app

| Field              | Value                                                                                                              |
| ------------------ | ------------------------------------------------------------------------------------------------------------------ |
| Code source        | **Upload ZIP** (GitHub → Code → Download ZIP) or **GitHub link** `https://github.com/kamaralam1984/KVL-Ai-Advance` |
| Compose file       | `docker-compose.prod.yml`                                                                                          |
| Public service     | `edge`                                                                                                             |
| Its container port | `8080`                                                                                                             |
| Health check path  | `/login`                                                                                                           |
| Public hostname    | e.g. `call.kvlbusinesssolutions.com`                                                                               |

## 2. Environment tab (before the first deploy)

Required. The stack refuses to start without them:

| Name                                          | What to put                                                                                             |
| --------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `PUBLIC_HOSTNAME`                             | The same hostname as above, without `https://`                                                          |
| `POSTGRES_PASSWORD`                           | Long random string. Never change it after the first deploy.                                             |
| `TELEPHONY_ENCRYPTION_KEYS`                   | Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `MFA_ENCRYPTION_KEYS`                         | Another Fernet key (generate it the same way)                                                           |
| `KVL_TTS_TOKEN`                               | Long random string                                                                                      |
| `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Your email provider. Port 587 + STARTTLS by default (`SMTP_PORT`, `SMTP_SECURITY` to change).           |
| `EMAIL_FROM`                                  | e.g. `KVL AI CALL <no-reply@kvlbusinesssolutions.com>`                                                  |

Optional: `ANTHROPIC_API_KEY`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `VOYAGE_API_KEY`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`.
A feature with no key shows "not configured".

First super admin (optional): set `BOOTSTRAP_OWNER_EMAIL`, `BOOTSTRAP_OWNER_PASSWORD` and `BOOTSTRAP_OWNER_NAME`. After migrations, each deploy makes sure this account exists, is verified and active, and holds `platform_owner`. If the stored password differs, the deploy resets it and signs that account out everywhere. If the password already matches, nothing changes. Once you can sign in, remove `BOOTSTRAP_OWNER_PASSWORD` from the Environment tab.

Keep a private copy of the encryption keys and the database password. If you lose them, saved provider credentials and MFA secrets cannot be read.

## 3. Deploy

Press **Deploy now**. The panel builds the images while the old release keeps serving. It starts the new release and switches traffic only after `/login` answers. If the health check fails, the previous release stays live. **Roll back** returns to the previous release; data in the database volume is kept.

## How traffic flows

`https://<hostname>` → Cloudflare → tunnel `kvl-apps` → panel app-router → `edge` (nginx) → `web`.
Phone-call media WebSockets (`/api/v1/voice/stream/…`) go from `edge` straight to `api`. Telephony webhooks use the same hostname, so set the provider callback base to `https://<hostname>`.

## Limits

- One Mac, so there is no redundancy: if the Mac or its internet is down, the app is down.
- Resource caps add up to about 3.5 GB of RAM (`mem_limit` in the compose file). Docker (Colima) must stay running.
- Run `infra/scripts/ops/backup.sh` against this database on a schedule. The panel does not back up Docker volumes yet.
