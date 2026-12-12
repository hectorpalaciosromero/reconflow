from fastapi import Depends

from app.config import Settings, get_settings
from app.ports.dedup import DedupPort, build_dedup_port
from app.ports.storage import StoragePort, build_storage_port
from app.services.gemini_extractor import DocumentExtractorPort, GeminiExtractor


def get_storage(settings: Settings = Depends(get_settings)) -> StoragePort:
    return build_storage_port(settings)


def get_dedup(settings: Settings = Depends(get_settings)) -> DedupPort:
    return build_dedup_port(settings)


def get_extractor(settings: Settings = Depends(get_settings)) -> DocumentExtractorPort:
    return GeminiExtractor(settings)
