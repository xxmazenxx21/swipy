def normalize_name(name: str) -> str:
    """Trim, and collapse repeated inner whitespace to one space."""
    return " ".join(name.split())
