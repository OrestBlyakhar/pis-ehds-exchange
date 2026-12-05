"""PIS-38. Після входу роль обирає екрани. Номер групи, Figma і дату захисту не ставлю."""

SCREENS = {
    "PAT": ("consent", "audit"),
    "DOC": ("doctor",),
    "RES": ("research",),
    "DG": ("audit",),
}


def screens_for(role):
    return list(SCREENS.get(role, ()))
