"""Command line: run the server, or make a one-time link for a phone."""

from __future__ import annotations

import argparse
import asyncio
import logging

from .app import Rawmote
from .settings import Settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="rawmote", description="Your devices. Your command. Anywhere.")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the server (default)")
    command = commands.add_parser("add-phone", help="print a link that registers a phone")
    command.add_argument("--hours", type=float, default=1, help="how long it stays valid (default: 1)")
    options = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for chatty in ("httpx", "uvicorn.error"):
        logging.getLogger(chatty).setLevel(logging.WARNING)
    rawmote = Rawmote(Settings.from_env())
    if options.command == "add-phone":
        print(rawmote.join_link(options.hours * 60))
    else:
        asyncio.run(rawmote.serve())


if __name__ == "__main__":
    main()
