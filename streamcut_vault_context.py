"""Read-only, opt-in editorial context loader. No network or writes."""
from pathlib import Path

CREATORS = ("IShowSpeed", "Kai Cenat", "CaseOh", "Jynxzi", "Fanum", "xQc")
STYLES = ("Physical challenges", "Character comedy", "Game stakes",
          "Comic reversal", "Dialogue and reactions", "Group exchanges",
          "Sincere moments")

def load_context(vault, creator=None, style=None, budget=12000):
    """Return bounded named notes and diagnostics; never infer permissions."""
    root = (Path(vault) / "Projects" / "StreamCut").resolve()
    budget = max(0, min(int(budget), 24000))
    paths = ["Editorial Rules.md"]
    if creator in CREATORS:
        paths.append("Creators/" + creator + ".md")
    if style in STYLES:
        paths.append("Styles/" + style + ".md")
    notes, missing = [], []
    for name in paths:
        path = root / name
        try:
            resolved = path.resolve()
            if not resolved.is_relative_to(root):
                raise ValueError("Outside project")
            with resolved.open("r", encoding="utf-8") as handle:
                content = handle.read(budget + 1)
            if len(content) > budget:
                missing.append(name + ": exceeds remaining budget")
                continue
            notes.append({"name": name, "text": content})
            budget -= len(content)
        except (OSError, UnicodeError, ValueError):
            missing.append(name)
    return {"notes": notes, "missing": missing,
            "creator": creator if creator in CREATORS else None,
            "style": style if style in STYLES else None}
