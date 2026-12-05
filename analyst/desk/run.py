"""The desk's nightly run: settle the account, write tonight's packet, move the candidates book."""
from __future__ import annotations

from datetime import datetime

from analyst.desk import account, book, packet


def nightly(settings: dict, panel, now: datetime | None = None) -> tuple[dict, dict]:
    settled = account.settle(settings, panel)
    pk = packet.build(settings, panel)
    book.nightly(settings, panel, pk, now=now)
    return settled, pk
