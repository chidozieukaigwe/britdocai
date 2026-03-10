# infrastructure/cloud_paths.py
"""
Cloud-agnostic path management service
"""
import os
from pathlib import Path
from typing import Optional, Union
from urllib.parse import urlparse

from ocr_engine.config.factory import CloudProvider, get_config
from ocr_engine.config.infrastructure.registry import infrastructure_registry


class CloudPathService:
    """
    Manages cloud storage paths with local fallback
    Abstracts away cloud provider specifics
    """

    def __init__(self, config=None):
        self.config = config or get_config()
        self.storage_config = self.config.storage
        self.bucket = self.storage_config.bucket_name
        self.base_path = self.storage_config.base_path

        # Template paths for different file types
        # @todo find out how this would work
        self.path_templates = {
            "raw_documents": "documents/raw/{uuid}/{filename}",
            "processed_documents": "documents/processed/{document_id}/{filename}",
            "temp_files": "temp/{uuid}/{filename}",
            "models": "models/{model_name}/{version}/{filename}",
            "training_data": "training/{dataset_name}/{filename}",
            "ocr_results": "ocr/results/{document_id}/{filename}",
            "exports": "exports/{user_id}/{timestamp}/{filename}",
        }

    def generate_path(self, path_type: str, **kwargs) -> str:
        """
        Generate cloud storage path based on template
        """
        if path_type not in self.path_templates:
            raise ValueError(
                f"Unknown path type: {path_type}. Available: {list(self.path_templates.keys())}"
            )

        template = self.path_templates[path_type]

        # Add default kwargs
        kwargs.setdefault("uuid", os.urandom(16).hex())
        kwargs.setdefault("timestamp", "latest")

        try:
            return template.format(**kwargs)
        except KeyError as e:
            raise ValueError(f"Missing required parameter for {path_type} path: {e}")

    def generate_s3_uri(self, path_type: str, **kwargs) -> str:
        """
        Generate full S3 URI (s3://bucket/path)
        """
        path = self.generate_path(path_type, **kwargs)
        # Include base_path if it exists
        full_path = path
        if self.base_path:
            full_path = f"{self.base_path}/{path}"
        return f"s3://{self.bucket}/{full_path}"

    def generate_presigned_url(self, object_key: str, expiry: int = 3600) -> str:
        """
        Generate presigned URL for temporary access
        Note: This requires storage client from infrastructure registry
        """
        storage_client = infrastructure_registry.get("storage_client")

        if not storage_client:
            raise RuntimeError("Storage client not initialized")

        return storage_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": object_key},
            ExpiresIn=expiry,
        )

    def parse_s3_uri(self, s3_uri: str) -> tuple[str, str]:
        """
        Parse S3 URI into bucket and key
        s3://bucket-name/path/to/file -> ('bucket-name', 'path/to/file')
        """
        parsed = urlparse(s3_uri)
        if parsed.scheme != "s3":
            raise ValueError(f"Not an S3 URI: {s3_uri}")

        bucket = parsed.netloc
        key = parsed.path.lstrip("/")
        return bucket, key

    def get_local_cache_path(self, cloud_path: str) -> Path:
        """
        Get local filesystem path for caching cloud objects
        Useful for temporary processing
        """
        # Use /tmp for Docker compatibility
        cache_root = Path("/tmp/ocr_cache")
        cache_root.mkdir(parents=True, exist_ok=True)

        # Create deterministic local path
        import hashlib

        path_hash = hashlib.md5(cloud_path.encode()).hexdigest()
        return cache_root / path_hash

    def is_cloud_path(self, path: str) -> bool:
        """Check if path is a cloud URI"""
        if path is None:
            return False
        parsed = urlparse(str(path))
        return parsed.scheme in ["s3", "gs", "az", "minio"]

    def get_path_for_environment(self, path_type: str, **kwargs) -> str:
        """
        Get appropriate path based on environment
        - Development: local paths
        - Production: cloud paths
        """
        if (
            self.config.environment == "development"
            and self.storage_config.provider == CloudProvider.LOCAL
        ):
            # Use local paths in development
            local_base = Path("/app/data")
            local_path = local_base / self.generate_path(path_type, **kwargs)
            local_path.parent.mkdir(parents=True, exist_ok=True)
            return str(local_path)
        else:
            # Use cloud paths
            return self.generate_s3_uri(path_type, **kwargs)
