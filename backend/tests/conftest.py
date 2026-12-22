import pytest

import app.main as main_module
from app.core.config import get_settings
from app.security.admin_auth import limpiar_nonces_revocados


@pytest.fixture(autouse=True)
def _reset_rate_limiter_between_tests():
    """Aísla SlowAPI, el cache de Settings y nonces revocados entre tests individuales."""
    main_module.limiter._storage.reset()
    get_settings.cache_clear()
    limpiar_nonces_revocados()
    yield
    main_module.limiter._storage.reset()
    get_settings.cache_clear()
    limpiar_nonces_revocados()
