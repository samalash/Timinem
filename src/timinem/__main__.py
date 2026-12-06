"""CLI entrypoint for running the Timinem Discord music bot."""

from __future__ import annotations

import logging

from dotenv import load_dotenv

from timinem.bot import TiminemBot
from timinem.config import Settings


def main() -> None:
    """Load environment configuration and start the Timinem bot."""
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    settings = Settings.from_env()
    bot = TiminemBot(settings)
    bot.run(settings.discord_token, log_handler=None)


if __name__ == "__main__":
    main()
