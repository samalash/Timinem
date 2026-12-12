# Timinem

A Discord music bot built with **`discord.py`**, **`Wavelink`**, and **`Lavalink v4`**, featuring isolated per-guild playback queues, YouTube search/video/playlist support, DAVE E2EE voice support, and automatic idle teardown.

## Architecture

Unlike v1 (where `/play` managed playback and looping inside a single command handler), v2 separates Discord command handling from audio streaming and voice lifecycle events:

```mermaid
flowchart LR
    U[Discord User] -->|/play, /queue, /skip...| B[TiminemBot - discord.py]
    B -->|REST / WebSocket| L[Lavalink v4.2+ Container]
    L -->|youtube-source plugin / OAuth2| YT[YouTube / Audio Sources]
    L -->|DAVE E2EE UDP Audio| VC[Discord Voice Channel]
    B -->|Per-guild TiminemPlayer| P1[Guild A Queue & Idle Timer]
    B -->|Per-guild TiminemPlayer| P2[Guild B Queue & Idle Timer]
```

- **Per-guild isolation (`TiminemPlayer`):** Every Discord server gets its own `wavelink.Player` subclass with independent queue, loop mode (`OFF`, `SONG`, `QUEUE`), and inactivity timer.
- **Event-driven playback:** `Wavelink` (`AutoPlayMode.partial`) and `MusicCog` event listeners (`on_wavelink_track_start`, `on_wavelink_track_end`, `on_voice_state_update`) advance tracks and schedule idle disconnects asynchronously—`/play` simply enqueues tracks and returns immediately.
- **Lavalink v4.2+ audio node:** Runs in its own container (`ghcr.io/lavalink-devs/lavalink:4`) with `dev.lavalink.youtube:youtube-plugin` and native DAVE voice encryption.

## Slash Commands

| Command | Description |
| :--- | :--- |
| `/play <song>` | Plays a YouTube search query, video link, playlist link, or configured custom track |
| `/pause` / `/unpause` | Pauses or resumes playback |
| `/seek <timestamp>` / `/forward [seconds]` / `/rewind [seconds]` / `/restart` | Jumps to a timestamp (`90`, `1:30`, `1:02:05`), seeks ±10s default, or restarts |
| `/skip` / `/skipto <pos>` | Skips the current track or jumps to a 1-based queue position |
| `/stop` / `/clear` | Stops playback and clears the queue, or clears upcoming tracks only |
| `/queue` | Displays a paginated embed of Now Playing + upcoming tracks |
| `/loop <song\|queue\|off>` | Sets loop mode |
| `/shuffle` | Shuffles upcoming tracks in the queue |
| `/move` / `/swap` / `/remove` | Reorders or removes queued tracks by 1-based position |
| `/join` / `/leave` | Joins or leaves your voice channel |
| `/ping` | Checks bot gateway latency |
| `/shutdown` | Shuts down Timinem (Manage Server or owner) |

## Local Development (`uv` + Docker)

### Prerequisites
- [uv](https://docs.astral.sh/uv/) (Python 3.14)
- Docker Desktop (for Lavalink v4)

### Quick Start

1. Copy `.env.example` to `.env` and fill in `DISCORD_TOKEN` and `LAVALINK_PASSWORD` (optionally set `SYNC_GUILD_ID` for instant command registration in a test server):
   ```powershell
   Copy-Item .env.example .env
   ```

2. Start everything in one command (boots `yt-cipher` + `lavalink`, waits until healthy, runs the bot, and runs `docker compose down` automatically when you press `Ctrl+C`):
   ```powershell
   uv run dev run
   ```

   Or control each step individually (`Makefile` targets match the same names if `make` is installed):
   ```powershell
   uv run dev up      # Start yt-cipher + lavalink in Docker (detached)
   uv run dev bot     # Run the bot locally against running Lavalink
   uv run dev logs    # Follow yt-cipher + lavalink logs
   uv run dev down    # Stop and remove Docker Compose containers
   uv run dev clear-commands [guild_id ...]  # Clear guild-scoped commands (defaults to SYNC_GUILD_ID)
   uv run dev check   # Run ruff lint and pytest
   ```

To run both Lavalink and the bot inside Docker together:
```powershell
docker compose --profile full up --build
```

## Optional Private Custom Tracks

To trigger private audio files without storing assets in git, place audio files in a gitignored folder outside the repo (for example `../private-assets/`) and point `CUSTOM_TRACKS_MANIFEST` in `.env` to a local JSON file (or inline JSON):

```json
{
  "custom trigger": {
    "title": "Display Title",
    "local_file": "example.mp3"
  }
}
```

When deploying to AWS, `s3_key` + `CUSTOM_TRACKS_S3_BUCKET` can be configured to generate short-lived S3 presigned URLs instead of reading local disk.

## AWS Wake-on-Demand Deployment & Auto-Deploy

Timinem can be hosted in AWS (`us-east-2`) using a **$0/mo-at-rest** wake-on-demand two-bot architecture:

1. **`Timinem Launcher` (AWS Lambda Function URL, Python 3.14 ARM64):** Handles `/startup` (alias `/timinem`), `/status`, and `/shutdown` via Discord HTTP Interactions (pure-Python Ed25519 verification) plus an hourly EventBridge hard max-runtime watchdog (`6h` default).
2. **`Timinem` (Standalone ARM64 ECS Fargate task — `0.5 vCPU`, `2 GB RAM`):** Runs `bot` (`essential: true`), `lavalink` v4, and `yt-cipher` side by side. When all guilds stay idle past `AUTO_SHUTDOWN_MINUTES`, the bot exits cleanly (`0`), immediately terminating the entire task and stopping compute billing.
3. **Auto-deploy on merge to `main` (`.github/workflows/deploy.yml`):** Validates code + CloudFormation templates on every PR, then (once bootstrapped) builds & pushes `linux/arm64` images via GitHub OIDC, uploads the Lambda zip, and updates the `timinem` CloudFormation stack automatically.

### Required SSM `SecureString` Parameters (`us-east-2`)
- `/timinem/discord-bot-token`
- `/timinem/launcher-bot-token`
- `/timinem/lavalink-password`
- `/timinem/yt-cipher-token`
- `/timinem/youtube-oauth-refresh-token` *(optional, only when `YOUTUBE_OAUTH_ENABLED=true`)*
- `/timinem/custom-tracks-manifest` *(optional, only when `CUSTOM_TRACKS_ENABLED=true`)*

### Required GitHub Repository Secrets (for Auto-Deploy)
Stored as Secrets so account IDs, bucket names, and Discord app identifiers stay masked in Actions logs:
- `AWS_DEPLOY_ROLE_ARN` *(from `timinem-bootstrap` stack output)*
- `ARTIFACTS_BUCKET` *(from `timinem-bootstrap` stack output)*
- `ECR_REPOSITORY_URI` *(from `timinem-bootstrap` stack output)*
- `LAUNCHER_APP_ID`
- `LAUNCHER_PUBLIC_KEY`

### Required & Optional GitHub Repository Variables
- `AWS_DEPLOY_ENABLED=true` *(required to enable the `deploy` job on pushes to `main`)*
- Optional flags: `YOUTUBE_OAUTH_ENABLED`, `CUSTOM_TRACKS_ENABLED`, `AUTO_SHUTDOWN_MINUTES`, `VOICE_INACTIVITY_MINUTES`, `MAX_RUNTIME_HOURS`

## Running Tests & Lint

```powershell
uv run dev check
```
