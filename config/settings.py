# config/settings.py
from __future__ import annotations

from pydantic import Field
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    mailbox_address: str = Field(..., alias="MAILBOX_ADDRESS")
    graph_key: str = Field(..., alias="GRAPH_KEY")

    prompt_key: str = Field("residuos_planta_es", alias="PROMPT_KEY")

    source_folder: str = Field("inbox", alias="SOURCE_FOLDER")
    folder_procesados: str = Field("Procesados", alias="FOLDER_PROCESADOS")
    folder_errores: str = Field("Errores", alias="FOLDER_ERRORES")

    poll_interval_s: int = Field(60, alias="POLL_INTERVAL_S")
    max_emails: int = Field(10, alias="MAX_EMAILS")
    max_attachment_mb: int = Field(25, alias="MAX_ATTACHMENT_MB")

    service2_cmd: str = Field(alias="SERVICE2_CMD")
    service2_cwd: Path = Field(alias="SERVICE2_CWD")

    service3_cmd: str = Field(alias="SERVICE3_CMD")
    service3_cwd: Path = Field(alias="SERVICE3_CWD")

    # ✅ NUEVO: working directory para que python encuentre los módulos con -m
    service2_workdir: str | None = Field(None, alias="SERVICE2_WORKDIR")
    service3_workdir: str | None = Field(None, alias="SERVICE3_WORKDIR")

    service2_timeout_s: int = Field(180, alias="SERVICE2_TIMEOUT_S")
    service3_timeout_s: int = Field(60, alias="SERVICE3_TIMEOUT_S")
    http_timeout_s: int = Field(60, alias="HTTP_TIMEOUT_S")

    log_level: str = Field("INFO", alias="LOG_LEVEL")
    log_dir: str = Field("logs", alias="LOG_DIR")

    class Config:
        env_file = ".env"
        extra = "ignore"
