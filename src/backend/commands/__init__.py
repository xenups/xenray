"""Command registry for the XenRay Python backend sidecar."""

from __future__ import annotations

from src.backend.commands.application import COMMANDS as APPLICATION_COMMANDS
from src.backend.commands.chains import COMMANDS as CHAINS_COMMANDS
from src.backend.commands.connection import COMMANDS as CONNECTION_COMMANDS
from src.backend.commands.network import COMMANDS as NETWORK_COMMANDS
from src.backend.commands.profiles import COMMANDS as PROFILES_COMMANDS
from src.backend.commands.settings import COMMANDS as SETTINGS_COMMANDS
from src.backend.commands.subscriptions import COMMANDS as SUBSCRIPTIONS_COMMANDS
from src.backend.commands.system import COMMANDS as SYSTEM_COMMANDS
from src.backend.dispatcher import CommandDispatcher


def register_all_commands(dispatcher: CommandDispatcher) -> None:
    """Register all supported backend IPC command handlers."""
    for group in (
        APPLICATION_COMMANDS,
        CONNECTION_COMMANDS,
        PROFILES_COMMANDS,
        SUBSCRIPTIONS_COMMANDS,
        CHAINS_COMMANDS,
        SETTINGS_COMMANDS,
        NETWORK_COMMANDS,
        SYSTEM_COMMANDS,
    ):
        dispatcher.register_many(group)
