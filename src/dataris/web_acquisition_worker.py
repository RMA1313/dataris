"""Initialize Twisted's configured reactor before loading Scrapy."""

from __future__ import annotations

from typing import Any


def crawl_worker_entrypoint(
    seed_urls: tuple[str, ...],
    limits: Any,
    output_directory: str,
    output: Any,
    transport_factory: Any = None,
) -> None:
    try:
        from scrapy.utils.reactor import install_reactor

        install_reactor("twisted.internet.selectreactor.SelectReactor")

        from dataris.web_acquisition import _crawl_worker

        _crawl_worker(seed_urls, limits, output_directory, output, transport_factory)
    except BaseException:
        import traceback

        output.put({"worker_error": traceback.format_exc()[-16_384:]})
        raise
