"""The night block keeps a share of the run even when the statistics queue is long."""
import inspect

import download_tennis_history as downloader
import history_backfill as backfill


def test_reserve_covers_a_full_block_and_stops_the_queue_before_the_run_cap():
    assert backfill.REQUEST_RESERVE >= backfill.DAYS_PER_RUN * 7
    source = inspect.getsource(downloader.main)
    guard = source.index("allocation - REQUEST_RESERVE")
    assert source.index("for match in paid_statistics:") < guard < source.index("enricher.enrich(match)")
