#!/usr/bin/env python3
"""
Adjust package versions for Python version compatibility.
"""
import re
import sys
from typing import Dict, Tuple, List
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Version adjustments for different Python versions
VERSION_ADJUSTMENTS: Dict[str, Dict[str, Tuple[str, str]]] = {
    "3.9": {
        "numpy": ("numpy>=1.24.0,<1.27.0", "numpy==1.26.4"),
        "pandas": ("pandas>=2.0.0,<2.2.0", "pandas==2.1.4"),
        "opencv-python": ("opencv-python>=4.9.0,<4.10.0", "opencv-python==4.9.0.80"),
        "spacy": ("spacy>=3.7.2,<3.8.0", "spacy==3.7.2"),
    },
    "3.10": {
        "numpy": ("numpy>=1.24.0,<1.27.0", "numpy==1.26.4"),
        "pandas": ("pandas>=2.0.0,<2.2.0", "pandas==2.1.4"),
        "opencv-python": ("opencv-python>=4.9.0,<4.10.0", "opencv-python==4.9.0.80"),
        "spacy": ("spacy>=3.7.2,<3.8.0", "spacy==3.7.2"),
    },
    "3.11": {
        "numpy": ("numpy>=1.24.0,<1.27.0", "numpy==1.26.4"),
        "pandas": ("pandas>=2.0.0,<2.2.0", "pandas==2.1.4"),
        "opencv-python": ("opencv-python>=4.9.0,<4.10.0", "opencv-python==4.9.0.80"),
        "spacy": ("spacy>=3.7.2,<3.8.0", "spacy==3.7.2"),
    },
    "3.12": {
        "numpy": ("numpy>=1.26.0,<1.27.0", "numpy==1.26.4"),
        "pandas": ("pandas>=2.1.0,<2.2.0", "pandas==2.1.4"),
        "opencv-python": ("opencv-python>=4.9.0,<4.10.0", "opencv-python==4.9.0.80"),
        "spacy": ("spacy>=3.7.2,<3.8.0", "spacy==3.7.2"),
    }
}


def parse_package_spec(line: str) -> Tuple[str, str, str]:
    """Parse package name, version spec, and comment from a line."""
    line = line.strip()
    if not line or line.startswith('#'):
        return "", "", line

    # Split comment from package spec
    if '#' in line:
        spec, comment = line.split('#', 1)
        spec = spec.strip()
        comment = '#' + comment.strip()
    else:
        spec = line
        comment = ""

    # Extract package name and version
    match = re.match(r'^([a-zA-Z0-9_\-\[\]]+)([<>=!~].*)?$', spec)
    if match:
        package = match.group(1).strip()
        version = match.group(2).strip() if match.group(2) else ""
        return package, version, comment

    return spec, "", comment


def adjust_line_for_python_version(line: str, python_version: str) -> str:
    """Adjust a single requirements line for Python version."""
    package, version_spec, comment = parse_package_spec(line)

    if not package:
        return line

    # Check if this package needs adjustment for this Python version
    if python_version in VERSION_ADJUSTMENTS and package in VERSION_ADJUSTMENTS[python_version]:
        range_spec, exact_spec = VERSION_ADJUSTMENTS[python_version][package]

        # Use exact spec for Python 3.8, range spec for others
        if python_version == "3.8":
            new_spec = exact_spec
        else:
            new_spec = range_spec

        logger.info(f"Adjusted {package}{version_spec} -> {new_spec} for Python {python_version}")

        # Preserve extras (e.g., uvicorn[standard])
        if '[' in package:
            base_package = package.split('[')[0]
            extras = '[' + package.split('[')[1]
            return f"{base_package}{extras}{new_spec.split(package)[-1]} {comment}".strip()
        else:
            return f"{new_spec} {comment}".strip()

    return line


def adjust_requirements_file(input_file: str, output_file: str, python_version: str):
    """Adjust an entire requirements file for Python version compatibility."""
    with open(input_file, 'r') as f:
        lines = f.readlines()

    adjusted_lines = []

    for line in lines:
        adjusted_line = adjust_line_for_python_version(line, python_version)
        adjusted_lines.append(adjusted_line)

    with open(output_file, 'w') as f:
        f.write('\n'.join(adjusted_lines))

    logger.info(f"Adjusted {input_file} for Python {python_version} -> {output_file}")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(f"Usage: {sys.argv[0]} <input_file> <output_file> <python_version>")
        print(f"Example: {sys.argv[0]} requirements.txt requirements-adjusted.txt 3.8")
        sys.exit(1)

    input_file = sys.argv[1]
    output_file = sys.argv[2]
    python_version = sys.argv[3]

    adjust_requirements_file(input_file, output_file, python_version)