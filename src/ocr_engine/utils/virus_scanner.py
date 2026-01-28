from pathlib import Path
import subprocess
import logging
logger = logging.getLogger(__name__)

class FileVirusScanner:
    """Production-grade virus scanner for uploaded files"""

    def __init__(self, scanner_path: str = "/usr/bin/clamscan"):
        self.scanner_path = scanner_path
        self.is_available = self._check_scanner_availability()

    def _check_scanner_availability(self) -> bool:
        try:
            result = subprocess.run(
                [self.scanner_path, "--version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0
        except (subprocess.SubprocessError, FileNotFoundError):
            logger.warning("Virus scanner not available")
            return False

    async def scan_file(self, file_path: Path) -> dict:
        if not self.is_available:
            logger.warning("Virus scanner not available, skipping scan")
            return {"scanned": False, "infected": False, "reason": "scanner_unavailable"}

        try:
            proc = await asyncio.create_subprocess_exec(
                self.scanner_path,
                "--stdout",
                "--no-summary",
                str(file_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)

            if proc.returncode == 0:
                return {"scanned": True, "infected": False, "message": "Clean"}
            elif proc.returncode == 1:
                scan_output = stdout.decode() if stdout else ""
                logger.error(f"Virus detected in {file_path}: {scan_output}")
                return {
                    "scanned": True,
                    "infected": True,
                    "message": scan_output,
                    "details": "Malicious content detected"
                }
            else:
                logger.error(f"Virus scan failed: {stderr.decode() if stderr else 'Unknown error'}")
                return {"scanned": False, "infected": True, "reason": "scan_failed"}

        except asyncio.TimeoutError:
            logger.error(f"Virus scan timeout for {file_path}")
            return {"scanned": False, "infected": True, "reason": "timeout"}
        except Exception as e:
            logger.error(f"Virus scan error: {e}")
            return {"scanned": False, "infected": True, "reason": str(e)}