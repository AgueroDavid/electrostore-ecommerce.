import pytest

import app.main as main_module


@pytest.fixture(autouse=True)
def _reset_rate_limiter_between_tests():
    """Aísla los contadores de SlowAPI entre tests individuales sin desactivar el limiter."""
    main_module.limiter._storage.reset()
    yield
    main_module.limiter._storage.reset()
