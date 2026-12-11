# Telegram booking bot → Google Sheets

Python Telegram bot that collects a client booking (name, phone, service, date/time) and writes it to Google Sheets.

## What it does

- Conversational booking flow in Telegram (aiogram 3 FSM)
- Validates name, UA phone (10 local digits → `+380…`), service, and datetime
- Prevents double-booking the same date/time slot
- Appends or updates rows in Google Sheets via a service account
- Post-booking menu: **«Новий запис»** / **«Редагувати запис»**
- Dry-run / mock mode when credentials are missing

## Stack

- Python 3.11+
- [aiogram](https://docs.aiogram.dev/) 3.x
- [gspread](https://docs.gspread.org/) + Google service account
- pytest for validation unit tests

## Setup

1. Create a bot with [@BotFather](https://t.me/BotFather) → copy token to `BOT_TOKEN`.
2. Create a Google Sheet → copy ID from the URL (`/d/<ID>/edit`) → `GOOGLE_SHEETS_ID`.
3. Google Cloud: enable **Google Sheets API** → create a service account → download JSON key → save as `credentials/service-account.json` (gitignored).
4. Share the sheet with the service account `client_email` as **Editor**.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# fill BOT_TOKEN / GOOGLE_* / optional TIMEZONE
python -m bot.main
```

Without `BOT_TOKEN`, the app runs a **DRY_RUN** demo and writes `data/mock_bookings.jsonl`.

## Environment

| Variable | Required | Description |
|----------|----------|-------------|
| `BOT_TOKEN` | yes* | Telegram bot token (*auto dry-run if empty) |
| `GOOGLE_SHEETS_ID` | for Sheets | Spreadsheet ID |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | for Sheets | Path to service-account JSON |
| `GOOGLE_SHEETS_WORKSHEET` | no | Tab name (default `Bookings`) |
| `TIMEZONE` | no | IANA zone (default `Europe/Kyiv`) |
| `SERVICES` | no | Comma-separated service buttons |
| `DRY_RUN` | no | `1` = mock only |

## Sheet columns

`timestamp`, `name`, `phone`, `service`, `datetime`, `telegram_id`

Phone is stored as text (so `+380…` keeps the plus).

## Tests

```bash
pip install -r requirements.txt
pytest -q
```

## Notes

- Do not commit `.env` or service-account JSON.
- Service account scope used: Google Sheets API only.
