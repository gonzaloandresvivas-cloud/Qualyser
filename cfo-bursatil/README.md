# CFO Bursátil (PPI + Claude + Telegram + GitHub Actions)

Un CFO personal que todos los días hábiles releva el mercado, lee tu cartera real en **PPI** y te manda por **Telegram** qué hacer con cada inversión. También le podés escribir preguntas por el chat del bot.

```
GitHub Actions (cron)
   │
   ├─ PPI API ─────────► posiciones, liquidez, precios históricos (SMA50/200, RSI, variaciones)
   ├─ Claude + búsqueda web ─► contexto de mercado del día + análisis + recomendación por activo
   └─ Telegram Bot ────► informe diario a las 09:30 y respuestas a tus preguntas
```

| Workflow | Cuándo corre | Qué hace |
|---|---|---|
| `cfo-reporte-diario.yml` | Lunes a viernes, 09:30 hora Argentina (y a mano) | Informe completo: mercado, cartera, MANTENER/COMPRAR MÁS/REDUCIR/VENDER/VIGILAR por activo, acciones para hoy |
| `cfo-chat-telegram.yml` | Cada 15 min, de 09:00 a 20:59 hora Argentina (y a mano) | Responde los mensajes que le mandaste al bot |

Comandos del bot: `/reporte` (informe ahora), `/cartera` (posiciones y pesos, sin análisis), `/ayuda`. Cualquier otro texto se toma como una pregunta.

## Configuración (una sola vez, unos 15 minutos)

### 1. Bot de Telegram
1. En Telegram, hablale a **@BotFather** → `/newbot` → elegí nombre y usuario. Guardá el **token**.
2. Mandale cualquier mensaje a tu bot nuevo.
3. Abrí `https://api.telegram.org/bot<TOKEN>/getUpdates` en el navegador y copiá el número de `"chat":{"id": ...}`. Ese es tu **chat id**. El bot solo responde a ese chat.

### 2. API de PPI
En la web de PPI: **Mi cuenta → Gestión → API** (o pedila a tu asesor). Generá la **clave pública** y la **clave privada**. Alcanza con permisos de lectura: este sistema nunca envía órdenes.

### 3. API de Claude
Creá una API key en [platform.claude.com](https://platform.claude.com) → *API Keys* y cargale saldo. Por cada informe con búsquedas web se gastan centavos de dólar.

### 4. Secrets en GitHub
En el repositorio: **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Valor |
|---|---|
| `ANTHROPIC_API_KEY` | API key de Claude |
| `PPI_API_KEY` | Clave pública de PPI |
| `PPI_API_SECRET` | Clave privada de PPI |
| `TELEGRAM_BOT_TOKEN` | Token de BotFather |
| `TELEGRAM_CHAT_ID` | Tu chat id |
| `PPI_ACCOUNT` | *(opcional)* número de comitente, si tenés más de una cuenta |
| `CARTERA_COSTOS` | *(opcional, recomendado)* tu precio promedio de compra por ticker, para calcular ganancia/pérdida y stops. Formato YAML, uno por línea: `GGAL: 4800` |

### 5. Tu perfil
Editá `config.yml` con tu perfil de riesgo, horizonte, moneda base, reglas (concentración máxima, stop-loss, liquidez mínima) y los temas de mercado a seguir.

### 6. Probar
**Actions → CFO Bursátil - informe diario → Run workflow**. En uno o dos minutos te llega el informe a Telegram.

## Privacidad
- Las claves, los montos y los precios de compra viven solo en los *secrets* de GitHub. `config.yml` no tiene datos sensibles.
- El script no imprime datos de la cartera en los logs de Actions: si el repositorio es público, cualquiera puede leer esos logs.
- Ojo: este repositorio también publica la web (GitHub Pages), así que todo lo que esté dentro de `cfo-bursatil/` queda visible públicamente. Por eso no hay que guardar ahí nada personal.

## Notas
- **No es asesoramiento financiero matriculado.** El CFO analiza y recomienda; vos decidís y operás en PPI.
- El chat no es instantáneo: tarda hasta 15 minutos en responder. Para cambiar la frecuencia o el horario, editá el `cron` del workflow (está en UTC; Argentina es UTC-3).
- Si el repositorio es privado, cada corrida consume minutos de Actions (el plan gratis trae 2.000 por mes). El chat cada 15 minutos usa unos 1.300 por mes; si te quedás corto, bajalo a cada 30 minutos. En repositorios públicos los minutos son gratis.
- GitHub pausa los workflows programados después de 60 días sin commits en el repositorio. Si dejan de llegar informes, reactivalos desde la pestaña Actions.
- En los feriados de Argentina y EE.UU. a la vez no se manda informe.
- Prueba local sin PPI ni Telegram (solo necesita `ANTHROPIC_API_KEY`): `python cfo.py reporte --demo`.
