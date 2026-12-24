import pytest

from p1s_monitor.i18n import DEFAULT_LANGUAGE, set_language


@pytest.fixture(autouse=True)
def default_language():
    set_language(DEFAULT_LANGUAGE)
    yield
    set_language(DEFAULT_LANGUAGE)
