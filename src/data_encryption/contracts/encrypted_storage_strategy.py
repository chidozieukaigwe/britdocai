import logging
from abc import ABC
from pathlib import Path

from data_encryption.services.document_encryption_service import \
    get_encryption_service

logger = logging.getLogger("data_encryption.encrypted_storage_strategy")


class EncryptedStorageStrategy(ABC):
    """
    Base class for encrypted storage strategies.
    Provides common encryption/decryption functionality.
    """

    def __init__(self):
        self.encryption_service = get_encryption_service()

    def _encrypt_and_store(self, source_path: Path, destination_path: str) -> str:
        """
        Encrypt file and store to destination.

        Args:
            source_path: Path to source file.
            destination_path: Destination path for encrypted file.

        Returns:
            Path to stored encrypted file.
        """
        # This should be implemented by subclasses
        # They handle the actual storage mechanism
        raise NotImplementedError

    def _retrieve_and_decrypt(self, source_path: str, destination_path: Path) -> Path:
        """
        Retrieve encrypted file and decrypt to destination.

        Args:
            source_path: Path to encrypted file.
            destination_path: Path to decrypted file
        Returns:
            Path to decrypted file.
        """
        # This should be implemented by subclasses
        raise NotImplementedError

    def _encrypt_in_memory(self, data: bytes, destination_path: str) -> str:
        """
        Encrypt in-memory data and store.

        Args:
            data: Data to encrypt.
            destination_path; Destination path

        Returns:
            Path to store encrypted file.
        """
        raise NotImplementedError
