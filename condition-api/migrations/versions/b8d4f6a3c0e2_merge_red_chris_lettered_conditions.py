"""regroup Red Chris commitments (A1, A2 ...) into conditions A-P

Red Chris "Summary of Commitments" was extracted as one condition per commitment
("A1 - Mine Design ...", "F3-F16 - Water Quality" ...). This makes one condition
per letter (number "A", name "Mine Design, Development and Operation") holding the
commitments as subconditions A1, A2 ... with their original text, then replays
Amendments #2, #5 and #6 in date order the way the app amends: each amendment
copies the whole group as it stands, swaps in what it changed and switches the
previous version off. The old rows and everything under them are copied to an
archive table and deleted; the downgrade puts them back with their ids.

Revision ID: b8d4f6a3c0e2
Revises: a7c3e5f2b9d1
Create Date: 2026-12-17

"""
import re
from collections import namedtuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = 'b8d4f6a3c0e2'
down_revision = 'a7c3e5f2b9d1'
branch_labels = None
depends_on = None

MERGE_DOCUMENT_ID = '5886b3b3a4acd4014b81ff19'
MARKER = f'migration:{revision}'
# Bullet marker on list items in the source rows. QA confirmed list items show no identifier.
BULLET_MARKER = '-'
# The old lettered rows and every row under them, as JSON, so the downgrade can put them back.
ARCHIVE_TABLE = f'condition.merge_{revision}_archive'
# Tables archived with an old condition, in the order the downgrade reinserts them.
ARCHIVED_TABLES = ['conditions', 'subconditions', 'management_plans', 'iem_terms', 'condition_attributes',
                   'reports', 'report_submissions']
_ARCHIVE_WHERE = {
    'conditions': 'id IN :ids',
    'subconditions': 'condition_id IN :ids',
    'management_plans': 'condition_id IN :ids',
    'iem_terms': 'condition_id IN :ids',
    'condition_attributes': 'condition_id IN :ids',
    'reports': 'condition_id IN :ids',
    'report_submissions': 'report_id IN (SELECT id FROM condition.reports WHERE condition_id IN :ids)',
}

# Group headings from the source document (the extracted names say "Water Quality" for G).
GROUP_NAMES = {
    'A': 'Mine Design, Development and Operation',
    'B': 'Access Road and Powerline Corridor',
    'C': 'Wildlife & Terrestrial Resources',
    'D': 'Fisheries and Aquatic Resources',
    'E': 'Acid Rock Drainage and Metal Leaching',
    'F': 'Water Quality',
    'G': 'Water Quantity',
    'H': 'Air Quality',
    'I': 'Noise',
    'J': 'Human Resources and Socioeconomics',
    'K': 'First Nations',
    'L': 'Archaeology',
    'M': 'Environmental Management',
    'N': 'Health & Safety',
    'O': 'Permitting',
    'P': 'Reclamation',
}

# "A1 - Mine Design", "F3-F16 - Water Quality", "M7 - M14 Environmental Management",
# "M-15 Environmental Management". The range part needs a letter then digits, so the
# "- Mine" of "A1 - Mine Design" is never read as a range.
_IDENTIFIER = re.compile(
    r'^\s*(?P<letter>[A-Za-z])-?(?P<start>\d+)'
    r'(?:\s*[-\u2013\u2014]\s*[A-Za-z]-?(?P<end>\d+))?'
    r'\s*(?:[-\u2013\u2014:]\s+)?(?P<name>[A-Za-z].*?)\s*$'
)
# A range row's subconditions are labelled "G1", "G2" ...
_SUB_LABEL = re.compile(r'^\s*(?P<letter>[A-Za-z])-?(?P<number>\d+)\s*$')

ParsedName = namedtuple('ParsedName', 'letter start end group_name')
GroupPlan = namedtuple('GroupPlan', 'letter name children')
ChildPlan = namedtuple('ChildPlan', 'number source_condition_id promote_sub_id wrap_sub_ids')


class MergeError(Exception):
    """The data does not have the shape this migration expects; nothing is merged."""


def parse_identifier(name):
    """Split "A1 - Mine Design" into ParsedName('A', 1, None, 'Mine Design'), or return None."""
    if not name:
        return None
    match = _IDENTIFIER.match(name)
    if not match:
        return None
    end = match.group('end')
    return ParsedName(
        match.group('letter').upper(),
        int(match.group('start')),
        int(end) if end else None,
        match.group('name'),
    )


def child_identifier(letter, number):
    """Subcondition identifier of a commitment: "A1", "M15"."""
    return f'{letter}{number}'


def _range_children(condition, parsed, subs):
    """Children of a range row ("G1-G4"): one per labelled top-level subcondition."""
    children = []
    for sub in subs:
        label = _SUB_LABEL.match(sub.get('subcondition_identifier') or '')
        number = int(label.group('number')) if label else None
        if (not label or label.group('letter').upper() != parsed.letter
                or not parsed.start <= number <= parsed.end):
            raise MergeError(
                f"Condition {condition['id']} ({condition['condition_name']!r}) has a subcondition labelled "
                f"{sub.get('subcondition_identifier')!r}, expected {parsed.letter}{parsed.start}"
                f"-{parsed.letter}{parsed.end}."
            )
        children.append(ChildPlan(number, condition['id'], sub['id'], None))
    return children


def _single_child(condition, parsed, subs):
    """Child for an ordinary row ("A1"): promote its only subcondition, or wrap several."""
    if len(subs) == 1:
        return ChildPlan(parsed.start, condition['id'], subs[0]['id'], None)
    return ChildPlan(parsed.start, condition['id'], None, [sub['id'] for sub in subs])


def build_merge_plan(conditions, top_subs):
    """Group lettered conditions by letter and decide what each child is built from.

    conditions: dicts with id and condition_name, all from one document or one amendment.
    top_subs: condition id -> its top-level subconditions in display order (dicts with id,
    subcondition_identifier). Returns {letter: GroupPlan} in letter order. Raises MergeError
    rather than guess.
    """
    children = {}
    for condition in conditions:
        parsed = parse_identifier(condition['condition_name'])
        if parsed is None:
            continue
        if parsed.letter not in GROUP_NAMES:
            raise MergeError(f"Condition {condition['id']} ({condition['condition_name']!r}) is not in groups A-P.")
        subs = top_subs.get(condition['id'], [])
        if parsed.end is not None:
            new_children = _range_children(condition, parsed, subs)
        else:
            new_children = [_single_child(condition, parsed, subs)]
        group = children.setdefault(parsed.letter, {})
        for child in new_children:
            if child.number in group:
                raise MergeError(
                    f"{parsed.letter}{child.number} comes from both condition "
                    f"{group[child.number].source_condition_id} and condition {child.source_condition_id}."
                )
            group[child.number] = child

    return {
        letter: GroupPlan(letter, GROUP_NAMES[letter], [children[letter][n] for n in sorted(children[letter])])
        for letter in sorted(children)
    }


def subtree_signature(sub_id, tree):
    """Text and shape of a subcondition and everything under it; identifiers are ignored.

    tree: sub id -> (text, [child sub ids in display order]).
    """
    text, child_ids = tree[sub_id]
    return ((text or '').strip(), tuple(subtree_signature(child, tree) for child in child_ids))


def child_signature(child, tree):
    """What a commitment says, so an amendment that repeats it word for word is not a change."""
    if child.promote_sub_id is not None:
        return subtree_signature(child.promote_sub_id, tree)
    return ('', tuple(subtree_signature(sub_id, tree) for sub_id in child.wrap_sub_ids))


def changed_children(amended, current, tree):
    """Children of an amendment that differ from (or are missing in) the group as it stands.

    amended: list of ChildPlan from the amendment. current: number -> ChildPlan of the group now.
    """
    return [
        child for child in amended
        if child.number not in current
        or child_signature(child, tree) != child_signature(current[child.number], tree)
    ]


def _rows(conn, sql, **params):
    return [dict(row._mapping) for row in conn.execute(sa.text(sql), params)]


def _insert(conn, table, values):
    """Insert one row into condition.<table>, stamped with the marker; return its id."""
    values = {**values, 'created_by': MARKER}
    columns = ', '.join(values)
    placeholders = ', '.join(f':{key}' for key in values)
    return conn.execute(
        sa.text(f'INSERT INTO condition.{table} ({columns}, created_date) VALUES ({placeholders}, now()) RETURNING id'),
        values,
    ).scalar()


def _load(conn, document_id):
    """Lettered conditions of the document (any version, any state), their subconditions, its amendments."""
    conditions = [
        c for c in _rows(conn, 'SELECT * FROM condition.conditions WHERE document_id = :doc ORDER BY id',
                         doc=document_id)
        if parse_identifier(c['condition_name'])
    ]
    top_subs, tree = {}, {}
    if conditions:
        subs = _rows(
            conn,
            'SELECT id, condition_id, parent_subcondition_id, subcondition_identifier, subcondition_text '
            'FROM condition.subconditions WHERE condition_id IN :ids ORDER BY sort_order, id',
            ids=tuple(c['id'] for c in conditions),
        )
        for sub in subs:
            tree[sub['id']] = (sub['subcondition_text'], [])
        for sub in subs:
            if sub['parent_subcondition_id'] is None:
                top_subs.setdefault(sub['condition_id'], []).append(sub)
            elif sub['parent_subcondition_id'] in tree:
                tree[sub['parent_subcondition_id']][1].append(sub['id'])
    amendments = _rows(
        conn,
        'SELECT a.amended_document_id, a.amendment_name FROM condition.amendments a '
        'JOIN condition.documents d ON d.id = a.document_id WHERE d.document_id = :doc '
        'ORDER BY a.date_issued NULLS LAST, a.id',
        doc=document_id,
    )
    return conditions, top_subs, tree, amendments


def _union(lists):
    """Ordered union of tag lists, keeping first appearance."""
    merged = []
    for values in lists:
        for value in values or []:
            if value not in merged:
                merged.append(value)
    return merged or None


def _earliest(sources):
    return min((s['effective_from'] for s in sources if s['effective_from']), default=None)


def _insert_group(conn, letter, sources, document_id, amended_document_id, effective_from, carried=None):
    """Insert one version of a group. Every version starts unconfirmed: staff confirm the group.

    carried is the previous version, whose plans, IEM terms and reports the new one copies,
    so its requires_* flags carry over with them.
    """
    def any_true(column):
        return any(row[column] for row in [*sources, *([carried] if carried else [])])

    return _insert(conn, 'conditions', {
        'project_id': sources[0]['project_id'],
        'document_id': document_id,
        'amended_document_id': amended_document_id,
        'condition_name': GROUP_NAMES[letter],
        'condition_number': letter,
        'condition_text': None,
        'topic_tags': _union(s['topic_tags'] for s in sources),
        'subtopic_tags': _union(s['subtopic_tags'] for s in sources),
        'effective_from': effective_from,
        'is_approved': False,
        'is_topic_tags_approved': False,
        'is_condition_attributes_approved': False,
        'is_standard_condition': any_true('is_standard_condition'),
        'requires_management_plan': any_true('requires_management_plan'),
        'requires_report': any_true('requires_report'),
        'requires_iem_terms': any_true('requires_iem_terms'),
        'condition_type': 'AMEND' if amended_document_id else 'ADD',
        'is_active': True,
    })


def _copied_identifier(identifier):
    """Source identifier for a copied item, without the "-" bullet marker."""
    return '' if (identifier or '').strip() == BULLET_MARKER else identifier


def _copy_subtree(conn, sub_id, condition_id, parent_id, identifier=None, sort_order=None):
    """Copy a subcondition and everything under it to another condition; return the new id."""
    (sub,) = _rows(conn, 'SELECT * FROM condition.subconditions WHERE id = :id', id=sub_id)
    new_id = _insert(conn, 'subconditions', {
        'condition_id': condition_id,
        'amended_document_id': None,
        'parent_subcondition_id': parent_id,
        'subcondition_identifier': _copied_identifier(sub['subcondition_identifier']) if identifier is None
        else identifier,
        'subcondition_text': sub['subcondition_text'],
        'sort_order': sub['sort_order'] if sort_order is None else sort_order,
        'is_active': sub['is_active'],
    })
    for child in _rows(conn, 'SELECT id FROM condition.subconditions WHERE parent_subcondition_id = :id '
                             'ORDER BY sort_order, id', id=sub_id):
        _copy_subtree(conn, child['id'], condition_id, new_id)
    return new_id


def _insert_children(conn, letter, children, group_id):
    """Subconditions A1, A2 ... of a group version, in number order."""
    for position, child in enumerate(children, start=1):
        identifier = child_identifier(letter, child.number)
        if child.promote_sub_id is not None:
            _copy_subtree(conn, child.promote_sub_id, group_id, None, identifier=identifier, sort_order=position)
            continue
        child_id = _insert(conn, 'subconditions', {
            'condition_id': group_id, 'parent_subcondition_id': None,
            # '' not NULL: the consolidated view and PDF concatenate subcondition text.
            'subcondition_identifier': identifier, 'subcondition_text': '',
            'sort_order': position, 'is_active': True})
        for sub_id in child.wrap_sub_ids:
            _copy_subtree(conn, sub_id, group_id, child_id)


def _copy_attributes(conn, where, params, condition_id, **owner):
    """Copy condition_attributes matching <where> onto condition_id, linked to owner (plan or IEM terms)."""
    for attr in _rows(conn, f'SELECT attribute_key_id, attribute_value FROM condition.condition_attributes '
                            f'WHERE {where} ORDER BY id', **params):
        _insert(conn, 'condition_attributes', {
            'condition_id': condition_id,
            'attribute_key_id': attr['attribute_key_id'],
            'attribute_value': attr['attribute_value'],
            'management_plan_id': owner.get('management_plan_id'),
            'iem_terms_id': owner.get('iem_terms_id'),
        })


# A plan, IEM terms or report on a source row. key is what the app's amend flow keeps when it
# copies the record onto an amendment row: (name) or, for reports, (report_type, name).
Linked = namedtuple('Linked', 'table id key condition_number')


def _linked_records(conn, condition):
    """Plans, IEM terms and reports on a source row."""
    params = {'id': condition['id']}
    number = condition['condition_number']
    plans = _rows(conn, 'SELECT id, name FROM condition.management_plans WHERE condition_id = :id ORDER BY id',
                  **params)
    terms = _rows(conn, 'SELECT id, name FROM condition.iem_terms WHERE condition_id = :id ORDER BY id', **params)
    reports = _rows(conn, 'SELECT id, report_type, name FROM condition.reports WHERE condition_id = :id ORDER BY id',
                    **params)
    return ([Linked('management_plans', p['id'], (p['name'],), number) for p in plans]
            + [Linked('iem_terms', t['id'], (t['name'],), number) for t in terms]
            + [Linked('reports', r['id'], (r['report_type'], r['name']), number) for r in reports])


def _carry(records, new, replaced_plans):
    """Linked records of an amended group version.

    The app's amend flow copies the live row's plans, IEM terms and reports onto the amendment
    row, where staff may edit them. So an amendment row's record replaces the carried record of
    the same condition number, table and key; any other record of the amendment row is added.
    replaced_plans gets old plan id -> new plan id, for report links still pointing at the old one.
    """
    result, taken = list(records), set()
    for record in new:
        match = next((i for i, old in enumerate(result) if i not in taken and old.table == record.table
                      and old.key == record.key and old.condition_number == record.condition_number), None)
        if match is None:
            result.append(record)
            taken.add(len(result) - 1)
            continue
        if record.table == 'management_plans':
            replaced_plans[result[match].id] = record.id
        result[match] = record
        taken.add(match)
    return result


def _current_plan(plan_id, replaced_plans):
    while plan_id in replaced_plans:
        plan_id = replaced_plans[plan_id]
    return plan_id


def _copy_linked_records(conn, records, group_id, replaced_plans):
    """Copy plans, IEM terms and reports onto a group version, all unconfirmed.

    Condition-level attributes (no plan, no IEM terms) are not copied: the group's
    submission requirements are the plans and reports, and the business adds any
    others on the group (ticket section 4).
    """
    plan_ids = {}
    for record in [r for r in records if r.table == 'management_plans']:
        (plan,) = _rows(conn, 'SELECT * FROM condition.management_plans WHERE id = :id', id=record.id)
        new_plan = _insert(conn, 'management_plans', {
            'condition_id': group_id, 'name': plan['name'], 'is_approved': False})
        plan_ids[plan['id']] = new_plan
        _copy_attributes(conn, 'management_plan_id = :pid', {'pid': plan['id']}, group_id,
                         management_plan_id=new_plan)
    for record in [r for r in records if r.table == 'iem_terms']:
        (terms,) = _rows(conn, 'SELECT * FROM condition.iem_terms WHERE id = :id', id=record.id)
        new_terms = _insert(conn, 'iem_terms', {
            'condition_id': group_id, 'name': terms['name'], 'is_approved': False})
        _copy_attributes(conn, 'iem_terms_id = :tid', {'tid': terms['id']}, group_id, iem_terms_id=new_terms)
    for record in [r for r in records if r.table == 'reports']:
        (report,) = _rows(conn, 'SELECT * FROM condition.reports WHERE id = :id', id=record.id)
        new_report = _insert(conn, 'reports', {
            'condition_id': group_id, 'report_type': report['report_type'], 'name': report['name'],
            'recipients': report['recipients']})
        for submission in _rows(conn, 'SELECT * FROM condition.report_submissions WHERE report_id = :id '
                                      'ORDER BY id', id=report['id']):
            linked = submission['linked_management_plan_id']
            _insert(conn, 'report_submissions', {
                'report_id': new_report,
                'phase': submission['phase'],
                'frequency': submission['frequency'],
                'timing': submission['timing'],
                'condition_subsection': submission['condition_subsection'],
                'report_submission_type': submission['report_submission_type'],
                'is_approved': False,
                'linked_management_plan_id': plan_ids.get(_current_plan(linked, replaced_plans)),
                'report_title': submission['report_title'],
            })


def _sources(children, by_id):
    """Source conditions of a set of children, in first-use order."""
    return [by_id[i] for i in dict.fromkeys(child.source_condition_id for child in children)]



def _build_base(conn, document_id, rows, top_subs, by_id):
    """Group versions in the base document from the original commitments; return {letter: state}."""
    state = {}
    for letter, group in build_merge_plan(rows, top_subs).items():
        sources = _sources(group.children, by_id)
        group_id = _insert_group(conn, letter, sources, document_id, None, effective_from=_earliest(sources))
        _insert_children(conn, letter, group.children, group_id)
        records = [record for source in sources for record in _linked_records(conn, source)]
        _copy_linked_records(conn, records, group_id, {})
        state[letter] = {'id': group_id, 'children': {c.number: c for c in group.children},
                         'records': records, 'replaced_plans': {}}
    return state


def _apply_amendment(conn, document_id, amended_document_id, rows, data, state):
    """Replay one amendment: copy each group it changes as it stands, swap in the changes, retire the old one."""
    top_subs, tree, by_id = data
    for letter, group in build_merge_plan(rows, top_subs).items():
        current = state.get(letter)
        if current is None:
            raise MergeError(f'Amendment {amended_document_id} changes group {letter}, '
                             f'which the base document does not have.')
        changed = changed_children(group.children, current['children'], tree)
        if not changed:
            # The amendment repeats the group word for word: nothing to amend.
            continue
        children = {**current['children'], **{c.number: c for c in changed}}
        ordered = [children[n] for n in sorted(children)]
        (previous,) = _rows(conn, 'SELECT * FROM condition.conditions WHERE id = :id', id=current['id'])
        # Dated from the commitments this amendment changed, not the carried-over originals.
        group_id = _insert_group(conn, letter, _sources(ordered, by_id), document_id, amended_document_id,
                                 effective_from=_earliest(_sources(changed, by_id)), carried=previous)
        _insert_children(conn, letter, ordered, group_id)
        replaced_plans = current['replaced_plans']
        new = [record for source in _sources(changed, by_id) for record in _linked_records(conn, source)]
        records = _carry(current['records'], new, replaced_plans)
        _copy_linked_records(conn, records, group_id, replaced_plans)
        conn.execute(
            sa.text('UPDATE condition.conditions SET is_active = false, '
                    'effective_to = coalesce((SELECT effective_from FROM condition.conditions WHERE id = :new), '
                    'now()) WHERE id = :old'),
            {'new': group_id, 'old': current['id']},
        )
        state[letter] = {'id': group_id, 'children': children, 'records': records,
                         'replaced_plans': replaced_plans}


def _check_nothing_else_depends(conn, condition_ids):
    """Deleting cascades: refuse if a row outside the old conditions uses one of their plans or IEM terms."""
    ids = {'ids': tuple(condition_ids)}
    outside = conn.execute(sa.text(
        'SELECT count(*) FROM condition.condition_attributes a '
        'LEFT JOIN condition.management_plans p ON p.id = a.management_plan_id '
        'LEFT JOIN condition.iem_terms t ON t.id = a.iem_terms_id '
        'WHERE a.condition_id NOT IN :ids AND (p.condition_id IN :ids OR t.condition_id IN :ids)'), ids).scalar()
    outside += conn.execute(sa.text(
        'SELECT count(*) FROM condition.report_submissions s '
        'JOIN condition.management_plans p ON p.id = s.linked_management_plan_id '
        'JOIN condition.reports r ON r.id = s.report_id '
        'WHERE p.condition_id IN :ids AND r.condition_id NOT IN :ids'), ids).scalar()
    if outside:
        raise MergeError(f'{outside} rows outside the lettered conditions use their plans or IEM terms.')


def _archive_and_delete(conn, condition_ids):
    """Copy the old rows and everything under them to ARCHIVE_TABLE, then delete them."""
    ids = {'ids': tuple(condition_ids)}
    conn.execute(sa.text(f'CREATE TABLE {ARCHIVE_TABLE} ('
                         'id serial PRIMARY KEY, table_name text NOT NULL, row jsonb NOT NULL)'))
    for table in ARCHIVED_TABLES:
        conn.execute(sa.text(
            f'INSERT INTO {ARCHIVE_TABLE} (table_name, row) SELECT :table, to_jsonb(t) '
            f'FROM condition.{table} t WHERE {_ARCHIVE_WHERE[table]} ORDER BY t.id'), {'table': table, **ids})
    # Cascades to the subconditions, plans, IEM terms, attributes, reports and submissions archived above.
    conn.execute(sa.text('DELETE FROM condition.conditions WHERE id IN :ids'), ids)


def apply_merge(conn, document_id=MERGE_DOCUMENT_ID):
    """Regroup the document's lettered conditions; return {letter: id of the group's live version}."""
    if conn.execute(sa.text('SELECT 1 FROM condition.conditions WHERE document_id = :doc AND created_by = :m '
                            'LIMIT 1'), {'doc': document_id, 'm': MARKER}).first():
        return {}
    conditions, top_subs, tree, amendments = _load(conn, document_id)
    base_rows = [c for c in conditions if c['amended_document_id'] is None]
    if not base_rows:
        return {}
    by_id = {c['id']: c for c in conditions}
    order = [a['amended_document_id'] for a in amendments]
    strays = {c['amended_document_id'] for c in conditions} - set(order) - {None}
    if strays:
        raise MergeError(f'Conditions belong to amendments the document does not list: {sorted(strays)}.')

    _check_nothing_else_depends(conn, list(by_id))
    state = _build_base(conn, document_id, base_rows, top_subs, by_id)
    for amended_document_id in order:
        rows = [c for c in conditions if c['amended_document_id'] == amended_document_id]
        if rows:
            _apply_amendment(conn, document_id, amended_document_id, rows, (top_subs, tree, by_id), state)
    _archive_and_delete(conn, list(by_id))
    return {letter: s['id'] for letter, s in state.items()}


def upgrade():
    apply_merge(op.get_bind())


def revert_merge(conn, document_id=MERGE_DOCUMENT_ID):
    """Undo apply_merge: delete the group versions it created and put the archived rows back.

    Deleting a group version cascades to its subconditions, plans, IEM terms, reports and attributes.
    The archived rows go back with their original ids, parents before children.
    """
    conn.execute(sa.text('DELETE FROM condition.conditions WHERE document_id = :doc AND created_by = :marker'),
                 {'doc': document_id, 'marker': MARKER})
    if conn.execute(sa.text('SELECT to_regclass(:name)'), {'name': ARCHIVE_TABLE}).scalar() is None:
        return
    for table in ARCHIVED_TABLES:
        conn.execute(sa.text(
            f'INSERT INTO condition.{table} SELECT (jsonb_populate_record(NULL::condition.{table}, row)).* '
            f'FROM {ARCHIVE_TABLE} WHERE table_name = :table ORDER BY id'), {'table': table})
    conn.execute(sa.text(f'DROP TABLE {ARCHIVE_TABLE}'))


def downgrade():
    revert_merge(op.get_bind())
