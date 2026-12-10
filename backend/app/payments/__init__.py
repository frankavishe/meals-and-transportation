"""Payment providers. ClickPesa when credentials are configured, otherwise the mock."""

from app.config import settings
from app.payments.base import PaymentProvider

_provider: PaymentProvider | None = None


def get_provider() -> PaymentProvider:
    global _provider
    if _provider is None:
        if settings.clickpesa_client_id and settings.clickpesa_api_key:
            from app.payments.clickpesa import ClickPesaProvider

            _provider = ClickPesaProvider(
                client_id=settings.clickpesa_client_id,
                api_key=settings.clickpesa_api_key,
                checksum_key=settings.clickpesa_checksum_key,
                base_url=settings.clickpesa_base_url,
            )
        else:
            from app.payments.mock import MockProvider

            _provider = MockProvider()
    return _provider


def set_provider(provider: PaymentProvider | None) -> None:
    """Override the active provider (tests); None resets to configuration."""
    global _provider
    _provider = provider
