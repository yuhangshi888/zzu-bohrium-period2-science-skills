"""Apply an exact local text edit across nested editable SVG spans."""
from collections import defaultdict
from difflib import SequenceMatcher
import re


SVG = 'http://www.w3.org/2000/svg'


def slots(node):
    if node.text is not None:
        yield node, 'text', node.text
    for child in node:
        if child.tag != f'{{{SVG}}}tspan':
            raise ValueError('This label contains a non-tspan element. Select an editable tspan by id.')
        yield from slots(child)
        if child.tail is not None:
            yield child, 'tail', child.tail


def fragment_edit(target, specification):
    if not isinstance(specification, dict) or set(specification) - {'old', 'new', 'occurrence'}:
        raise ValueError('Choose the exact old and new fragment, optionally with an occurrence number')
    old, new = specification.get('old'), specification.get('new')
    if not isinstance(old, str) or not old or not isinstance(new, str):
        raise ValueError('The previous fragment must be nonempty text and the replacement must be text')
    if old == new:
        raise ValueError('The replacement has no effect')
    parts = list(slots(target))
    original = ''.join(part[2] for part in parts)
    matches = [match.start() for match in re.finditer(f'(?={re.escape(old)})', original)]
    occurrence = specification.get('occurrence')
    if occurrence is None:
        if len(matches) != 1:
            raise ValueError(f'Expected one old fragment in the verified label, found {len(matches)}')
        start = matches[0]
    elif type(occurrence) is int and 1 <= occurrence <= len(matches):
        start = matches[occurrence - 1]
    else:
        raise ValueError(f'The verified label contains {len(matches)} occurrence(s)')
    if len(new) != len(old):
        positional_attrs = ('x', 'y', 'dx', 'dy', 'rotate')
        if any(len(re.split(r'[\s,]+', str(item.get(name, '')).strip())) > 1
               for item in target.iter() for name in positional_attrs):
            raise ValueError('Length-changing edits of per-character coordinates require explicit span edits')

    offsets = []
    position = 0
    for _, _, text in parts:
        offsets.append((position, position + len(text)))
        position += len(text)

    changes = defaultdict(list)
    for action, a, b, c, d in SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
        if action == 'equal':
            continue
        left, right = start + a, start + b
        replacement = new[c:d]
        if left == right:
            anchor = left - 1 if left > start else left
            index, offset = next((i, lo) for i, (lo, hi) in enumerate(offsets) if lo <= anchor < hi)
            changes[index].append((left - offset, left - offset, replacement))
            continue
        overlap = [(i, max(left, lo) - lo, min(right, hi) - lo)
                   for i, (lo, hi) in enumerate(offsets) if max(left, lo) < min(right, hi)]
        for j, (i, lo, hi) in enumerate(overlap):
            # Put the replacement in the affected spans. Surplus text follows
            # the final affected span, while unchanged characters keep their style.
            count = len(replacement) if j + 1 == len(overlap) else hi - lo
            changes[i].append((lo, hi, replacement[:count]))
            replacement = replacement[count:]

    for index, operations in changes.items():
        node, key, value = parts[index]
        for a, b, text in sorted(operations, key=lambda item: (item[0], item[1]), reverse=True):
            value = value[:a] + text + value[b:]
        setattr(node, key, value)
    expected = original[:start] + new + original[start + len(old):]
    if ''.join(target.itertext()) != expected:
        raise ValueError('The text after editing does not match the requested label')
    return original, expected, len(changes)
