"""Non-destructive completion of an already imported worksheet."""
import re
import uuid
from collections import defaultdict, deque
from datetime import datetime

from app.models.customer_table import CustomerTableRow
from app.services.customer_tables import normalize_text
from app.services.sales_participants import is_salesperson_column


def _column_identity(column):
    label = column.get('source_header') or column.get('label') or ''
    return re.sub(r'\s+', '', normalize_text(label)).casefold(), column.get('derived_from') or ''


def complete_imported_table(table, analyzed):
    """Keep row IDs and edits; add omitted rows/columns and fill empty cells.

    Original-value fingerprints are matched as a multiset: identical source
    records are not collapsed. A unique stable identifier can match a changed
    source row, but an ambiguous name/phone is never sufficient to merge rows.
    """
    old_columns = list(table.columns or [])
    columns = [dict(column) for column in old_columns]
    available = defaultdict(deque)
    for column in old_columns:
        available[_column_identity(column)].append(column['key'])
    used = {column['key'] for column in old_columns}
    key_map, common = {}, []
    for column in analyzed['columns']:
        matches = available[_column_identity(column)]
        if matches:
            key = matches.popleft()
            common.append((column['key'], key))
        else:
            key = column['key']
            number = 1
            while key in used:
                key = f'col_{number}'
                number += 1
            columns.append({**column, 'key': key})
            used.add(key)
        key_map[column['key']] = key

    def fingerprint(cells, pairs, source):
        values = tuple(normalize_text(cells.get(new if source else old)) for new, old in pairs)
        return values if any(values) else None

    existing_rows = list(table.rows)
    fingerprints = defaultdict(deque)
    identities = defaultdict(list)
    identifiers = [(column['key'], key_map[column['key']]) for column in analyzed['columns']
                   if column.get('semantic_type') in {'phone', 'email', 'identifier'}
                   and not is_salesperson_column(column) and any(new == column['key'] for new, _ in common)]
    for row in existing_rows:
        original = row.original_cells or row.cells or {}
        signature = fingerprint(original, common, False)
        if signature:
            fingerprints[signature].append(row)
        identity = fingerprint(original, identifiers, False)
        if identity:
            identities[identity].append(row)
    incoming_identity_counts = defaultdict(int)
    for item in analyzed['rows']:
        identity = fingerprint(item['original_cells'], identifiers, True)
        if identity:
            incoming_identity_counts[identity] += 1

    matched_ids = set()
    position = max((row.position for row in existing_rows), default=0)
    added_rows, filled_cells = 0, 0
    for item in analyzed['rows']:
        original = item['original_cells']
        signature = fingerprint(original, common, True)
        queue = fingerprints.get(signature, deque())
        while queue and queue[0].id in matched_ids:
            queue.popleft()
        row = queue.popleft() if queue else None
        identity = fingerprint(original, identifiers, True)
        if row is None and identity and incoming_identity_counts[identity] == 1:
            candidates = [candidate for candidate in identities[identity] if candidate.id not in matched_ids]
            if len(candidates) == 1:
                row = candidates[0]
        cells = {key_map[key]: value for key, value in item['cells'].items()}
        originals = {key_map[key]: value for key, value in original.items() if key in key_map}
        if '__source_row__' in original:
            originals['__source_row__'] = original['__source_row__']
        uncertain = [{**entry, 'column_key': key_map[entry['column_key']]} for entry in item['uncertain']]
        if row is None:
            position += 1
            table.rows.append(CustomerTableRow(id=str(uuid.uuid4()), position=position,
                                              cells=cells, original_cells=originals, uncertain=uncertain))
            added_rows += 1
            continue
        matched_ids.add(row.id)
        retained = dict(row.cells or {})
        filled = {key for key, value in cells.items() if value and not normalize_text(retained.get(key))
                  and not (key in retained and normalize_text((row.original_cells or {}).get(key)))}
        for key in filled:
            retained[key] = cells[key]
        filled_cells += len(filled)
        row.cells = retained
        row.original_cells = {**originals, **(row.original_cells or {})}
        row.uncertain = [*(row.uncertain or []), *(entry for entry in uncertain if entry['column_key'] in filled)]
    table.columns = columns
    table.row_count = len(table.rows)
    table.header_row = analyzed['header_row']
    table.updated_at = datetime.utcnow()
    return added_rows, filled_cells
