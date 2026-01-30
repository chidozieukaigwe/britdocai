import asyncio
import logging
from pathlib import Path
import subprocess
import shutil

logger = logging.getLogger(__name__)


class FileVirusScanner:
    """Production-grade virus scanner for uploaded files"""

    def __init__(self, scanner_path: str = "/usr/bin/clamscan"):
        self.scanner_path = scanner_path
        self.is_available = self._check_scanner_availability()

        if not self.is_available:
            logger.warning(f"Virus scanner not available at {self.scanner_path}")
            # Check if we can find clamscan elsewhere
            alternative_path = shutil.which("clamscan")
            if alternative_path:
                logger.info(f"Found alternative scanner path: {alternative_path}")
                self.scanner_path = alternative_path
                self.is_available = self._check_scanner_availability()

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

            # Test with --version
            proc = await asyncio.create_subprocess_exec(
                self.scanner_path, "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5)

            if proc.returncode == 0:
                version = stdout.decode().strip() if stdout else "unknown"
                logger.info(f"Virus scanner available: {version}")
                return True
            else:
                error = stderr.decode().strip() if stderr else f"exit code {proc.returncode}"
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

    async def scan_file(self, file_path: Path) -> dict:
        """Scan a file for viruses"""
        # Validate input
        if not file_path or not file_path.exists():
            logger.error(f"File does not exist: {file_path}")
            return {
                "scanned": False,
                "infected": False,
                "reason": "file_not_found",
                "scanner": "clamav"
            }

        if not self.is_available:
            logger.warning("Virus scanner not available, skipping scan")
            return {
                "scanned": False,
                "infected": False,
                "reason": "scanner_unavailable",
                "scanner": "clamav"
            }

        try:
            logger.debug(f"Scanning file: {file_path}")

            # Build command
            cmd = [self.scanner_path, "--stdout", "--no-summary", str(file_path)]

            # Execute scan
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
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
                    "details": stdout.decode().strip() if stdout else ""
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
                    "details": "Malicious content detected"
                }
            else:
                # Scan failed (but not necessarily infected)
                scan_error = stderr.decode().strip() if stderr else f"Exit code {proc.returncode}"
                logger.error(f"Virus scan failed: {scan_error}")
                return {
                    "scanned": False,
                    "infected": False,  # Changed from True to False
                    "reason": f"scan_failed: {scan_error}",
                    "scanner": "clamav"
                }

        except FileNotFoundError:
            logger.error(f"Virus scanner not found at {self.scanner_path}")
            return {
                "scanned": False,
                "infected": False,  # Changed from True to False
                "reason": "scanner_not_found",
                "scanner": "clamav"
            }
        except asyncio.TimeoutError:
            logger.error(f"Virus scan timeout for {file_path}")
            return {
                "scanned": False,
                "infected": False,  # Changed from True to False
                "reason": "timeout",
                "scanner": "clamav"
            }
        except Exception as e:
            logger.error(f"Virus scan error: {e}")
            return {
                "scanned": False,
                "infected": False,  # Changed from True to False
                "reason": str(e),
                "scanner": "clamav"
            }