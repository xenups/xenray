"""Dependency Injection Container for XenRay core application services."""

from typing import Optional

from dependency_injector import containers, providers

from src.core.app_context import AppContext
from src.core.connection_manager import ConnectionManager
from src.services.monitoring.network_stats import NetworkStatsService


class ApplicationContainer(containers.DeclarativeContainer):
    """DI Container for application-wide core dependencies."""

    _instance = None

    def __new__(cls, *args, **kwargs):
        inst = super().__new__(cls)
        cls._instance = inst
        return inst

    @classmethod
    def get_instance(cls):
        return cls._instance

    app_context = providers.Singleton(AppContext.create)

    connection_manager = providers.Singleton(
        ConnectionManager,
        app_context=app_context,
    )

    network_stats = providers.Resource(
        NetworkStatsService,
    )


def get_connection_manager() -> Optional[ConnectionManager]:
    """Get active ConnectionManager instance from container if initialized."""
    instance = ApplicationContainer.get_instance()
    if instance:
        try:
            return instance.connection_manager()
        except Exception:
            pass
    return None
