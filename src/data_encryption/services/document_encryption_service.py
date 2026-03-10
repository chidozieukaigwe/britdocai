import base64
import logging
import os
from typing import Optional

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from ocr_engine.utils.secrets import read_secret

logger = logging.getLogger("data_encryption.document_encryption")


class DocumentEncryptionService:
    """
    AES-256 encryption service for document encryption at rest.
    Usee Fernet (AES-128-CBC with HMAC-SHA256) for authenticated encryption.
    """

    def __init__(self, encryption_key: Optional[str] = None):
        """
        Initialize the encryption service
        Args:
            encryption_key Base64-encoded encryption key from environment. If None, will attempt to load from ENCRYPTION_KEY env var.
        """
        self.encryption_key = encryption_key or (
            read_secret("APP_DOCUMENT_ENCRYPTION_KEY")
            or os.getenv("APP_DOCUMENT_ENCRYPTION_KEY")
        )
        if not self.encryption_key:
            raise ValueError(
                "Encryption key not provided and APP_DOCUMENT_ENCRYPTION_KEY environment variable not set"
            )

        # Validate key format
        try:
            self.fernet = Fernet(self.encryption_key.encode())
        except Exception as e:
            raise ValueError(f"Invalid encryption key format: {e}")

    @classmethod
    def generate_key(cls) -> str:
        """
        Generate a new encryption key for environment variable setup.
        Returns:
            Base64-encoded encryption key.
        """
        return Fernet.generate_key().decode()

    def encrypt_file(self, input_path: str, output_path: str) -> str:
        """
        Encrypt a file and write to output path.
        Args:
            input_path: Path to unencrypted file
            output_path: Path where encrypted file will be written
        Returns:
            Path to encrypted file
        """
        try:
            with open(input_path, "rb") as file:
                file_data = file.read()

            encrypted_data = self.fernet.encrypt(file_data)

            with open(output_path, "wb") as file:
                file.write(encrypted_data)

            logger.debug(
                f"File encrypted successfully",
                extra={
                    "input_path": input_path,
                    "output_path": output_path,
                    "original_size": len(file_data),
                    "encrypted_size": len(encrypted_data),
                },
            )

            return output_path
        except Exception as e:
            logger.error(
                f"File encryption failed",
                extra={"input_path": input_path, "error": str(e)},
            )

    def encrypt_data(self, data: bytes) -> bytes:
        """
        Encrypt in-memory data.
        Args:
            data: Raw bytes to encrypt

        Returns:
            Encrypted bytes
        """
        return self.fernet.encrypt(data)

    def decrypt_file(self, input_path: str, output_path: str) -> str:
        """
        Decrypt a file and write to output path.
        Args:
            input_path: Path to encrypted file
            output_path: Path where decrypted file will be written

        Returns:
            Path to decrypted file
        """
        try:
            with open(input_path, "rb") as file:
                encrypted_data = file.read()

            decrypted_data = self.fernet.decrypt(encrypted_data)

            with open(output_path, "wb") as file:
                file.write(decrypted_data)

            logger.debug(
                f"File decrypted successfully",
                extra={
                    "input_path": input_path,
                    "output_path": output_path,
                },
            )

            return output_path

        except Exception as e:
            logger.error(
                f"File decryption failed",
                extra={"input_path": input_path, "error": str(e)},
            )
            raise

    def decrypt_data(self, encrypted_data: bytes) -> bytes:
        """
        Decrypt in-memory data.

        Args:
            encrypted_data: Encrypted bytes

        Returns:
            Decrypted bytes
        """
        return self.fernet.decrypt(encrypted_data)

    def encrypt_file_to_memory(self, input_path: str) -> bytes:
        """
        Encrypt a file and write to output path.
        Args:
            input_path: Path to unencrypted file
        Returns:
            Encrypted bytes
        """
        with open(input_path, "rb") as file:
            file_data = file.read()

        return self.fernet.encrypt(file_data)

    def health_check(self) -> dict:
        """
        Perform encryption health check

        Returns:
            Health status dictionary
        """
        try:
            test_data = b"encryption_health_check"
            encrypted = self.encrypt_data(test_data)
            decrypted = self.decrypt_data(encrypted)

            return {
                "status": "healthy" if decrypted == test_data else "degraded",
                "service": "document_encryption",
                "algorithm": "AES-256",
                "key_configured": bool(self.encryption_key),
            }
        except Exception as e:
            return {
                "status": "unhealthy",
                "service": "document_encryption",
                "error": str(e),
            }


# Global encryption service instance
_encryption_service: Optional[DocumentEncryptionService] = None


def get_encryption_service() -> DocumentEncryptionService:
    """Get or initialize the global encryption service"""
    global _encryption_service
    if _encryption_service is None:
        _encryption_service = DocumentEncryptionService()
    return _encryption_service
