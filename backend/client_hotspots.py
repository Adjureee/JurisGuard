"""Offline, conservative matching of client addresses to local barangay references."""
import re
import unicodedata


def normalize(value):
    return re.sub(r'[^a-z0-9]+', ' ', unicodedata.normalize('NFKD', value or '').encode('ascii', 'ignore').decode().lower()).strip()


def address_barangay(address, references):
    text = ' ' + normalize(address) + ' '
    # Require the city explicitly: identical barangay names exist elsewhere.
    if ' panabo ' not in text:
        return 'Unspecified'
    matched_by_norm = {}
    for name in references:
        norm = normalize(name)
        if norm and ' ' + norm + ' ' in text and norm not in matched_by_norm:
            matched_by_norm[norm] = name
    matches = list(matched_by_norm.values())
    return matches[0] if len(matches) == 1 else 'Unspecified'


def client_hotspots(clients, references, active_cases=None):
    """Group clients by address. active_cases maps client_id to that client's open case ids."""
    active_cases = active_cases or {}
    buckets = {}
    open_cases = {}
    seen = set()
    for client in clients:
        if client.client_id in seen:
            continue
        seen.add(client.client_id)
        address = (client.details.address if client.details else '') or ''
        name = address_barangay(address, references)
        if name == 'Unspecified':
            name = address.strip() or 'Address not provided'
        buckets[name] = buckets.get(name, 0) + 1
        # A set, so co-accused living in one place do not count their case twice.
        open_cases.setdefault(name, set()).update(active_cases.get(client.client_id, ()))
    stats, points = [], []
    for name, count in sorted(buckets.items(), key=lambda item: -item[1]):
        coords = references.get(name)
        stats.append(dict(barangay=name, city='Panabo City' if coords else '', total_cases=count,
                          active_cases=len(open_cases[name]), active_case_ids=sorted(open_cases[name]),
                          terminated_cases=0, most_common_category='Client addresses',
                          latitude=coords[0] if coords else None, longitude=coords[1] if coords else None))
        if coords:
            points.append(dict(case_id=len(points), barangay=name, latitude=coords[0], longitude=coords[1],
                               weight=count, source='barangay', status='client', category='Client addresses'))
    return stats, points
