"""Possible duplicate clients and conflicts of interest, found by comparing names.

A match is only a prompt to check. It never blocks saving, and it never decides that
two records are the same person. For a colleague's record it tells only who handles it.
"""

import re
import unicodedata

from sqlalchemy.orm import Session

import models

# Stored when the opposing party's name is unknown, because the column needs a value.
NO_NAME = "Not provided"
# Parts of a surname. "Dela Cruz" alone is one surname, not a full name.
PARTICLES = {"de", "del", "dela", "delos", "delas", "san", "santa", "sta", "sto"}


def name_words(name: str | None) -> frozenset[str]:
    """Words to compare: no accents, case, order, punctuation or initials."""
    plain = unicodedata.normalize("NFKD", name or "")
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter)).casefold()
    plain = re.sub(r"['’`]", "", plain)
    plain = re.sub(r"\bde\s+(la|los|las)\b", r"de\1", plain)
    words = re.findall(r"\w+", plain)
    return frozenset([word for word in words if len(word) > 1] or words)


def names_match(first: frozenset[str], second: frozenset[str]) -> bool:
    """Same words, or one name written with fewer words (at least a first name and a surname)."""
    if not first or not second:
        return False
    shorter, longer = sorted((first, second), key=len)
    return first == second or (len(shorter - PARTICLES) > 1 and shorter < longer)


def split_names(text: str | None) -> list[str]:
    """Several opposing parties are written in one field, separated by semicolons."""
    return [name.strip() for name in re.split(r"[;\n]", text or "") if name.strip()]


def client_handlers(db: Session, client_id: int, created_by: int | None) -> set[int]:
    cases = db.query(models.IntakeRecord.interviewer_id).join(
        models.Case, models.Case.intake_id == models.IntakeRecord.intake_id
    )
    shared = cases.join(models.CaseClient, models.CaseClient.case_id == models.Case.case_id)
    handlers = {
        row[0]
        for row in [
            *cases.filter(models.Case.client_id == client_id),
            *shared.filter(models.CaseClient.client_id == client_id),
        ]
        if row[0] is not None
    }
    return handlers or ({created_by} if created_by is not None else set())


def find_name_matches(
    db: Session,
    user_id: int,
    *,
    new_client: str = "",
    clients: list[models.Client] | None = None,
    opposing_party: str = "",
) -> list[dict]:
    """Compare across the whole office, because a conflict usually involves a colleague's record."""
    found: list[tuple[str, str, set[int]]] = []
    client_names = [new_client.strip()] if new_client.strip() else []
    client_names += [client.name for client in clients or []]
    opposing_names = split_names(opposing_party)

    if new_client.strip() or opposing_names:
        known_clients = [
            (client_id, name_words(name), created_by)
            for client_id, name, created_by in db.query(
                models.Client.client_id, models.Client.name, models.Client.created_by_user_id
            ).filter(models.Client.deleted_at.is_(None))
        ]
        looked_up = [("duplicate_client", new_client.strip())] if new_client.strip() else []
        looked_up += [("opposing_is_client", name) for name in opposing_names]
        for kind, name in looked_up:
            words = name_words(name)
            matches = [item for item in known_clients if names_match(words, item[1])]
            if matches:
                handlers = set().union(*(client_handlers(db, item[0], item[2]) for item in matches))
                found.append((kind, name, handlers))

    if client_names:
        known_opponents = [
            (name_words(single), handler)
            for name, handler in db.query(models.AdverseParty.name, models.IntakeRecord.interviewer_id)
            .join(models.IntakeRecord, models.AdverseParty.intake_id == models.IntakeRecord.intake_id)
            .filter(models.AdverseParty.name != NO_NAME)
            for single in split_names(name)
        ]
        for name in client_names:
            words = name_words(name)
            handlers = [handler for known, handler in known_opponents if names_match(words, known)]
            if handlers:
                found.append(("client_is_opposing", name, {item for item in handlers if item is not None}))

    people = {
        person.user_id: person.full_name or person.email or person.username
        for person in db.query(models.User).filter(
            models.User.user_id.in_(set().union(*(handlers for _, _, handlers in found))),
            models.User.is_active.is_(True),
            models.User.approval_status == "approved",
        )
    } if found else {}
    return [
        {
            "kind": kind,
            # The name as typed: a colleague's own spelling stays in their record.
            "name": name,
            "yours": user_id in handlers,
            "handled_by": sorted(people[item] for item in handlers if item in people and item != user_id),
        }
        for kind, name, handlers in found
    ]
