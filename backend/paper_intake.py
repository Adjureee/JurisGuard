"""Part II/II-A contract. Original documents remain separate evidence."""
import re
from datetime import date

APPLICANT = 'applicant_personal_circumstances'
REPRESENTATIVE = 'representative_personal_circumstances'
# Rows and columns follow FOSS.F.003/REV.3, effective 14 April 2023.
SCHEMA = {
    APPLICANT: [
        ('name', 'Pangalan'), ('age', 'Edad'), ('sex', 'Sex'), ('civil_status', 'Civil Status'),
        ('religion', 'Relihiyon'), ('educational_attainment', 'Naabot na pag-aaral'),
        ('citizenship', 'Pagkamamamayan'), ('language_dialect', 'Salita/Dialekto'),
        ('address', 'Tirahan'), ('contact_no', 'Contact No.'), ('email', 'E-mail'),
        ('spouse_name', 'Asawa'), ('individual_monthly_income', 'Individual Monthly Income'),
        ('spouse_address', 'Tirahan ng asawa'), ('detained', 'Nakakulong'),
        ('spouse_contact_no', 'Contact No. ng asawa'), ('detained_since', 'Petsa ng pagakakulong'),
        ('place_of_detention', 'Lugar ng Detention'),
    ],
    REPRESENTATIVE: [('name', 'Pangalan'), ('age', 'Edad'), ('sex', 'Sex'),
        ('civil_status', 'Civil Status'), ('address', 'Tirahan'), ('contact_no', 'Contact No.'),
        ('relationship_to_applicant', 'Relasyon sa aplikante'), ('email', 'E-mail')],
}
HEADINGS = {
    APPLICANT: r"\bII[.\s]+(?:I[M N]PORMASYON|IMPORMASYON|INFORMATION|APPLICANT'?S?\s+PERSONAL)|\bIMPORMASYON\s+UKOL\s+SA\s+APLIKANTE\b|\bAPPLICANT'?S?\s+PERSONAL\s+CIRCUMSTANCES\b",
    REPRESENTATIVE: r"\bII\s*[-. ]\s*A[.\s]+|\bIMPORMASYON\s+UKOL\s+SA\s+REPRESENTATIVE\b|\bREPRESENTATIVE'?S?\s+PERSONAL\s+CIRCUMSTANCES\b",
}
END = r'\bIII[.\s]+(?:URI|NATURE)'

# Both Tagalog and official English FOSS.F.003/REV.3 printed labels for each field.
BILINGUAL_LABELS = {
    'name': ('Pangalan', 'Name'),
    'age': ('Edad', 'Age'),
    'sex': ('Sex',),
    'civil_status': ('Civil Status',),
    'religion': ('Relihiyon', 'Religion'),
    'educational_attainment': ('Naabot na pag-aaral', 'Educational Attainment'),
    'citizenship': ('Pagkamamamayan', 'Citizenship'),
    'language_dialect': ('Salita/Dialekto', 'Language/Dialect'),
    'address': ('Tirahan', 'Address'),
    'contact_no': ('Contact No.',),
    'email': ('E-mail', 'Email'),
    'spouse_name': ('Asawa', 'Spouse'),
    'individual_monthly_income': ('Individual Monthly Income',),
    'spouse_address': ('Tirahan ng asawa', 'Address of Spouse'),
    'detained': ('Nakakulong', 'Detained'),
    'spouse_contact_no': ('Contact No. ng asawa', 'Contact No. of Spouse'),
    'detained_since': ('Petsa ng pagakakulong', 'Detained Since'),
    'place_of_detention': ('Lugar ng Detention', 'Place of Detention'),
    'relationship_to_applicant': ('Relasyon sa aplikante', 'Relationship to applicant'),
}


def sorted_field_alternatives(fields):
    """Longest alias first so multi-word spouse/detention labels match before shorter labels."""
    return sorted(
        fields,
        key=lambda field: max(len(alias) for alias in BILINGUAL_LABELS.get(field[0], (field[1],))),
        reverse=True,
    )


def all_printed_label_norms(fields):
    norms = set()
    for key, label in fields:
        for alias in BILINGUAL_LABELS.get(key, (label,)):
            norms.add(re.sub(r'[^a-z0-9]+', '', alias.lower()))
    return norms


def empty_sections():
    return {section: {key: '' for key, _ in fields} for section, fields in SCHEMA.items()}

def section_blocks(text):
    """Require explicit boundaries; missing headings never expand into other parts."""
    starts = {key: re.search(pattern, text, re.I) for key, pattern in HEADINGS.items()}
    end = re.search(END, text, re.I)
    a, r = starts[APPLICANT], starts[REPRESENTATIVE]
    return {
        APPLICANT: text[a.end():r.start()] if a and r and a.end() < r.start() else '',
        REPRESENTATIVE: text[r.end():end.start()] if r and end and r.end() < end.start() else '',
    }

def label_pattern(label):
    if label == 'Pangalan':
        return r'(?:Pangalan|Name)'
    if label == 'Edad':
        return r'(?:Edad|Age)'
    if label == 'Salita/Dialekto':
        # Printed capital I and lowercase l are commonly confused by OCR.
        return r'(?:Salita\s*/\s*D[il]alekto|Language\s*/\s*D[il]alect)'
    if label == 'Civil Status':
        # OCR can read the second t as l or drop letters in this printed label.
        return r'C(?:iv[iIl]{1,2}|iil)\s+S[tl]a[tl]us'
    if label == 'Pagkamamamayan':
        # Observed OCR insertion in the printed label, not an answer repair.
        return r'(?:Pagkamamamayan|Pagkamamnamayan|Citizenship)'
    if label == 'Naabot na pag-aaral':
        return r'(?:Naabot\s+na\s+pag[-\s]?aaral|Educational\s+Attainment)'
    if label == 'Tirahan':
        return r'(?:Tirahan|Address)'
    if label == 'Tirahan ng asawa':
        return r'(?:Tirahan\s+ng\s+asawa|Address\s+of\s+Spouse)'
    if label == 'Asawa':
        return r'(?:Asawa|Spouse)'
    if label == 'Nakakulong':
        return r'(?:Nakakulong|Detained(?!\s+Since))'
    if label == 'Contact No. ng asawa':
        return r'(?:Contact\s+N[o0]\.?\s+ng\s+asawa|Contact\s+N[o0]\.?\s+of\s+Spouse)'
    if label == 'Lugar ng Detention':
        # The printed final n is sometimes recognized as r. This is a label
        # alias, not a replacement for any handwritten detention location.
        return r'(?:Lugar\s+ng\s+Detentio[nr]|Place\s+of\s+Detentio[nr])'
    if label == 'Contact No.':
        # OCR confusion in the printed label only; never repair answer digits.
        return r'Contact\s+N[o0]\.?'
    if label == 'Relihiyon':
        return r'(?:Relih\w+|Religion)'
    if label == 'E-mail':
        return r'E[-\s]?ma[iIl][lIt]\w*'
    if label == 'Petsa ng pagakakulong':
        return r'(?:Petsa\s+ng\s+pag\w+kulong|Detained\s+Since)'
    if label == 'Relasyon sa aplikante':
        return r'(?:Relasyon\s+sa\s+aplikante|Relationship\s+to\s+applicant)'
    return re.escape(label).replace(r'\ ', r'\s+').replace(r'\.', r'\.?')


def field_label_pattern(key, label, *, require_colon=False):
    """Printed-label boundaries; underscores are blank rules, not word letters."""
    normal = rf'(?<![^\W_]){label_pattern(label)}'
    if key == 'civil_status':
        # The answer F/M can touch the following printed label in an OCR box.
        # Require its explicit colon in this joined spelling; never expand F/M.
        normal = rf'(?:{normal}|(?<=[FMfm]){label_pattern(label)}(?=\s*:))'
    suffix = r'\s*:' if require_colon else r'(?=$|[\s:._])\s*[:.]?'
    return rf'(?P<{key}>{normal}){suffix}'


def trim_neighbor_label(value, key):
    """Remove a recognized next-field label accidentally joined to a value.

    OCR can merge adjacent handwritten answers and printed labels into one
    text box. Only these known row transitions are clipped; source OCR text
    and bounding boxes remain unchanged for attorney review.
    """
    next_labels = {
        # Names can contain these letters (Soledad, Page, Agerico). Accept the label
        # as a word of its own, or joined to the name only as printed: "Edad:", "Age:".
        # Underscores are blank rules, not letters.
        'name': r'(?:(?<![^\W_])(?:Edad|Age)(?![^\W\d_])\s*:?|(?-i:Edad|Age)\s*:)',
        'age': r'Sex\s*:?',
        'sex': r'C(?:iv[iIl]{1,2}|iil)\s+S[tl]a[tl]us\s*:?',
    }
    pattern = next_labels.get(key)
    if not pattern or not value:
        return value
    match = re.search(pattern, value, re.I)
    if not match:
        return value
    return value[:match.start()].rstrip(' :;')

def checkbox_candidate(value):
    """Text evidence only. Missing box glyphs never establish either state."""
    for positive, negative in (('oo', 'hindi'), ('yes', 'no')):
        pair_pat = rf'\b({positive}|{negative})\b'
        suffix = list(re.finditer(rf'\b({positive}|{negative})\s*(\[[xX]\]|☒|☑|\[\s*\]|☐)', value, re.I))
        prefix = list(re.finditer(rf'(\[[xX]\]|☒|☑|\[\s*\]|☐)\s*({positive}|{negative})\b', value, re.I))
        # Require both printed options in one consistent convention. A single X
        # between options ("Oo [X] Hindi") is ambiguous about which box it belongs to.
        for matches, option_group, mark_group in ((suffix, 1, 2), (prefix, 2, 1)):
            if {m.group(option_group).lower() for m in matches} != {positive, negative}:
                continue
            marked = [m.group(option_group).lower() for m in matches if re.search(r'[xX☒☑]', m.group(mark_group))]
            if len(marked) == 1:
                return 'Oo' if marked[0] == positive else 'Hindi'
            return ''
    return ''


def extract_page_two_fields(text: str) -> dict:
    """Conservatively extract Page 2 structured fields (VIII-A through VIII-D) from FOSS.F.003/REV.3.

    Blank ruled lines and printed headings remain empty; never invent values.
    """
    draft = {
        'adverse_party_name': '',
        'adverse_party_address': '',
        'facts_of_case': '',
        'cause_of_action': '',
        'title_and_docket_no': '',
        'court_body_tribunal': '',
    }
    if not text or not re.search(r'\bVIII\s*[-.]\s*[A-D]\b', text, re.I):
        return draft

    def clean_lines(chunk: str, ignore_patterns: tuple[str, ...] = ()) -> str:
        kept = []
        for raw in chunk.splitlines():
            line = raw.strip()
            if not line or re.fullmatch(r'[\s_.\-—–|☐\uf06f]+', line):
                continue
            if any(re.search(pat, line, re.I) for pat in ignore_patterns):
                continue
            kept.append(line)
        return '\n'.join(kept).strip()

    def between(start_pat: str, end_pat: str | None, source: str = text) -> str:
        start = re.search(start_pat, source, re.I)
        if not start:
            return ''
        rest = source[start.end():]
        if end_pat:
            end = re.search(end_pat, rest, re.I)
            if end:
                rest = rest[:end.start()]
        return rest

    sec_a = between(r'\bVIII\s*[-.]\s*A[.\s]+ADVERSE\s+PARTY[^\n]*', r'\bVIII\s*[-.]\s*B\b')
    if sec_a:
        name_m = re.search(r'(?:Name|Pangalan)\s*:\s*([^\n]+)', sec_a, re.I)
        if name_m:
            val = re.split(r'(?:Address|Tirahan)\s*:', name_m.group(1), maxsplit=1, flags=re.I)[0].strip(' _.-')
            if val and not re.fullmatch(r'[\s_.\-]+', val):
                draft['adverse_party_name'] = val
        addr_m = re.search(r'(?:Address|Tirahan)\s*:\s*([^\n]+)', sec_a, re.I)
        if addr_m:
            val = addr_m.group(1).strip(' _.-')
            if val and not re.fullmatch(r'[\s_.\-]+', val):
                draft['adverse_party_address'] = val

    sec_b = between(r'\bVIII\s*[-.]\s*B[.\s]+FACTS\s+OF\s+THE\s+CASE[^\n]*', r'\bVIII\s*[-.]\s*C\b')
    draft['facts_of_case'] = clean_lines(sec_b, (r'use\s+separate\s+sheet',))

    sec_c = between(r'\bVIII\s*[-.]\s*C[.\s]+CAUSE\s+OF\s+ACTION[^\n]*', r'\bVIII\s*[-.]\s*D\b')
    draft['cause_of_action'] = clean_lines(sec_c)

    sec_d = between(r'\bVIII\s*[-.]\s*D[.\s]+PENDING\s+IN\s+COURT[^\n]*', r'\bFOSS\.F\.003\b')
    if sec_d:
        title_block = between(r'Title\s+of\s+the\s+Case\s+and\s+Docket\s+No\.?\s*:?', r'Court\s*/\s*Body\s*/\s*Tribunal', sec_d)
        if title_block:
            draft['title_and_docket_no'] = clean_lines(title_block, (r'FOSS\.F\.003',))
        court_m = re.search(r'Court\s*/\s*Body\s*/\s*Tribunal\s+where\s+pending\s*:?(.*)', sec_d, re.I | re.S)
        if court_m:
            draft['court_body_tribunal'] = clean_lines(court_m.group(1), (r'FOSS\.F\.003',))
    return draft


def review_detention_date(result):
    """Suggest a calendar date for damaged separators when the digits are unambiguous."""
    applicant = result['sections'][APPLICANT]
    raw = applicant['detained_since']
    value = raw.strip()
    if not re.fullmatch(r'[0-9][0-9\s/|,.-]*[0-9]', value):
        return result

    ordinary = re.fullmatch(r'([0-9]{1,2})\s*([/.-])\s*([0-9]{1,2})\s*\2\s*([0-9]{4})', value)
    iso = re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value)
    if iso:
        try:
            date.fromisoformat(value)
            return result
        except ValueError:
            pass

    # Keep a visible separator as evidence. Only consider a misread '1' in
    # fixed-width dates, so we cannot split arbitrary digit runs into dates.
    damaged = re.fullmatch(r'([0-9]{1,2})\s*[/|,.-]+\s*([0-9]{1,2})\s*[/|,.-]+\s*([0-9]{4})', value)
    if not damaged and re.search(r'[/|,.-]', value):
        separator = r'(?:[/|,.-]+|[/|,.-]*1[/|,.-]*)'
        damaged = re.fullmatch(rf'([0-9]{{2}})\s*{separator}\s*([0-9]{{2}})\s*{separator}\s*([0-9]{{4}})', value)

    dates = set()
    if ordinary or damaged:
        first, second, year = map(int, (ordinary[1], ordinary[3], ordinary[4]) if ordinary else damaged.groups())
        for month, day in ((first, second), (second, first)):
            try:
                dates.add(date(year, month, day))
            except ValueError:
                continue
    if ordinary and len(dates) == 1:
        return result

    path = f'{APPLICANT}.detained_since'
    diagnostics = result['diagnostics']
    diagnostics['field_states'][path] = 'uncertain'
    uncertain = diagnostics.setdefault('uncertain_fields', [])
    if path not in uncertain:
        uncertain.append(path)
    if not ordinary and len(dates) == 1:
        diagnostics['detention_date_original_candidate'] = raw
        resolved = dates.pop()
        applicant['detained_since'] = f'{resolved:%b}. {resolved.day}, {resolved.year:04d}'
    return result


def extract_paper_intake(text, layout=None, refinements=None):
    return review_detention_date(_extract_paper_intake(text, layout, refinements))


def _extract_paper_intake(text, layout, refinements):
    from paper_checkboxes import unknown_boxes
    from paper_intake_layout import positioned_candidates
    fallback_sections = set()
    positioned = positioned_candidates(text, layout, refinements, fallback_sections=fallback_sections)
    if positioned is None:
        fallback_sections.update(SCHEMA)
    if positioned is not None and not fallback_sections:
        values, states, evidence = positioned
        blocks = section_blocks(text)
        return {'intake_scope': 'pao_parts_ii_iia', 'sections': values, 'checkbox_states': unknown_boxes(),
                'raw_text': '\n'.join(blocks.values()), 'document_type': 'intake_form', 'needs_review': True,
                'diagnostics': {'warnings': ['Compare every field with the original scan. No candidate is verified automatically.'],
                    'field_states': states, 'field_evidence': evidence,
                    'rejected_candidates': {path: [item['text'] for item in data.get('candidates', [])]
                                            for path, data in evidence.items() if states.get(path) == 'ocr_failed'},
                    'uncertain_fields': [path for path, state in states.items() if state == 'uncertain'],
                    'field_review_required': {s: list(fields) for s, fields in values.items()}}}
    uncertain_lines = []
    if layout and len(layout) == len(text.splitlines()):
        uncertain_lines = [line for box, line in zip(layout, text.splitlines())
                           if isinstance(box.get('engine_score'), (int, float)) and box['engine_score'] < .85]
    if positioned is None and layout and len(layout) == len(text.splitlines()):
        rows = []
        for box, line in zip(layout, text.splitlines()):
            if not box.get('bbox'):
                continue
            x1, y1, x2, y2 = box['bbox']
            page = box.get('page', 1)
            row = next((r for r in rows if r['page'] == page and
                        abs(r['y'] - (y1+y2)/2) < min(r['height'], max(1, y2-y1))*.75), None)
            if row is None:
                row = {'page': page, 'y': (y1+y2)/2, 'height': max(1, y2-y1), 'entries': []}
                rows.append(row)
            row['entries'].append((x1, line))
        if rows:
            text = '\n'.join(' '.join(line for _, line in sorted(r['entries']))
                             for r in sorted(rows, key=lambda r: (r['page'], r['y'])))
    sections = empty_sections()
    blocks = section_blocks(text)
    issues = []
    rejected_candidates = {}
    uncertain_fields = []
    seen_fields, rejected_fields = set(), set()
    for section, fields in SCHEMA.items():
        if section not in fallback_sections:
            continue
        if not blocks[section]:
            issues.append(f'{section}: section boundaries unreadable or missing; compare with scan.')
            continue
        # Longest labels first prevents spouse/address/contact labels being
        # mistaken for the applicant's shorter labels.
        alternatives = sorted_field_alternatives(fields)
        pattern = re.compile('|'.join(field_label_pattern(key, label, require_colon=True) for key, label in alternatives), re.I)
        candidates = {}
        for line in blocks[section].splitlines():
            matches = list(pattern.finditer(line))
            for index, match in enumerate(matches):
                path = f'{section}.{match.lastgroup}'
                seen_fields.add(path)
                value = line[match.end():matches[index+1].start() if index+1 < len(matches) else len(line)]
                value = value.strip()
                value = trim_neighbor_label(value, match.lastgroup)
                if not value or re.fullmatch(r'[_ .\-\u2610\uf06f]*', value):
                    continue
                # A damaged/missing colon must not turn a neighbouring printed
                # label into somebody's name or address.
                if re.match(r'^[_ .\-]+\s*(?:Edad|Age|Sex|Civil\s+Status|Contact|Tirahan|Address)\b', value, re.I):
                    rejected_fields.add(path)
                    issues.append(f'{section}.{match.lastgroup}: damaged label boundary; compare with scan.')
                    continue
                if match.lastgroup == 'detained':
                    # Only an explicit readable mark adjacent to its own option
                    # supplies a candidate; printed empty boxes never imply No.
                    issues.append(f'{section}.detained: inspect scan pixels; OCR text cannot establish box states.')
                    continue
                if match.lastgroup == 'age' and not re.fullmatch(r'\d{1,3}', value):
                    rejected_fields.add(path)
                    rejected_candidates.setdefault(path, []).append(value)
                    issues.append(f'{section}.age: OCR did not identify a readable age; compare with scan.')
                    continue
                candidates.setdefault(match.lastgroup, []).append(value)
        for key, values in candidates.items():
            if len(set(values)) == 1:
                sections[section][key] = values[0]
                if any(values[0] in line for line in uncertain_lines):
                    uncertain_fields.append(f'{section}.{key}')
            else:
                rejected_fields.add(f'{section}.{key}')
                rejected_candidates[f'{section}.{key}'] = values
                issues.append(f'{section}.{key}: conflicting OCR entries; compare with scan.')
    states = {
        f'{s}.{key}': ('uncertain' if f'{s}.{key}' in uncertain_fields else 'candidate') if value else
        ('ocr_failed' if not blocks[s] or f'{s}.{key}' not in seen_fields or f'{s}.{key}' in rejected_fields else
         'checkbox_unverified' if key == 'detained' else 'unverified_empty')
        for s, fields in sections.items() for key, value in fields.items()
    }
    evidence = {}
    if positioned is not None:
        values, positional_states, evidence = positioned
        for section in SCHEMA.keys() - fallback_sections:
            sections[section] = values[section]
            for key in sections[section]:
                path = f'{section}.{key}'
                states[path] = positional_states[path]
                if states[path] == 'ocr_failed' and path in evidence:
                    rejected_candidates[path] = [item['text'] for item in evidence[path].get('candidates', [])]
    return {
        'intake_scope': 'pao_parts_ii_iia', 'sections': sections, 'checkbox_states': unknown_boxes(),
        'raw_text': '\n'.join(blocks.values()), 'document_type': 'intake_form',
        'needs_review': True,
        'diagnostics': {'warnings': issues + ['Verify every field against the scan. Empty OCR may mean blank or unreadable handwriting.'],
                        'rejected_candidates': rejected_candidates,
                        'field_states': states,
                        'field_evidence': evidence,
                        'uncertain_fields': [path for path, state in states.items() if state == 'uncertain'],
                        'field_review_required': {s: list(v) for s, v in sections.items()}},
    }

REVIEW_STATES = {'confirmed', 'blank', 'unreadable', 'ocr_failed', 'unmarked', 'unclear'}


def validate_review(sections, unreadable, field_reviews=None):
    """Reject extra sections/fields and preserve reviewed strings verbatim."""
    if set(sections) != set(SCHEMA):
        raise ValueError('Only Parts II and II-A may be saved.')
    for section, fields in SCHEMA.items():
        if not isinstance(sections[section], dict) or set(sections[section]) != {key for key, _ in fields}:
            raise ValueError('Unexpected or missing intake fields.')
        if any(not isinstance(value, str) or len(value) > 10000 for value in sections[section].values()):
            raise ValueError('Intake values must be text of at most 10000 characters.')
    allowed = {f'{s}.{key}' for s, fields in SCHEMA.items() for key, _ in fields}
    if sections[APPLICANT]['detained'] not in ('', 'Oo', 'Hindi'):
        raise ValueError('Nakakulong must be Oo, Hindi, or empty after reviewing the actual marks.')
    if any(key not in allowed for key in unreadable):
        raise ValueError('Invalid unreadable field.')
    if any(sections[key.split('.')[0]][key.split('.')[1]] for key in unreadable):
        raise ValueError('Unreadable fields must remain empty.')
    if field_reviews is not None:
        # Optional legacy metadata, not a prerequisite for reviewing/saving text.
        if not set(field_reviews).issubset(allowed) or any(state not in REVIEW_STATES for state in field_reviews.values()):
            raise ValueError('Invalid optional field status metadata.')
    return sections
