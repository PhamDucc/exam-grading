import re

import pytest
from core.config import BACKEND_DIR


@pytest.mark.parametrize("folder", ["api", "core", "eval"])
def test_platform_never_imports_a_case(folder):
    """Nền tảng chỉ nạp case qua core.worker (theo thư mục) hoặc gọi qua HTTP."""
    for path in (BACKEND_DIR / folder).rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import) cases\b", source, re.M), path
