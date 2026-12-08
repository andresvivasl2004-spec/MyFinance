"""What the sidebar works out on every run and every page reads from."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AppContext:
    all_data_raw: Any          # every saved transaction, or None before the first import
    filtered_data: list        # rows for the accounts ticked in the sidebar
    months_avail: list         # "YYYY-MM" months present in filtered_data
    selected_sources: Any      # accounts ticked in the sidebar (None with no data)
    start_month: Any           # sidebar "From", None for All
    end_month: Any             # sidebar "To", None for All
    data_key: tuple            # cheap cache key standing in for filtered_data
    class_key: Any             # file stamp of the fund classification overrides
    values_key: Any            # file stamp of the recorded fund values
    d_main: Any                # process() result for the selected period, shared by tabs
