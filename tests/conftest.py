import pytest

from receipts import settle


@pytest.fixture(autouse=True)
def pauses(monkeypatch):
    """Tests never wait; they can see how long the code would have."""
    waited: list[float] = []
    monkeypatch.setattr(settle, "pause", waited.append)
    return waited
