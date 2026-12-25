"""SEPREC Data CLI package: Gaceta Electrónica de Comercio & Directorio de Empresas."""

from seprec_data.http_client import (
    CHALLENGE_EXIT_CODE,
    ChallengeBlockedError,
    PoliteSeprecClient,
)

__all__ = [
    "CHALLENGE_EXIT_CODE",
    "ChallengeBlockedError",
    "PoliteSeprecClient",
    "__version__",
]

__version__ = "0.1.0"
