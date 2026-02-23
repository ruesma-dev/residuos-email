# main.py
from __future__ import annotations

import logging
from pathlib import Path

from config.logging_config import configure_logging
from config.settings import Settings
from infrastructure.graph.token_provider import GraphTokenProvider
from infrastructure.graph.mail_client import GraphMailClient
from infrastructure.runners.service2_runner import Service2Runner
from infrastructure.runners.service3_runner import Service3Runner
from application.pipelines.polling_pipeline import PollingPipeline

logger = logging.getLogger(__name__)


def main() -> int:
    settings = Settings()
    configure_logging(Path(settings.log_dir), settings.log_level)

    logger.info("Arranque email-residuos (polling)")
    logger.info("mailbox=%s prompt_key=%s poll=%ss", settings.mailbox_address, settings.prompt_key, settings.poll_interval_s)

    tp = GraphTokenProvider(settings.graph_key, timeout_s=settings.http_timeout_s)
    graph = GraphMailClient(tp, timeout_s=settings.http_timeout_s)

    runner2 = Service2Runner(
        cmd=settings.service2_cmd,
        timeout_s=settings.service2_timeout_s,
        workdir=Path(settings.service2_workdir),
    )

    runner3 = Service3Runner(
        cmd=settings.service3_cmd,
        timeout_s=settings.service3_timeout_s,
        workdir=Path(settings.service3_workdir),
    )

    PollingPipeline(graph=graph, runner2=runner2, runner3=runner3).run_forever(settings)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
