# In virus_scanner.py
import asyncio
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class FileVirusScanner:
    """Production-grade virus scanner for uploaded files with lazy initialization"""

    def __init__(self, scanner_path: str = "/usr/bin/clamscan"):
        self.scanner_path = scanner_path
        self._is_available: Optional[bool] = None  # None = not checked yet
        self._initialized = False

        # Check for alternative scanner path immediately (sync)
        # If CLAMD is provided in environment, prefer clamdscan (uses the daemon)
        try:
            import os

            clamd_host = os.environ.get("CLAMD_HOST")
            if clamd_host:
                clamdscan_path = shutil.which("clamdscan")
                if clamdscan_path:
                    logger.info(
                        f"CLAMD_HOST set; preferring clamdscan at {clamdscan_path}"
                    )
                    self.scanner_path = clamdscan_path
        except Exception:
            pass

        if not Path(self.scanner_path).exists():
            alternative_path = shutil.which("clamscan")
            if alternative_path:
                logger.info(f"Using alternative scanner path: {alternative_path}")
                self.scanner_path = alternative_path

    async def _ensure_initialized(self):
        """Ensure scanner is initialized (lazy initialization)"""
        if not self._initialized:
            await self._initialize()

    async def _initialize(self):
        """Initialize the scanner (async)"""
        try:
            self._is_available = await self._check_scanner_availability()
            self._initialized = True

            if self._is_available:
                logger.info(
                    f"Virus scanner initialized and available at {self.scanner_path}"
                )
            else:
                logger.warning(f"Virus scanner not available at {self.scanner_path}")

        except Exception as e:
            logger.error(f"Failed to initialize virus scanner: {e}")
            self._is_available = False
            self._initialized = True

    @property
    async def is_available(self) -> bool:
        """Async property to check if scanner is available"""
        if not self._initialized:
            await self._ensure_initialized()
        return self._is_available or False

    async def _check_scanner_availability(self) -> bool:
        """Check if virus scanner executable exists and works"""
        try:
            # First check if file exists
            if not Path(self.scanner_path).exists():
                logger.debug(f"Scanner path does not exist: {self.scanner_path}")
                return False

            # Check if it's executable
            import os

            if not os.access(self.scanner_path, os.X_OK):
                logger.debug(f"Scanner path not executable: {self.scanner_path}")
                return False

            # Test with --version (async)
            proc = await asyncio.create_subprocess_exec(
                self.scanner_path,
                "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5)

            if proc.returncode == 0:
                version = stdout.decode().strip() if stdout else "unknown"
                logger.info(f"Virus scanner available: {version}")
                return True
            else:
                error = (
                    stderr.decode().strip()
                    if stderr
                    else f"exit code {proc.returncode}"
                )
                logger.warning(f"Scanner check failed: {error}")
                return False

        except FileNotFoundError:
            logger.warning(f"Scanner not found: {self.scanner_path}")
            return False
        except asyncio.TimeoutError:
            logger.warning("Scanner check timeout")
            return False
        except Exception as e:
            logger.warning(f"Scanner check error: {e}")
            return False

    async def scan_file(self, file_path: Path) -> Dict:
        """Scan a file for viruses with proper initialization"""
        # Ensure scanner is initialized
        await self._ensure_initialized()

        # Validate input
        if not file_path or not file_path.exists():
            logger.error(f"File does not exist: {file_path}")
            return {
                "scanned": False,
                "infected": False,
                "reason": "file_not_found",
                "scanner": "clamav",
            }

        if not self._is_available:
            logger.warning("Virus scanner not available, skipping scan")
            return {
                "scanned": False,
                "infected": False,
                "reason": "scanner_unavailable",
                "scanner": "clamav",
            }

        try:
            logger.info(f"Scanning file for viruses: {file_path}")

            # Build command
            cmd = [self.scanner_path, "--stdout", "--no-summary", str(file_path)]

            # Execute scan
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)

            # Parse results
            if proc.returncode == 0:
                # Clean file
                return {
                    "scanned": True,
                    "infected": False,
                    "message": "Clean",
                    "scanner": "clamav",
                    "details": stdout.decode().strip() if stdout else "",
                    "file_path": str(file_path),
                }
            elif proc.returncode == 1:
                # Infected file
                scan_output = stdout.decode().strip() if stdout else ""
                logger.warning(f"Virus detected in {file_path}: {scan_output}")
                return {
                    "scanned": True,
                    "infected": True,
                    "message": scan_output,
                    "scanner": "clamav",
                    "details": "Malicious content detected",
                    "file_path": str(file_path),
                }
            else:
                # Scan failed (but not necessarily infected)
                scan_error = (
                    stderr.decode().strip()
                    if stderr
                    else f"Exit code {proc.returncode}"
                )
                logger.error(f"Virus scan failed: {scan_error}")
                return {
                    "scanned": False,
                    "infected": False,
                    "reason": f"scan_failed: {scan_error}",
                    "scanner": "clamav",
                    "file_path": str(file_path),
                }

        except FileNotFoundError:
            logger.error(f"Virus scanner not found at {self.scanner_path}")
            return {
                "scanned": False,
                "infected": False,
                "reason": "scanner_not_found",
                "scanner": "clamav",
                "file_path": str(file_path),
            }
        except asyncio.TimeoutError:
            logger.error(f"Virus scan timeout for {file_path}")
            return {
                "scanned": False,
                "infected": False,
                "reason": "timeout",
                "scanner": "clamav",
                "file_path": str(file_path),
            }
        except Exception as e:
            logger.error(f"Virus scan error: {e}")
            return {
                "scanned": False,
                "infected": False,
                "reason": str(e),
                "scanner": "clamav",
                "file_path": str(file_path),
            }
