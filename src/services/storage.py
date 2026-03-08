# services/storage.py (Complete Implementation)
import logging
import time
import tempfile
from datetime import datetime, timezone
from typing import BinaryIO, Optional, Dict, Union, Any, Tuple
import uuid
from pathlib import Path
import re
import os
import cv2
from botocore.exceptions import ClientError
import sentry_sdk

from ocr_engine.config.infrastructure.registry import infrastructure_registry
from ocr_engine.config.infrastructure.cloud_paths import CloudPathService
from data_encryption.services.document_encryption_service import get_encryption_service

logger = logging.getLogger("services.storage")


class StorageService:
    """Cloud storage business logic service with encryption capabilities"""

    def __init__(self):
        # Get infrastructure from registry
        self.client = infrastructure_registry.get("storage_client")
        self.config = infrastructure_registry.get("storage_config")

        if not self.client or not self.config:
            raise RuntimeError("Storage not initialized. Run bootstrap first.")

        self.bucket = self.config.get("bucket_name")
        self.max_file_size_mb = self.config.get("max_file_size_mb", 100)

        # Initialize cloud path service
        self.path_service = CloudPathService()

        # Initialize encryption service
        self.encryption_service = get_encryption_service()

    # ============ CORE UPLOAD METHODS ============

    async def upload_encrypted_document(
            self,
            file_data: BinaryIO,
            filename: str,
            user_id: str,
            document_id: Optional[str] = None,
            content_type: str = "application/pdf",
            metadata: Optional[Dict] = None
    ) -> Dict[str, str]:
        """
        Upload document with mandatory encryption.
        Single unified method for all document uploads.
        """
        document_id = document_id or str(uuid.uuid4())

        # Generate secure path with user context
        object_key = self._generate_user_aware_path(
            user_id=user_id,
            document_id=document_id,
            filename=filename,
            file_type="documents"
        )

        # Prepare metadata
        full_metadata = {
            "user_id": user_id,
            "document_id": document_id,
            "original_filename": filename,
            "upload_timestamp": str(datetime.now(timezone.utc)),
            "encrypted": "true",
            "encryption_algorithm": "AES-256"
        }
        if metadata:
            full_metadata.update(metadata)

        try:
            # Read file data
            file_content = file_data.read()

            # Encrypt the data
            encrypted_data = self.encryption_service.encrypt_data(file_content)

            # Upload encrypted content
            self.client.put_object(
                Bucket=self.bucket,
                Key=object_key,
                Body=encrypted_data,
                ContentType=content_type,
                Metadata=full_metadata
            )

            logger.info(f"Encrypted document uploaded: {object_key}")

            return {
                "document_id": document_id,
                "object_key": object_key,
                "s3_uri": f"s3://{self.bucket}/{object_key}",
                "presigned_url": await self.generate_presigned_url(object_key),
                "encrypted": True
            }

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to upload encrypted document: {str(e)}")
            raise

    async def upload_encrypted_image(
            self,
            image_data: bytes,
            filename: str,
            user_id: str,
            document_id: str,
            content_type: str = "image/jpeg"
    ) -> Dict[str, str]:
        """
        Upload image with encryption.
        """
        import io
        file_obj = io.BytesIO(image_data)

        return await self.upload_encrypted_document(
            file_data=file_obj,
            filename=filename,
            user_id=user_id,
            document_id=document_id,
            content_type=content_type,
            metadata={"file_type": "image"}
        )

    def upload_opencv_image(
            self,
            opencv_image,
            filename: str,
            user_id: str,
            document_id: str,
            page_num: Optional[int] = None
    ) -> str:
        """
        Upload OpenCV image with encryption.
        Equivalent to upload_image from PDFProcessingS3StorageStrategy.
        """
        try:
            # Encode image to JPEG in memory
            success, encoded_image = cv2.imencode('.jpg', opencv_image)

            if not success:
                raise Exception(f"Failed to encode image to JPEG")

            # Prepare metadata
            metadata = {"file_type": "image"}
            if page_num is not None:
                metadata["page_num"] = str(page_num)

            # Upload encrypted image
            result = self.upload_encrypted_image_sync(
                image_data=encoded_image.tobytes(),
                filename=filename,
                user_id=user_id,
                document_id=document_id,
                content_type='image/jpeg',
                metadata=metadata
            )

            logger.debug(f"Encrypted OpenCV image uploaded", extra={
                "object_key": result["object_key"],
                "user_id": user_id,
                "document_id": document_id,
                "page_num": page_num
            })

            return result["object_key"]

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to upload OpenCV image: {str(e)}")
            raise

    def upload_encrypted_image_sync(
            self,
            image_data: bytes,
            filename: str,
            user_id: str,
            document_id: str,
            content_type: str = "image/jpeg",
            metadata: Optional[Dict] = None
    ) -> Dict[str, str]:
        """
        Synchronous version of upload_encrypted_image for use in background tasks.
        """
        import io

        # Generate secure path
        object_key = self._generate_user_aware_path(
            user_id=user_id,
            document_id=document_id,
            filename=filename,
            file_type="images"
        )

        # Prepare metadata
        full_metadata = {
            "user_id": user_id,
            "document_id": document_id,
            "original_filename": filename,
            "upload_timestamp": str(datetime.now(timezone.utc)),
            "encrypted": "true",
            "encryption_algorithm": "AES-256",
            "content_type": content_type
        }
        if metadata:
            full_metadata.update(metadata)

        try:
            # Encrypt the image data
            encrypted_data = self.encryption_service.encrypt_data(image_data)

            # Upload encrypted content
            self.client.put_object(
                Bucket=self.bucket,
                Key=object_key,
                Body=encrypted_data,
                ContentType=content_type,
                Metadata=full_metadata
            )

            return {
                "document_id": document_id,
                "object_key": object_key,
                "s3_uri": f"s3://{self.bucket}/{object_key}",
                "encrypted": True
            }

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to upload encrypted image: {str(e)}")
            raise

    # ============ DOWNLOAD METHODS ============

    async def download_decrypted_document(
            self,
            object_key: str,
            local_path: Optional[Path] = None
    ) -> Path:
        """
        Download and decrypt a document.
        Equivalent to download_file from PDFProcessingS3StorageStrategy.
        """
        if not local_path:
            local_path = Path(tempfile.mktemp(suffix=".decrypted"))

        # Download encrypted file to temporary location
        encrypted_temp = local_path.with_suffix('.encrypted')

        try:
            # Download file
            self.client.download_file(
                self.bucket,
                object_key,
                str(encrypted_temp)
            )

            # Decrypt the file
            self.encryption_service.decrypt_file(
                str(encrypted_temp),
                str(local_path)
            )

            logger.debug(f"Document downloaded and decrypted", extra={
                "object_key": object_key,
                "local_path": str(local_path)
            })

            return local_path

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to download and decrypt document: {str(e)}")
            raise
        finally:
            # Clean up encrypted temp file
            encrypted_temp.unlink(missing_ok=True)

    def download_decrypted_document_sync(
            self,
            object_key: str,
            local_path: Path
    ) -> Path:
        """
        Synchronous version for use in background tasks.
        """
        # Download encrypted file to temporary location
        encrypted_temp = local_path.with_suffix('.encrypted')

        try:
            # Download file
            self.client.download_file(
                self.bucket,
                object_key,
                str(encrypted_temp)
            )

            # Decrypt the file
            self.encryption_service.decrypt_file(
                str(encrypted_temp),
                str(local_path)
            )

            return local_path

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to download and decrypt document (sync): {str(e)}")
            raise
        finally:
            # Clean up encrypted temp file
            encrypted_temp.unlink(missing_ok=True)

    # ============ PATH GENERATION & UTILITIES ============

    def _generate_user_aware_path(
            self,
            user_id: str,
            document_id: str,
            filename: str,
            file_type: str = "documents"
    ) -> str:
        """
        Generate secure S3 path with user context.
        """
        # Sanitize components
        sanitized_user_id = self._sanitize_filename(user_id)
        sanitized_doc_id = self._sanitize_filename(document_id)
        sanitized_filename = self._sanitize_filename(filename)
        sanitized_file_type = self._sanitize_filename(file_type)

        # Construct path: users/{user_id}/{file_type}/{document_id}/{filename}
        safe_path = f"users/{sanitized_user_id}/{sanitized_file_type}/{sanitized_doc_id}/{sanitized_filename}"

        # Security validation
        if '..' in safe_path or safe_path.startswith('/'):
            raise ValueError(f"Generated path is unsafe: {safe_path}")

        return safe_path

    def _sanitize_filename(self, filename: str) -> str:
        """
        Sanitize filename to prevent path traversal attacks.
        """
        if not filename or not isinstance(filename, str):
            raise ValueError("Filename must be a non-empty string")

        # Extract basename to remove any path components
        basename = os.path.basename(filename)

        # Remove null bytes and control characters
        basename = ''.join(char for char in basename if ord(char) >= 32 and ord(char) != 127)

        # Remove leading/trailing whitespace, dots, and hyphens
        basename = basename.strip(' \t\n\r\f\v.-')

        # Replace path traversal sequences
        basename = re.sub(r'\.\.+', '_', basename)

        # Replace potentially dangerous characters
        basename = re.sub(r'[^\w\s.\-]', '_', basename)

        # Replace multiple underscores with single underscore
        basename = re.sub(r'_+', '_', basename)

        # Remove any resulting leading/trailing special characters
        basename = basename.strip('_.-')

        # Ensure filename is not empty
        if not basename:
            basename = "sanitized_file"

        # Limit filename length
        if len(basename) > 255:
            basename = basename[:255]

        return basename

    def parse_object_key(self, object_key: str) -> Dict[str, str]:
        """
        Parse object key to extract components.
        Returns: dict with user_id, document_id, filename, file_type
        """
        parts = object_key.split('/')
        if len(parts) >= 4 and parts[0] == 'users':
            return {
                "user_id": parts[1],
                "file_type": parts[2],
                "document_id": parts[3],
                "filename": '/'.join(parts[4:]) if len(parts) > 4 else ""
            }
        return {}

    # ============ BACKWARD COMPATIBILITY METHODS ============

    async def upload_document(
            self,
            file_data: BinaryIO,
            filename: str,
            user_id: str,
            document_id: Optional[str] = None,
            content_type: str = "application/pdf",
            metadata: Optional[Dict] = None
    ) -> Dict[str, str]:
        """
        Backward compatibility method - now uses encryption by default.
        """
        return await self.upload_encrypted_document(
            file_data=file_data,
            filename=filename,
            user_id=user_id,
            document_id=document_id,
            content_type=content_type,
            metadata=metadata
        )

    def upload_file(self, local_path: Path, object_key: str):
        """
        Upload file from local path (synchronous).
        For backward compatibility with PDFProcessingService.
        """
        try:
            with open(local_path, 'rb') as f:
                file_data = f.read()

            import io
            file_obj = io.BytesIO(file_data)

            # Extract components from object key for metadata
            components = self.parse_object_key(object_key)

            # Upload with encryption
            result = self.upload_encrypted_image_sync(
                image_data=file_data,  # Works for any binary data
                filename=components.get("filename", Path(local_path).name),
                user_id=components.get("user_id", "unknown"),
                document_id=components.get("document_id", str(uuid.uuid4())),
                content_type="application/octet-stream",
                metadata={"source_path": str(local_path)}
            )

            return result["object_key"]

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to upload file: {str(e)}")
            raise

    def download_file(self, object_key: str, local_path: Path) -> Path:
        """
        Download file to local path (synchronous).
        For backward compatibility with PDFProcessingService.
        """
        return self.download_decrypted_document_sync(object_key, local_path)

    # ============ EXISTING METHODS (Updated) ============

    async def generate_presigned_url(
            self,
            object_key: str,
            expiry: int = 3600
    ) -> str:
        """Generate presigned URL for temporary access"""
        try:
            # Get metadata to determine if we need to decrypt first
            try:
                response = self.client.head_object(
                    Bucket=self.bucket,
                    Key=object_key
                )
                is_encrypted = response.get('Metadata', {}).get('encrypted') == 'true'
            except:
                sentry_sdk.capture_exception()
                is_encrypted = False

            if is_encrypted:
                # For encrypted files, we need to create a temporary decrypted version
                temp_path = await self.download_decrypted_document(object_key)

                # Upload decrypted temporary version
                temp_key = f"temp/{uuid.uuid4()}/{Path(object_key).name}"
                with open(temp_path, 'rb') as f:
                    self.client.upload_fileobj(
                        f,
                        self.bucket,
                        temp_key,
                        ExtraArgs={'ContentType': 'application/octet-stream'}
                    )

                # Generate URL for temp file
                url = self.client.generate_presigned_url(
                    'get_object',
                    Params={
                        'Bucket': self.bucket,
                        'Key': temp_key
                    },
                    ExpiresIn=expiry
                )

                # Schedule cleanup (simplified - in production use background task)
                import threading
                def cleanup():
                    time.sleep(expiry + 60)  # Wait for URL expiry plus buffer
                    try:
                        self.client.delete_object(Bucket=self.bucket, Key=temp_key)
                    except:
                        pass

                threading.Thread(target=cleanup, daemon=True).start()

                return url
            else:
                # Direct URL for non-encrypted files
                url = self.client.generate_presigned_url(
                    'get_object',
                    Params={
                        'Bucket': self.bucket,
                        'Key': object_key
                    },
                    ExpiresIn=expiry
                )
                return url

        except Exception as e:
            sentry_sdk.capture_exception(e)
            raise Exception(f"Failed to generate presigned URL: {str(e)}")

    async def download_to_temp(self, object_key: str) -> Path:
        """Download file from cloud to local temp for processing"""
        return await self.download_decrypted_document(object_key)

    async def move_to_processed(self, source_key: str, document_id: str, filename: str) -> str:
        """Move file from raw to processed directory"""
        # Parse source key to get user_id
        components = self.parse_object_key(source_key)
        user_id = components.get("user_id", "unknown")

        # Generate processed path
        processed_key = self._generate_user_aware_path(
            user_id=user_id,
            document_id=document_id,
            filename=filename,
            file_type="processed"
        )

        # Copy to new location
        copy_source = {'Bucket': self.bucket, 'Key': source_key}
        self.client.copy(copy_source, self.bucket, processed_key)

        logger.info(f"Moved {source_key} -> {processed_key}")
        return processed_key

    # ============ EXISTING METHODS (Unchanged) ============

    async def list_user_documents(self, user_id: str, sub_prefix: str = "") -> list:
        """List documents for a specific user"""
        try:
            # Build the base prefix for the user's documents
            base_prefix = f"users/{user_id}/documents/"

            # Append sub_prefix if provided
            if sub_prefix:
                full_prefix = f"{base_prefix}{sub_prefix}"
            else:
                full_prefix = base_prefix

            response = self.client.list_objects_v2(
                Bucket=self.bucket,
                Prefix=full_prefix
            )

            documents = []
            for obj in response.get('Contents', []):
                documents.append({
                    'key': obj['Key'],
                    'size': obj['Size'],
                    'last_modified': obj['LastModified'].isoformat(),
                    'url': await self.generate_presigned_url(obj['Key'])
                })

            return documents

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to list documents: {str(e)}")
            raise

    async def health_check(self) -> Dict[str, Any]:
        """Check storage business operations health"""
        try:
            # Test basic operations with encryption
            test_content = b"Health check content"
            test_filename = f"health_check_{uuid.uuid4()}.txt"

            # Test encrypted upload
            import io
            file_obj = io.BytesIO(test_content)
            upload_result = await self.upload_encrypted_document(
                file_data=file_obj,
                filename=test_filename,
                user_id="health_check",
                content_type='text/plain'
            )

            # Test download and decryption
            downloaded_path = await self.download_decrypted_document(
                upload_result["object_key"]
            )

            with open(downloaded_path, 'rb') as f:
                downloaded_content = f.read()

            # Cleanup
            self.client.delete_object(
                Bucket=self.bucket,
                Key=upload_result["object_key"]
            )
            downloaded_path.unlink(missing_ok=True)

            return {
                "healthy": True,
                "message": "Storage business operations healthy",
                "operations_tested": ["encrypted_upload", "decrypted_download", "delete"],
                "bucket": self.bucket,
                "encryption_working": downloaded_content == test_content
            }

        except Exception as e:
            sentry_sdk.capture_exception(e)
            return {
                "healthy": False,
                "message": f"Storage business operations failed: {str(e)}",
                "error": str(e)
            }