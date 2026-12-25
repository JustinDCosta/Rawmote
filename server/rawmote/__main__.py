"""Command line: run the server, or make a one-time link for a phone or a computer."""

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
    for name, what in (("add-phone", "a link that registers a phone"), ("add-computer", "the install command for a computer")):
        command = commands.add_parser(name, help=f"print {what}")
        command.add_argument("--hours", type=float, default=1, help="how long it stays valid (default: 1)")
    options = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for chatty in ("httpx", "uvicorn.error"):
        logging.getLogger(chatty).setLevel(logging.WARNING)
    rawmote = Rawmote(Settings.from_env())
    if options.command == "add-phone":
        print(rawmote.join_link(options.hours * 60))
    elif options.command == "add-computer":
        print(rawmote.install_command(options.hours * 60))
    else:
        asyncio.run(rawmote.serve())


if __name__ == "__main__":
    main()
