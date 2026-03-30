# Email LLM Service

An automated email processing system that monitors a Gmail inbox, routes incoming emails to specialized LLM models via Open WebUI, and sends back intelligent responses. Supports multimodal processing including business card extraction from image attachments.

## Architecture

```
                +-------------------+                  +--------------------+
                |                   |   Redis          |                    |
Gmail Inbox --> |  Watcher Service  | --> Stream 1 --> |  Processor Service |
  (IMAP)        |                   |                  |  (LLM routing)     |
                +-------------------+                  +---------+----------+
                                                                 |
                                                       Redis     |
                                                    Stream 2     v
                                                 +-------------------------+
                                                 |   Responder Service     |
                                                 |   (SMTP reply + cleanup)|
                                                 +-------------------------+
```

**Watcher** polls Gmail every 10 seconds for unseen emails, extracts text/HTML/attachments, and pushes structured messages onto a Redis stream. **Processor** consumes those messages, routes them to the appropriate LLM model based on subject and attachment analysis, and pushes the response onto a second stream. **Responder** picks up the response, sends the reply via SMTP, and deletes the original email.

All three services run as independent Docker containers communicating through Redis Streams with consumer groups for reliable delivery.

## Features

- **Intelligent routing** -- emails are routed to specialized models based on subject keywords and attachment content
- **Business card extraction** -- detects business cards in image attachments and extracts structured contact data (name, title, phone, email, company, address)
- **Multimodal support** -- handles text, HTML, inline images, and file attachments
- **Image optimization** -- automatically rescales large images (max 2048px) before sending to LLMs
- **Email lifecycle management** -- processes, responds, and cleans up original emails automatically

## Routing Logic

| Subject contains | Has image? | Image is business card? | Model used |
|---|---|---|---|
| `business`, `bd`, `business development` | Yes | Yes | `BC_MODEL_NAME` (business card extractor) |
| `business`, `bd`, `business development` | Yes | No | `BD_MODEL_NAME` (BD assistant) |
| `business`, `bd`, `business development` | No | -- | `BD_MODEL_NAME` (BD assistant) |
| Anything else | Yes | -- | `MODEL_NAME` (base model) |
| Anything else | No | -- | `MODEL_NAME` (base model) |

## Project Structure

```
email_llm_service/
├── docker-compose.yml
├── redis.conf
├── env.example
├── watcher/
│   ├── Dockerfile
│   ├── gmail_watcher.py          # IMAP polling, email parsing, Redis producer
│   └── requirements.txt
├── processor/
│   ├── Dockerfile
│   ├── llm_processor.py          # LLM routing, model calls, response parsing
│   └── requirements.txt
├── responder/
│   ├── Dockerfile
│   ├── responder.py              # SMTP replies, email deletion
│   └── requirements.txt
└── owui_pipelines/
    └── business_card_processing.py   # Open WebUI pipeline for card extraction
```

## Prerequisites

- Docker and Docker Compose
- A Gmail account with an [app password](https://support.google.com/accounts/answer/185833)
- A running [Open WebUI](https://github.com/open-webui/open-webui) instance with your desired models configured

## Setup

1. **Configure environment variables**

   ```bash
   cp env.example .env
   ```

   Edit `.env` with your credentials:

   ```env
   EMAIL_ADDRESS="you@gmail.com"
   EMAIL_APP_PASSWORD="xxxx xxxx xxxx xxxx"
   REDIS_PASSWORD="your-redis-password"
   REDIS_HOST="redis"
   REDIS_PORT=6379
   REDIS_URL="redis://:your-redis-password@redis:6379"
   OWUI_BASE_URL="http://host.docker.internal:3000"
   OWUI_API_KEY="sk-your-api-key"
   MODEL_NAME="gemma3:4b"
   BC_MODEL_NAME="business_card_processing"
   BD_MODEL_NAME="business-development-assistant"
   ```

2. **Update Redis password**

   If you changed `REDIS_PASSWORD`, update it in `redis.conf` as well:

   ```
   requirepass your-redis-password
   ```

3. **Start all services**

   ```bash
   docker compose up --build
   ```

   Services start in order: Redis, then Watcher, Processor, and Responder.

4. **View logs**

   ```bash
   docker compose logs -f           # all services
   docker compose logs -f processor # single service
   ```

## Stopping

```bash
docker compose down
```

## Environment Variables

| Variable | Description |
|---|---|
| `EMAIL_ADDRESS` | Gmail address to monitor and send from |
| `EMAIL_APP_PASSWORD` | Gmail app password (not your regular password) |
| `REDIS_PASSWORD` | Password for the Redis instance |
| `REDIS_HOST` | Redis hostname (`redis` when using Docker Compose) |
| `REDIS_PORT` | Redis port (default `6379`) |
| `REDIS_URL` | Full Redis connection URL |
| `OWUI_BASE_URL` | Open WebUI base URL |
| `OWUI_API_KEY` | Open WebUI API key |
| `MODEL_NAME` | Default/base LLM model |
| `BC_MODEL_NAME` | Model for business card extraction |
| `BD_MODEL_NAME` | Model for business development queries |
