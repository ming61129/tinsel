# Tinsel

**Plans change. Your week can keep up.**

Tinsel is a personal planning agent built for [Fly.io Hack-mas 2026](https://fly.io/hackmas/). Tell it about a new task, a canceled meeting, or a morning you lost. It simulates two revised weeks, highlights every change, and saves only the plan you approve.

![Tinsel calendar](docs/desktop.png)

## What it does

- Turns conversational requests into structured planning operations using a tool-calling model through the **Sprites Google Gemini connector**.
- Schedules around fixed events, deadlines, dependencies, working hours, focus preferences, and lunch.
- Compares a minimum-disruption schedule with an earliest-finish schedule and explains which tasks cannot fit.
- Requires approval before saving. Rejects stale previews and supports undo.
- Stores each browser's calendar, conversation, preferences, and undo history in SQLite on the Sprite's persistent disk.
- Imports local text/Markdown notes. The owner can additionally import GitHub issues or Box text documents through Sprites connectors.
- Exports the saved calendar as an ICS file in UTC+8.
- Includes an optional ugly-sweater theme.

The model can only read the calendar and simulate changes. A deterministic scheduler checks constraints. The public demo isolates visitors with random HttpOnly session cookies. GitHub and Box imports require an owner token.

## Run locally

Requires Python 3.10 or later. No packages to install.

```bash
TINSEL_MODE=offline python3 server.py
```

Open http://localhost:8080. Offline mode is explicitly labeled and understands commands such as:

```text
Block Monday 09:00-12:00 for travel
Add: Record video, 2 hours, due Thursday, high; Add: Publish video, 30 minutes, due Friday, after Record video
I prefer working in the afternoon
Allow weekend tasks
Complete Prepare demo slides
```

Use **Start from scratch** to clear the sample calendar; this can also be undone.

## Deploy to Fly.io Sprites

1. Create a Fly.io account at https://fly.io/app/sign-up?s=hackmas and create a Sprite.
2. In the Fly dashboard, open your organization's **Connectors**, enable **Google Gemini** with your own API key, and grant access to this Sprite only. Restrict its allowed endpoints to the chat endpoint shown by the connector: POST `/v1beta/openai/chat/completions`, or the native POST `/v1beta/models/{model}:generateContent` if the connector uses Gemini's native API.
3. Optionally connect GitHub and/or Box and grant read access. Set `TINSEL_OWNER_TOKEN` in the service environment to enable these imports.
4. Copy this repository onto the Sprite. Confirm the connector listing from inside it:

```bash
curl -sS http://sprite.internal/v1/gateway/list   # Sprites 2
curl -sS https://api.sprites.dev/v1/gateway/list  # Sprites 1
```

5. From the repository directory inside the Sprite, run:

```bash
bash deploy.sh
```

6. Publish the demo URL. On Sprites 2, run locally:

```bash
fly sprites config update -o YOUR_ORG YOUR_SPRITE --url-auth public
fly sprites url -o YOUR_ORG YOUR_SPRITE
```

The service uses live mode on Sprites, so a missing connector is reported as an error rather than silently presenting the offline planner. Model calls are capped at 100 per day to protect free credit.

To add owner-only imports, include `TINSEL_OWNER_TOKEN` among the service's environment variables when registering it. Never commit that token.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `8080` | HTTP port |
| `TINSEL_DB` | `data/tinsel.sqlite3` | Persistent SQLite database |
| `TINSEL_MODE` | `auto` | `auto`, `live`, or `offline`; auto shows a notice if it falls back |
| `TINSEL_MODEL` | `gemini-3.1-flash-lite` | Tool-capable Gemini model; also overrides the model if the optional OpenRouter fallback is used |
| `SPRITES_GEMINI_URL` | discovered | Override the Google Gemini gateway base URL |
| `SPRITES_GEMINI_CHAT_PATH` | discovered | Override the Gemini path if the connector's usage snippet differs; `{model}` is replaced with the selected model |
| `TINSEL_DAILY_CALL_LIMIT` | `100` | Global daily limit on model requests |
| `SPRITES_GENERATION` | auto | `1` or `2`, to select the Sprites gateway |
| `SPRITES_OPENROUTER_URL` | discovered | Override the optional fallback OpenRouter gateway base URL |
| `SPRITES_OPENROUTER_CHAT_PATH` | discovered | Override chat path if the connector's usage snippet differs |
| `SPRITES_GITHUB_URL`, `SPRITES_BOX_URL` | discovered | Optional connector overrides |
| `SPRITES_BOX_API_PREFIX` | discovered or `/2.0` | Override Box API prefix |
| `TINSEL_BOX_FOLDER` | `0` | Box folder containing importable text files |
| `TINSEL_OWNER_TOKEN` | unset | Enables owner-only GitHub and Box imports |

Tinsel prefers the Google Gemini connector and uses OpenRouter only if Gemini is not available and an OpenRouter connector is. OpenRouter's fallback default model is `openai/gpt-4o-mini`. For Gemini, Tinsel prefers an OpenAI-compatible chat endpoint advertised by the connector and translates tool calls when only the native Gemini API is advertised. If no endpoint is advertised, it tries the OpenAI-compatible endpoint first and then the native endpoint.

No provider API key belongs in the application or repository.

## Test

```bash
python3 -m unittest discover -s tests -v
```

The HTTP integration tests cover scheduling constraints, approval, stale previews, session isolation, imports, calendar export, and persistence across a server restart. Connector tests use a local mock gateway. The same approval, reload, undo, import, and mobile flows were also checked manually through a browser automation session.

## Scope

Tinsel plans one displayed week at a time. Flexible tasks occupy continuous 30-minute increments. The initial project is a new Hack-mas 2026 project.
