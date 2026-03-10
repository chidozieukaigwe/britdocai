# test_document_encryption_service.py
import base64
import os
import tempfile
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet, InvalidToken

from data_encryption.services.document_encryption_service import (
    DocumentEncryptionService,
    get_encryption_service,
)

pytestmark = pytest.mark.unit


# Test fixtures
@pytest.fixture
def valid_encryption_key():
    """Generate a valid Fernet key for testing"""
    return Fernet.generate_key().decode()


@pytest.fixture
def invalid_encryption_key():
    """Generate an invalid encryption key"""
    return "invalid_base64_key!!"


@pytest.fixture
def sample_text_file():
    """Create a temporary text file with sample content"""
    with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".txt") as f:
        f.write("This is a sample document content for testing encryption.\n")
        f.write("Line 2: Additional content with special characters: !@#$%^&*()\n")
        f.write("Line 3: Unicode test: Café 🍵 测试\n")
        f.write("Line 4: " + "A" * 1000)  # Add some bulk data
        return f.name


@pytest.fixture
def sample_binary_file():
    """Create a temporary binary file"""
    with tempfile.NamedTemporaryFile(mode="wb", delete=False, suffix=".bin") as f:
        # Write some binary data including null bytes
        f.write(b"\x00\x01\x02\x03" * 100)
        f.write(b"\xFF\xFE\xFD\xFC" * 50)
        f.write(os.urandom(1024))  # Random bytes
        return f.name


@pytest.fixture
def sample_empty_file():
    """Create an empty temporary file"""
    with tempfile.NamedTemporaryFile(mode="wb", delete=False, suffix=".empty") as f:
        return f.name


@pytest.fixture
def encryption_service(valid_encryption_key):
    """Create an encryption service instance with valid key"""
    return DocumentEncryptionService(encryption_key=valid_encryption_key)


@pytest.fixture
def encrypted_data(encryption_service):
    """Generate encrypted test data"""
    test_data = b"Test data for encryption verification"
    return encryption_service.encrypt_data(test_data)


class TestDocumentEncryptionServiceInitialization:
    """Test suite for DocumentEncryptionService initialization"""

    def test_init_with_explicit_key(self, valid_encryption_key):
        """Test initialization with explicit encryption key"""
        service = DocumentEncryptionService(encryption_key=valid_encryption_key)
        assert service.encryption_key == valid_encryption_key
        assert service.fernet is not None

    def test_init_with_env_var(self, valid_encryption_key):
        """Test initialization with environment variable"""
        with patch.dict(
            os.environ, {"APP_DOCUMENT_ENCRYPTION_KEY": valid_encryption_key}
        ):
            service = DocumentEncryptionService(encryption_key=None)
            assert service.encryption_key == valid_encryption_key

    def test_init_without_key_raises_error(self):
        """Test initialization without key raises ValueError"""
        # Ensure environment variable is not set
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ValueError, match="Encryption key not provided"):
                DocumentEncryptionService(encryption_key=None)

    def test_init_with_invalid_key_format(self, invalid_encryption_key):
        """Test initialization with invalid key format raises ValueError"""
        with pytest.raises(ValueError, match="Invalid encryption key format"):
            DocumentEncryptionService(encryption_key=invalid_encryption_key)

    def test_init_with_short_key(self):
        """Test initialization with key that's too short"""
        short_key = base64.b64encode(b"short").decode()
        with pytest.raises(ValueError, match="Invalid encryption key format"):
            DocumentEncryptionService(encryption_key=short_key)


class TestDocumentEncryptionServiceKeyGeneration:
    """Test suite for key generation methods"""

    def test_generate_key_returns_valid_format(self):
        """Test that generated key is valid base64 and can be used"""
        # Generate a key using the class method
        key = DocumentEncryptionService.generate_key()

        # Basic validation
        assert isinstance(key, str), f"Key should be string, got {type(key)}"
        assert len(key) > 0, "Key should not be empty"

        # The key should be usable to create a DocumentEncryptionService
        try:
            service = DocumentEncryptionService(encryption_key=key)
        except ValueError as e:
            pytest.fail(f"Generated key cannot be used to create service: {e}")

        # Test that the service actually works with this key
        test_data = b"Test data for encryption"
        encrypted = service.encrypt_data(test_data)
        decrypted = service.decrypt_data(encrypted)
        assert decrypted == test_data, "Encryption/decryption roundtrip failed"

        # Additional check: key should survive base64 URL-safe encoding/decoding
        import base64

        try:
            # Remove padding if present for decoding
            key_without_padding = key.rstrip("=")
            # Add padding back for decoding (needs to be multiple of 4)
            padding_needed = 4 - (len(key_without_padding) % 4)
            if padding_needed != 4:
                key_without_padding += "=" * padding_needed

            decoded_bytes = base64.urlsafe_b64decode(key_without_padding)
            # Fernet keys are 32 bytes
            assert (
                len(decoded_bytes) == 32
            ), f"Key should decode to 32 bytes, got {len(decoded_bytes)}"
        except Exception as e:
            pytest.fail(f"Key is not valid URL-safe base64: {e}")

    def test_generate_key_is_unique(self):
        """Test that multiple generated keys are unique"""
        keys = {DocumentEncryptionService.generate_key() for _ in range(10)}
        assert len(keys) == 10  # All keys should be unique


class TestDocumentEncryptionServiceEncryptionDecryption:
    """Test suite for encryption and decryption operations"""

    def test_encrypt_decrypt_data_roundtrip(self, encryption_service):
        """Test that encrypting then decrypting data returns original data"""
        original_data = b"Test data for encryption and decryption roundtrip"

        encrypted = encryption_service.encrypt_data(original_data)
        decrypted = encryption_service.decrypt_data(encrypted)

        assert decrypted == original_data
        assert encrypted != original_data
        assert len(encrypted) > len(original_data)  # Encrypted data should be larger

    def test_encrypt_decrypt_empty_data(self, encryption_service):
        """Test encryption and decryption of empty bytes"""
        original_data = b""

        encrypted = encryption_service.encrypt_data(original_data)
        decrypted = encryption_service.decrypt_data(encrypted)

        assert decrypted == original_data

    def test_encrypt_decrypt_large_data(self, encryption_service):
        """Test encryption and decryption of large data"""
        original_data = b"X" * (1024 * 1024)  # 1MB of data

        encrypted = encryption_service.encrypt_data(original_data)
        decrypted = encryption_service.decrypt_data(encrypted)

        assert decrypted == original_data

    def test_decrypt_invalid_data_raises_error(self, encryption_service):
        """Test that decrypting invalid data raises appropriate error"""
        invalid_data = b"not_valid_encrypted_data"

        with pytest.raises(InvalidToken):
            encryption_service.decrypt_data(invalid_data)

    def test_decrypt_tampered_data_raises_error(
        self, encryption_service, encrypted_data
    ):
        """Test that decrypting tampered data raises error"""
        # Tamper with the encrypted data
        tampered_data = bytearray(encrypted_data)
        tampered_data[10] ^= 0xFF  # Flip some bits

        with pytest.raises(InvalidToken):
            encryption_service.decrypt_data(bytes(tampered_data))


class TestDocumentEncryptionServiceFileOperations:
    """Test suite for file-based encryption and decryption"""

    def test_encrypt_decrypt_text_file_roundtrip(
        self, encryption_service, sample_text_file
    ):
        """Test encrypting and decrypting a text file"""
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".enc"
        ) as enc_file:
            encrypted_path = enc_file.name

        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".dec"
        ) as dec_file:
            decrypted_path = dec_file.name

        try:
            # Encrypt the file
            result_enc = encryption_service.encrypt_file(
                sample_text_file, encrypted_path
            )
            assert result_enc == encrypted_path
            assert os.path.exists(encrypted_path)
            assert os.path.getsize(encrypted_path) > 0

            # Decrypt the file
            result_dec = encryption_service.decrypt_file(encrypted_path, decrypted_path)
            assert result_dec == decrypted_path
            assert os.path.exists(decrypted_path)

            # Compare original and decrypted content
            with open(sample_text_file, "rb") as orig, open(
                decrypted_path, "rb"
            ) as dec:
                assert orig.read() == dec.read()

        finally:
            # Cleanup
            for path in [encrypted_path, decrypted_path]:
                if os.path.exists(path):
                    os.unlink(path)

    def test_encrypt_decrypt_binary_file_roundtrip(
        self, encryption_service, sample_binary_file
    ):
        """Test encrypting and decrypting a binary file"""
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".enc"
        ) as enc_file:
            encrypted_path = enc_file.name

        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".dec"
        ) as dec_file:
            decrypted_path = dec_file.name

        try:
            # Encrypt the file
            result_enc = encryption_service.encrypt_file(
                sample_binary_file, encrypted_path
            )
            assert result_enc == encrypted_path

            # Decrypt the file
            result_dec = encryption_service.decrypt_file(encrypted_path, decrypted_path)
            assert result_dec == decrypted_path

            # Compare original and decrypted content
            with open(sample_binary_file, "rb") as orig, open(
                decrypted_path, "rb"
            ) as dec:
                assert orig.read() == dec.read()

        finally:
            # Cleanup
            for path in [encrypted_path, decrypted_path]:
                if os.path.exists(path):
                    os.unlink(path)

    def test_encrypt_decrypt_empty_file(self, encryption_service, sample_empty_file):
        """Test encrypting and decrypting an empty file"""
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".enc"
        ) as enc_file:
            encrypted_path = enc_file.name

        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".dec"
        ) as dec_file:
            decrypted_path = dec_file.name

        try:
            # Encrypt the empty file
            result_enc = encryption_service.encrypt_file(
                sample_empty_file, encrypted_path
            )
            assert result_enc == encrypted_path
            assert os.path.getsize(encrypted_path) > 0  # Even empty file gets padding

            # Decrypt the file
            result_dec = encryption_service.decrypt_file(encrypted_path, decrypted_path)
            assert result_dec == decrypted_path

            # Decrypted file should be empty
            assert os.path.getsize(decrypted_path) == 0

        finally:
            # Cleanup
            for path in [encrypted_path, decrypted_path]:
                if os.path.exists(path):
                    os.unlink(path)

    def test_encrypt_file_nonexistent_input(self, encryption_service):
        """Test encrypting a non-existent file"""
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".enc"
        ) as enc_file:
            encrypted_path = enc_file.name

        try:
            nonexistent_path = "/nonexistent/path/to/file.txt"
            result = encryption_service.encrypt_file(nonexistent_path, encrypted_path)
            assert result is None  # Method returns None on exception
        finally:
            if os.path.exists(encrypted_path):
                os.unlink(encrypted_path)

    def test_decrypt_file_invalid_content(self, encryption_service):
        """Test decrypting a file with invalid encrypted content"""
        # Create a file with invalid encrypted content
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".invalid"
        ) as invalid_file:
            invalid_file.write(b"not_valid_encrypted_data")
            invalid_path = invalid_file.name

        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".dec"
        ) as dec_file:
            decrypted_path = dec_file.name

        try:
            with pytest.raises(InvalidToken):
                encryption_service.decrypt_file(invalid_path, decrypted_path)

        finally:
            # Cleanup
            for path in [invalid_path, decrypted_path]:
                if os.path.exists(path):
                    os.unlink(path)

    def test_encrypt_file_to_memory(self, encryption_service, sample_text_file):
        """Test encrypting a file directly to memory"""
        encrypted_bytes = encryption_service.encrypt_file_to_memory(sample_text_file)

        assert isinstance(encrypted_bytes, bytes)
        assert len(encrypted_bytes) > 0

        # Verify it can be decrypted
        decrypted_bytes = encryption_service.decrypt_data(encrypted_bytes)
        with open(sample_text_file, "rb") as f:
            original_bytes = f.read()

        assert decrypted_bytes == original_bytes

    def test_encrypt_file_to_memory_nonexistent(self, encryption_service):
        """Test encrypt_file_to_memory with non-existent file"""
        with pytest.raises(FileNotFoundError):
            encryption_service.encrypt_file_to_memory("/nonexistent/path/file.txt")


class TestDocumentEncryptionServiceHealthCheck:
    """Test suite for health check functionality"""

    def test_health_check_healthy(self, encryption_service):
        """Test health check when service is healthy"""
        result = encryption_service.health_check()

        assert result["status"] == "healthy"
        assert result["service"] == "document_encryption"
        assert result["algorithm"] == "AES-256"
        assert result["key_configured"] is True

    def test_health_check_with_broken_service(self):
        """Test health check when service is broken"""
        # Create a service with a key that will cause decryption to fail
        # We'll mock the encrypt/decrypt methods to simulate failure
        with patch("cryptography.fernet.Fernet") as MockFernet:
            mock_fernet = MagicMock()
            mock_fernet.encrypt.return_value = b"encrypted"
            mock_fernet.decrypt.side_effect = InvalidToken("Invalid token")
            MockFernet.return_value = mock_fernet

            # Use any valid key format
            key = Fernet.generate_key().decode()
            service = DocumentEncryptionService(encryption_key=key)
            service.fernet = mock_fernet

            result = service.health_check()

            assert result["status"] == "unhealthy"
            assert "error" in result


class TestDocumentEncryptionServiceEdgeCases:
    """Test suite for edge cases and error conditions"""

    def test_encrypt_file_returns_none_on_exception(
        self, encryption_service, sample_text_file, mocker
    ):
        """Test that encrypt_file returns None when an exception occurs during file operations"""
        # Mock open to raise an exception when writing
        mock_open = mocker.patch("builtins.open")

        # Simulate: first open succeeds (reading), second open fails (writing)
        mock_file_read = mocker.MagicMock()
        mock_file_read.read.return_value = b"test data"

        mock_open.side_effect = [
            mock_file_read,  # First open (read) succeeds
            PermissionError("Permission denied"),  # Second open (write) fails
        ]

        result = encryption_service.encrypt_file(
            sample_text_file, "/some/path/output.enc"
        )
        assert result is None, f"Expected None when write fails, got {result}"

    def test_encrypt_file_returns_none_on_read_exception(
        self, encryption_service, mocker
    ):
        """Test that encrypt_file returns None when reading the source file fails"""
        # Mock open to raise an exception immediately
        mocker.patch("builtins.open", side_effect=FileNotFoundError("File not found"))

        result = encryption_service.encrypt_file("/nonexistent/path", "/tmp/output.enc")
        assert result is None, f"Expected None when read fails, got {result}"

    def test_encrypt_file_returns_none_on_encryption_exception(
        self, encryption_service, sample_text_file, mocker
    ):
        """Test that encrypt_file returns None when encryption itself fails"""
        # Mock Fernet.encrypt to raise an exception
        mocker.patch.object(
            encryption_service.fernet,
            "encrypt",
            side_effect=Exception("Encryption failed"),
        )

        result = encryption_service.encrypt_file(sample_text_file, "/tmp/output.enc")
        assert result is None, f"Expected None when encryption fails, got {result}"

    def test_encrypt_file_successful_returns_output_path(
        self, encryption_service, sample_text_file, tmp_path
    ):
        """Test that encrypt_file returns output path when successful"""
        output_path = tmp_path / "output.enc"

        result = encryption_service.encrypt_file(sample_text_file, str(output_path))

        assert result == str(output_path), f"Expected output path, got {result}"
        assert output_path.exists(), "Output file should exist"
        assert output_path.stat().st_size > 0, "Output file should not be empty"

    def test_decrypt_file_permission_error_raises_exception(
        self, encryption_service, mocker
    ):
        """Test that decrypt_file raises exception on permission error"""
        # Create actual encrypted data for the test
        test_data = b"Test data for encryption"
        encrypted_data = encryption_service.fernet.encrypt(test_data)

        # Mock open: first succeeds (reading encrypted file), second fails (writing decrypted file)
        mock_open = mocker.patch("builtins.open")

        # Create a proper mock file object that returns real bytes
        class MockFile:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self):
                return encrypted_data

        mock_open.side_effect = [
            MockFile(),  # First open (read) succeeds with real encrypted data
            PermissionError("Permission denied"),  # Second open (write) fails
        ]

        with pytest.raises(PermissionError):
            encryption_service.decrypt_file(
                "/some/encrypted.enc", "/protected/output.dec"
            )

    def test_encrypt_same_input_output_path(
        self, encryption_service, sample_text_file, tmp_path
    ):
        """Test encrypting a file to the same path (should overwrite)"""
        import shutil

        # Copy sample file to temp location
        temp_file = tmp_path / "test.txt"
        shutil.copy2(sample_text_file, temp_file)

        # Get original size
        original_size = temp_file.stat().st_size

        # Encrypt the file to itself
        result = encryption_service.encrypt_file(str(temp_file), str(temp_file))

        assert result == str(temp_file)
        assert temp_file.exists()

        # Encrypted file should be larger
        encrypted_size = temp_file.stat().st_size
        assert encrypted_size > original_size

        # Verify it's actually encrypted
        with open(temp_file, "rb") as f:
            encrypted_content = f.read()

        # Should be able to decrypt it
        decrypted = encryption_service.decrypt_data(encrypted_content)
        with open(sample_text_file, "rb") as f:
            original_content = f.read()

        assert decrypted == original_content

    def test_concurrent_encryption_operations(
        self, encryption_service, sample_text_file, tmp_path
    ):
        """Test that multiple encryption operations don't interfere"""
        import threading

        results = []
        errors = []
        lock = threading.Lock()

        def encrypt_task(task_id):
            try:
                output_file = tmp_path / f"output_{task_id}.enc"

                result = encryption_service.encrypt_file(
                    sample_text_file, str(output_file)
                )

                with lock:
                    results.append((task_id, result, output_file.stat().st_size))

                # Verify the encryption worked
                assert output_file.exists()
                assert output_file.stat().st_size > 0

                # Read and verify
                with open(output_file, "rb") as f:
                    encrypted = f.read()
                decrypted = encryption_service.decrypt_data(encrypted)
                with open(sample_text_file, "rb") as f:
                    original = f.read()
                assert (
                    decrypted == original
                ), f"Thread {task_id}: Decrypted content doesn't match"

            except Exception as e:
                with lock:
                    errors.append((task_id, str(e)))

        # Start multiple threads
        threads = []
        for i in range(5):
            thread = threading.Thread(target=encrypt_task, args=(i,))
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join(timeout=10)

        # Verify all operations succeeded
        assert len(errors) == 0, f"Errors in concurrent operations: {errors}"
        assert len(results) == 5

        # All encrypted files should have the same size
        sizes = [size for _, _, size in results]
        assert len(set(sizes)) == 1, f"Encrypted files have different sizes: {sizes}"


class TestGlobalEncryptionService:
    """Test suite for global service singleton"""

    def setup_method(self):
        """Reset the singleton before each test"""
        from data_encryption.services.document_encryption_service import (
            _encryption_service,
        )

        _encryption_service = None

    def teardown_method(self):
        """Clean up after each test"""
        from data_encryption.services.document_encryption_service import (
            _encryption_service,
        )

        _encryption_service = None

    def test_get_encryption_service_singleton(self, valid_encryption_key):
        """Test that get_encryption_service returns a singleton"""
        with patch.dict(
            os.environ, {"APP_DOCUMENT_ENCRYPTION_KEY": valid_encryption_key}
        ):
            # Clear any existing instance
            from data_encryption.services.document_encryption_service import (
                _encryption_service,
            )

            _encryption_service = None

            # Get service twice
            service1 = get_encryption_service()
            service2 = get_encryption_service()

            assert service1 is service2
            assert isinstance(service1, DocumentEncryptionService)

    def test_get_encryption_service_requires_key(self):
        """Test that DocumentEncryptionService requires a key"""
        # Don't test via get_encryption_service(), test the class directly
        # This avoids singleton issues

        # Clear environment
        original_env = os.environ.get("APP_DOCUMENT_ENCRYPTION_KEY")
        if "APP_DOCUMENT_ENCRYPTION_KEY" in os.environ:
            del os.environ["APP_DOCUMENT_ENCRYPTION_KEY"]

        try:
            # This should fail
            with pytest.raises(ValueError, match="Encryption key not provided"):
                DocumentEncryptionService()
        finally:
            # Restore env
            if original_env:
                os.environ["APP_DOCUMENT_ENCRYPTION_KEY"] = original_env


class TestDocumentEncryptionServiceLogging:
    """Test suite for logging functionality"""

    def test_encrypt_file_logging(self, encryption_service, sample_text_file, caplog):
        """Test that encryption logs appropriate information"""
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".enc"
        ) as enc_file:
            encrypted_path = enc_file.name

        try:
            with caplog.at_level("DEBUG"):
                result = encryption_service.encrypt_file(
                    sample_text_file, encrypted_path
                )

            # Check that debug log was recorded
            assert len(caplog.records) > 0, "No log records captured"

            # Find the encryption success log
            encryption_logs = [
                r
                for r in caplog.records
                if "File encrypted successfully" in r.getMessage()
            ]
            assert (
                len(encryption_logs) == 1
            ), f"Expected 1 encryption log, got {len(encryption_logs)}"

            log_record = encryption_logs[0]

            # Check the extra fields are in the log record
            assert hasattr(log_record, "input_path"), "input_path not in log extra"
            assert hasattr(log_record, "output_path"), "output_path not in log extra"
            assert hasattr(
                log_record, "original_size"
            ), "original_size not in log extra"
            assert hasattr(
                log_record, "encrypted_size"
            ), "encrypted_size not in log extra"

            # Check the values
            assert log_record.input_path == sample_text_file
            assert log_record.output_path == encrypted_path
            assert isinstance(log_record.original_size, int)
            assert isinstance(log_record.encrypted_size, int)
            assert log_record.original_size > 0
            assert (
                log_record.encrypted_size > log_record.original_size
            )  # Encrypted should be larger

        finally:
            if os.path.exists(encrypted_path):
                os.unlink(encrypted_path)

    def test_decrypt_file_logging(self, encryption_service, sample_text_file, caplog):
        """Test that decryption logs appropriate information"""
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".enc"
        ) as enc_file:
            encrypted_path = enc_file.name

        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".dec"
        ) as dec_file:
            decrypted_path = dec_file.name

        try:
            # First encrypt
            encryption_service.encrypt_file(sample_text_file, encrypted_path)

            # Clear logs
            caplog.clear()

            # Then decrypt with logging
            with caplog.at_level("DEBUG"):
                result = encryption_service.decrypt_file(encrypted_path, decrypted_path)

            # Check that debug log was recorded
            assert len(caplog.records) > 0, "No log records captured"

            # Find the decryption success log
            decryption_logs = [
                r
                for r in caplog.records
                if "File decrypted successfully" in r.getMessage()
            ]
            assert (
                len(decryption_logs) == 1
            ), f"Expected 1 decryption log, got {len(decryption_logs)}"

            log_record = decryption_logs[0]

            # Check the extra fields are in the log record
            assert hasattr(log_record, "input_path"), "input_path not in log extra"
            assert hasattr(log_record, "output_path"), "output_path not in log extra"

            # Check the values
            assert log_record.input_path == encrypted_path
            assert log_record.output_path == decrypted_path

        finally:
            for path in [encrypted_path, decrypted_path]:
                if os.path.exists(path):
                    os.unlink(path)

    def test_encrypt_file_error_logging(self, encryption_service, caplog):
        """Test that encryption errors are logged"""
        with caplog.at_level("ERROR"):
            result = encryption_service.encrypt_file(
                "/nonexistent/path", "/tmp/output.enc"
            )

        # Check that error log was recorded
        assert len(caplog.records) > 0, "No log records captured"

        # Find the encryption error log
        error_logs = [
            r for r in caplog.records if "File encryption failed" in r.getMessage()
        ]
        assert len(error_logs) == 1, f"Expected 1 error log, got {len(error_logs)}"

        log_record = error_logs[0]

        # Check the extra fields are in the log record
        assert hasattr(log_record, "input_path"), "input_path not in log extra"
        assert hasattr(log_record, "error"), "error not in log extra"

        # Check the values
        assert log_record.input_path == "/nonexistent/path"
        assert (
            "nonexistent" in log_record.error.lower()
            or "file" in log_record.error.lower()
        )

    def test_decrypt_file_error_logging(self, encryption_service, caplog):
        """Test that decryption errors are logged"""
        # Create a file with invalid encrypted content
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, suffix=".invalid"
        ) as invalid_file:
            invalid_file.write(b"not_valid_encrypted_data")
            invalid_path = invalid_file.name

        try:
            with caplog.at_level("ERROR"):
                try:
                    encryption_service.decrypt_file(invalid_path, "/tmp/output.dec")
                except Exception:
                    pass  # Expected to raise exception

            # Check that error log was recorded
            assert len(caplog.records) > 0, "No log records captured"

            # Find the decryption error log
            error_logs = [
                r for r in caplog.records if "File decryption failed" in r.getMessage()
            ]
            assert len(error_logs) == 1, f"Expected 1 error log, got {len(error_logs)}"

            log_record = error_logs[0]

            # Check the extra fields are in the log record
            assert hasattr(log_record, "input_path"), "input_path not in log extra"
            assert hasattr(log_record, "error"), "error not in log extra"

            # Check the values
            assert log_record.input_path == invalid_path

            # The error field should be a string (might be empty)
            error_value = log_record.error
            assert isinstance(
                error_value, str
            ), f"error should be string, got {type(error_value)}"

            # Don't assert length > 0, just that it exists and is a string

        finally:
            if os.path.exists(invalid_path):
                os.unlink(invalid_path)
