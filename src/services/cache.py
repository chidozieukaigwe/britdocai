# services/cache.py - Updated with base caching logic
import json
import logging
import pickle
import hashlib
import asyncio
from typing import Any, Optional, Dict, Union, List
from pathlib import Path

import pandas as pd
from tenacity import retry, stop_after_attempt, wait_exponential

from ocr_engine.config.infrastructure.registry import infrastructure_registry
from ocr_engine.utils.custom_json_encoder import CustomJSONEncoder

logger = logging.getLogger("services.cache")


class CacheService:
    """Redis business logic service with advanced caching capabilities"""

    # Class-level toggle to disable all caching
    _global_cache_disabled = False

    def __init__(self):
        # Get infrastructure from registry
        self.client = infrastructure_registry.get("redis_client")
        self.config = infrastructure_registry.get("redis_config")
        self.json_encoder = CustomJSONEncoder()

        if not self.client or not self.config:
            raise RuntimeError("Redis not initialized. Run bootstrap first.")

        self.key_prefix = self.config.get("key_prefix", "ocr_mvp:")
        self.default_ttl = self.config.get("default_ttl", 3600)

    @classmethod
    def disable_caching(cls):
        """Disable all caching globally (for development)"""
        cls._global_cache_disabled = True
        logger.info("Global caching disabled")

    @classmethod
    def enable_caching(cls):
        """Re-enable caching"""
        cls._global_cache_disabled = False
        logger.info("Global caching enabled")

    def _make_key(self, key: str) -> str:
        """Add prefix to cache key"""
        return f"{self.key_prefix}{key}"

    def _generate_namespace_key(self, namespace: str, identifier: str) -> str:
        """Generate Redis key with namespace"""
        return f"{self.key_prefix}cache:{namespace}:{identifier}"

    @staticmethod
    def _generate_hash(source: Union[str, Path, pd.DataFrame, bytes, Any]) -> str:
        """
        Generate SHA-256 hash of source content.
        Handles multiple source types.
        """
        hash_object = hashlib.sha256()

        if isinstance(source, (str, Path)):
            # Case 1: File Path or string
            source_path = Path(source) if isinstance(source, str) else source
            try:
                if source_path.is_file():
                    # Hash file contents
                    with open(source_path, 'rb') as f:
                        for chunk in iter(lambda: f.read(4096), b''):
                            hash_object.update(chunk)
                else:
                    # Hash the string itself
                    hash_object.update(str(source).encode('utf-8'))
            except (FileNotFoundError, IsADirectoryError, OSError) as e:
                logger.debug(f"Could not hash file {source}, hashing string instead: {e}")
                hash_object.update(str(source).encode('utf-8'))
        elif isinstance(source, pd.DataFrame):
            # Case 2: Pandas DataFrame
            try:
                # Hash DataFrame content
                for col in source.columns:
                    try:
                        hash_object.update(pd.util.hash_pandas_object(source[col]).values.tobytes())
                    except:
                        # Fallback for non-hashable columns
                        hash_object.update(str(source[col].values).encode('utf-8'))
            except Exception as e:
                logger.warning(f"Could not hash DataFrame properly: {e}")
                # Fallback: hash string representation
                hash_object.update(str(source).encode('utf-8'))
        elif isinstance(source, (bytes, bytearray)):
            # Case 3: Raw bytes
            hash_object.update(source)
        else:
            # Case 4: Other types - pickle and hash
            try:
                pickled = pickle.dumps(source)
                hash_object.update(pickled)
            except Exception as e:
                logger.warning(f"Could not pickle and hash object: {e}")
                # Final fallback
                hash_object.update(str(source).encode('utf-8'))

        return hash_object.hexdigest()

    # ============ BASIC CACHE OPERATIONS ============

    async def get(self, key: str) -> Optional[Any]:
        """Get value from cache"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping get for key: {key}")
            return None

        full_key = self._make_key(key)
        try:
            value = await self.client.get(full_key)
            if value is None:
                return None

            # Don't try to JSON decode bytes
            if isinstance(value, bytes):
                # Try to unpickle bytes (for compatibility with old cache)
                try:
                    return pickle.loads(value)
                except:
                    # Return raw bytes if not pickled
                    return value

            # Try to JSON decode (for everything we JSON encoded)
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                # Return raw value if not JSON
                return value

        except Exception as e:
            logger.error(f"Failed to get from cache for key {key}: {e}")
            return None

    async def set(
            self,
            key: str,
            value: Any,
            ttl: Optional[int] = None
    ) -> bool:
        """Set value in cache"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping set for key: {key}")
            return False

        full_key = self._make_key(key)

        # Handle different value types
        if isinstance(value, bytes):
            # Bytes go through as-is
            serialized_value = value
        elif isinstance(value, (dict, list, tuple, int, float, str, bool, type(None))):
            # JSON-serializable types
            try:
                serialized_value = self.json_encoder.encode(value)
            except TypeError as e:
                logger.warning(f"Failed to JSON encode value for key {key}: {e}")
                # Fallback: pickle
                try:
                    serialized_value = pickle.dumps(value)
                except Exception as pickle_error:
                    logger.error(f"Failed to pickle value for key {key}: {pickle_error}")
                    return False
        else:
            # Complex objects - pickle
            try:
                serialized_value = pickle.dumps(value)
            except Exception as e:
                logger.error(f"Failed to serialize value for key {key}: {e}")
                return False

        # Use ttl if provided (including 0), otherwise use default
        actual_ttl = ttl if ttl is not None else self.default_ttl

        try:
            result = await self.client.setex(
                full_key,
                actual_ttl,
                serialized_value
            )
            return bool(result)
        except Exception as e:
            logger.error(f"Failed to set cache for key {key}: {e}")
            return False

    async def delete(self, key: str) -> bool:
        """Delete value from cache"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping delete for key: {key}")
            return False

        full_key = self._make_key(key)
        try:
            result = await self.client.delete(full_key)
            return result > 0
        except Exception as e:
            logger.error(f"Failed to delete from cache for key {key}: {e}")
            return False

    # ============ NAMESPACE-BASED CACHING ============

    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=1, max=3)
    )
    async def get_from_namespace(
            self,
            namespace: str,
            source: Union[str, Path, pd.DataFrame, bytes, Any],
            ttl_days: int = 7
    ) -> Optional[Any]:
        """Get value from cache using namespace and source hashing"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping get from namespace: {namespace}")
            return None

        try:
            source_hash = self._generate_hash(source)
            cache_key = self._generate_namespace_key(namespace, source_hash)

            cached_data = await self.client.get(cache_key)

            if cached_data is None:
                return None

            # Try to unpickle (most namespace-based caches use pickle)
            try:
                return pickle.loads(cached_data)
            except:
                # Try JSON as fallback
                try:
                    return json.loads(cached_data)
                except:
                    # Return raw bytes
                    return cached_data

        except Exception as e:
            logger.error(f"Failed to get from namespace cache {namespace}: {e}")
            # Don't return None here - let the exception propagate for retry
            raise  # This is key for retry to work

    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=1, max=3)
    )
    async def set_in_namespace(
            self,
            namespace: str,
            source: Union[str, Path, pd.DataFrame, bytes, Any],
            data: Any,
            ttl_days: int = 7
    ) -> bool:
        """Set value in cache using namespace and source hashing"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping set in namespace: {namespace}")
            return False

        try:
            source_hash = self._generate_hash(source)
            cache_key = self._generate_namespace_key(namespace, source_hash)

            # Serialize data
            try:
                serialized_data = pickle.dumps(data)
            except Exception as e:
                logger.error(f"Failed to pickle data for namespace {namespace}: {e}")
                return False

            ttl_seconds = ttl_days * 24 * 60 * 60

            result = await self.client.setex(cache_key, ttl_seconds, serialized_data)
            return bool(result)

        except Exception as e:
            logger.error(f"Failed to set in namespace cache {namespace}: {e}")
            return False

    async def delete_from_namespace(
            self,
            namespace: str,
            source: Union[str, Path, pd.DataFrame, bytes, Any]
    ) -> bool:
        """Delete value from namespace cache"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping delete from namespace: {namespace}")
            return False

        try:
            source_hash = self._generate_hash(source)
            cache_key = self._generate_namespace_key(namespace, source_hash)

            deleted = await self.client.delete(cache_key)
            return deleted > 0

        except Exception as e:
            logger.error(f"Failed to delete from namespace cache {namespace}: {e}")
            return False

    async def clear_namespace(self, namespace: str) -> int:
        """Clear all cache entries for a namespace"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping clear namespace: {namespace}")
            return 0

        try:
            pattern = self._generate_namespace_key(namespace, "*")
            keys_deleted = 0

            # Use SCAN to find all matching keys
            cursor = 0
            while True:
                cursor, keys = await self.client.scan(cursor, match=pattern, count=100)
                if keys:
                    await self.client.delete(*keys)
                    keys_deleted += len(keys)

                if cursor == 0:
                    break

            logger.info(f"Cleared {keys_deleted} entries from namespace '{namespace}'")
            return keys_deleted

        except Exception as e:
            logger.error(f"Failed to clear namespace cache {namespace}: {e}")
            return 0

    async def get_namespace_stats(self, namespace: str) -> Dict[str, Any]:
        """Get statistics for a namespace"""
        if self._global_cache_disabled:
            return {"status": "disabled", "namespace": namespace}

        try:
            pattern = self._generate_namespace_key(namespace, "*")
            entry_count = 0
            total_size = 0

            # Use SCAN to count entries
            cursor = 0
            while True:
                cursor, keys = await self.client.scan(cursor, match=pattern, count=100)
                entry_count += len(keys)

                # Calculate approximate size
                for key in keys:
                    try:
                        value = await self.client.get(key)
                        if value:
                            total_size += len(value)
                    except:
                        pass

                if cursor == 0:
                    break

            return {
                "status": "active",
                "namespace": namespace,
                "entry_count": entry_count,
                "approximate_size_bytes": total_size,
            }

        except Exception as e:
            logger.error(f"Failed to get namespace stats for {namespace}: {e}")
            return {"status": "error", "namespace": namespace, "error": str(e)}

    # ============ SPECIFIC CACHE TYPES ============

    async def cache_images(
            self,
            pdf_path: str,
            image_paths: List[str],
            ttl_days: int = 7
    ) -> bool:
        """Cache PDF images"""
        return await self.set_in_namespace(
            namespace="pdf_images",
            source=pdf_path,
            data=image_paths,
            ttl_days=ttl_days
        )

    async def get_cached_images(
            self,
            pdf_path: str
    ) -> Optional[List[str]]:
        """Get cached PDF images"""
        return await self.get_from_namespace(
            namespace="pdf_images",
            source=pdf_path
        )

    async def delete_cached_images(
            self,
            pdf_path: str
    ) -> bool:
        """Delete cached PDF images"""
        return await self.delete_from_namespace(
            namespace="pdf_images",
            source=pdf_path
        )

    # ============ UTILITY METHODS ============

    async def increment(self, key: str, amount: int = 1) -> int:
        """Increment counter"""
        if self._global_cache_disabled:
            logger.debug(f"Caching disabled, skipping increment for key: {key}")
            return 0

        full_key = self._make_key(key)
        try:
            return await self.client.incrby(full_key, amount)
        except Exception as e:
            logger.error(f"Failed to increment counter for key {key}: {e}")
            return 0

    async def exists(self, key: str) -> bool:
        """Check if key exists in cache"""
        if self._global_cache_disabled:
            return False

        full_key = self._make_key(key)
        try:
            return await self.client.exists(full_key) > 0
        except Exception as e:
            logger.error(f"Failed to check existence for key {key}: {e}")
            return False

    async def get_ttl(self, key: str) -> Optional[int]:
        """Get remaining TTL for a key in seconds"""
        if self._global_cache_disabled:
            return None

        full_key = self._make_key(key)
        try:
            ttl = await self.client.ttl(full_key)
            return ttl if ttl > 0 else None
        except Exception as e:
            logger.error(f"Failed to get TTL for key {key}: {e}")
            return None

    # ============ HEALTH CHECK ============

    # In services/cache.py, update the health_check method:
    async def health_check(self) -> Dict[str, Any]:
        """Check cache business operations health"""
        try:
            # Test basic operations
            test_key = "health_check"
            test_value = {"test": "data", "timestamp": "now"}

            # Test set
            try:
                set_result = await self.set(test_key, test_value, ttl=10)
            except Exception as e:
                logger.error(f"Health check set failed: {e}")
                raise

            # Test get
            try:
                retrieved = await self.get(test_key)
            except Exception as e:
                logger.error(f"Health check get failed: {e}")
                raise

            # Test namespace operations
            try:
                namespace_test = await self.cache_images(
                    pdf_path="test.pdf",
                    image_paths=["image1.jpg", "image2.jpg"],
                    ttl_days=1
                )
            except Exception as e:
                logger.error(f"Health check namespace set failed: {e}")
                raise

            # Test get from namespace
            try:
                cached_images = await self.get_cached_images("test.pdf")
            except Exception as e:
                logger.error(f"Health check namespace get failed: {e}")
                raise

            # Cleanup
            try:
                await self.delete(test_key)
            except:
                pass  # Don't fail health check on cleanup

            try:
                await self.delete_cached_images("test.pdf")
            except:
                pass  # Don't fail health check on cleanup

            return {
                "healthy": True,
                "message": "Cache business operations healthy",
                "operations_tested": ["set", "get", "delete", "namespace_set", "namespace_get"],
                "basic_cache_working": set_result and (retrieved == test_value),
                "namespace_cache_working": namespace_test and (cached_images is not None),
                "global_cache_enabled": not self._global_cache_disabled
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"Cache business operations failed: {str(e)}",
                "error": str(e),
                "global_cache_enabled": not self._global_cache_disabled
            }