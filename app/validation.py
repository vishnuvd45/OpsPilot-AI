"""Input validation utilities for OpsPilot AI.

Validates report content, file uploads, and API inputs before processing.
All validation functions raise ValueError with descriptive messages.
"""

import re
from pathlib import Path

ALLOWED_EXTENSIONS = {".txt", ".log", ".json"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_BATCH_SIZE = 20
MAX_TEXT_LENGTH = 500_000  # 500 KB of text
MIN_REPORT_LENGTH = 20  # Minimum meaningful report


def validate_file_extension(filename: str) -> str:
    """Validate and return the file extension.

    Args:
        filename: The uploaded filename.

    Returns:
        The lowercase extension including the dot.

    Raises:
        ValueError: If the extension is not allowed.
    """
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type: '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
        )
    return ext


def validate_report_content(content: str, source: str = "report") -> str:
    """Validate report text content.

    Args:
        content: The report text to validate.
        source: Description of the content source for error messages.

    Returns:
        The stripped content.

    Raises:
        ValueError: If content is empty, too short, or too long.
    """
    stripped = content.strip()
    if not stripped:
        raise ValueError(f"Empty {source} content.")
    if len(stripped) < MIN_REPORT_LENGTH:
        raise ValueError(
            f"{source} too short ({len(stripped)} chars). "
            f"Minimum: {MIN_REPORT_LENGTH} chars."
        )
    if len(stripped) > MAX_TEXT_LENGTH:
        raise ValueError(
            f"{source} too large ({len(stripped)} chars). "
            f"Maximum: {MAX_TEXT_LENGTH} chars."
        )
    return stripped


def validate_upload_size(size: int) -> None:
    """Validate uploaded file size.

    Args:
        size: File size in bytes.

    Raises:
        ValueError: If the file exceeds the size limit.
    """
    if size > MAX_UPLOAD_SIZE:
        raise ValueError(
            f"File too large ({size:,} bytes). Maximum: {MAX_UPLOAD_SIZE:,} bytes."
        )


def validate_batch_size(count: int) -> None:
    """Validate the number of files in a batch upload.

    Args:
        count: Number of files.

    Raises:
        ValueError: If the count exceeds the batch limit.
    """
    if count == 0:
        raise ValueError("No files provided for batch investigation.")
    if count > MAX_BATCH_SIZE:
        raise ValueError(
            f"Too many files ({count}). Maximum batch size: {MAX_BATCH_SIZE}."
        )


def validate_investigation_id(inv_id: str) -> str:
    """Validate an investigation ID format.

    Args:
        inv_id: The investigation ID string.

    Returns:
        The validated ID.

    Raises:
        ValueError: If the ID format is invalid.
    """
    if not inv_id or not inv_id.strip():
        raise ValueError("Investigation ID cannot be empty.")
    # IDs are typically INV-{uuid4} or similar
    if len(inv_id) > 100:
        raise ValueError("Investigation ID too long (max 100 chars).")
    return inv_id.strip()


def validate_pagination(offset: int, limit: int) -> tuple[int, int]:
    """Validate pagination parameters.

    Args:
        offset: Starting index.
        limit: Number of items per page.

    Returns:
        Tuple of validated (offset, limit).

    Raises:
        ValueError: If parameters are out of range.
    """
    if offset < 0:
        raise ValueError("Offset must be >= 0.")
    if limit < 1:
        raise ValueError("Limit must be >= 1.")
    if limit > 500:
        raise ValueError("Limit must be <= 500.")
    return offset, limit
