import pytest
from core.config import CASES


def pytest_addoption(parser):
    parser.addoption("--case", type=int, choices=list(CASES), required=True)


@pytest.fixture(scope="session")
def case(request):
    return CASES[request.config.getoption("--case")]
