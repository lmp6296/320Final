import re


def numbered(texts: list[str]) -> str:
    return "\n".join(f"{i}. {t}" for i, t in enumerate(texts, start=1))


def parse_numbered(user: str) -> list[tuple[int, str]]:
    """Inverse of numbered(); used by the mock LLMs."""
    out = []
    for line in user.splitlines():
        m = re.match(r"^\s*(\d+)\.\s+(.*)$", line)
        if m:
            out.append((int(m.group(1)), m.group(2)))
    return out
