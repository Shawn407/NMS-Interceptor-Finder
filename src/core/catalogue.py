"""Expand an adapter's descriptor graph without assuming a vocabulary of parts."""
from copy import deepcopy


def _segment(value):
    if (not isinstance(value, str) or not value.strip() or value in ('.', '..')
            or '/' in value or '\\' in value):
        raise ValueError(f'无效目录标识 {value!r}')
    return value


def _colour(option, path):
    regions = option.get('regions')
    if (not isinstance(regions, list) or not regions
            or not all(isinstance(r, str) and r for r in regions)):
        raise ValueError(f'{path} 缺少实际作用区域')
    # A texture or overlay can be selected directly without a palette lookup.
    if option.get('materialOnly') is True and 'palette' not in option:
        return
    if (not all(isinstance(option.get(k), str) and option[k] for k in ('palette', 'channel'))
            or type(option.get('index')) is not int or option['index'] < 0):
        raise ValueError(f'{path} 色板、通道或索引无效')


def expand(tree):
    """Flatten roots, resolving shared definitions separately at each parent."""
    definitions = tree.get('definitions', {})
    rows = []
    seen = set()

    def visit(nodes, prefix, parents, refs):
        if not isinstance(nodes, list):
            raise ValueError(f'{prefix} 子分支格式错误')
        for node in nodes:
            if not isinstance(node, dict):
                raise ValueError(f'{prefix} 无效节点')
            if 'ref' in node:
                ref = _segment(node['ref'])
                if ref in refs or ref not in definitions:
                    raise ValueError(f'{prefix} 循环引用或引用缺失 {ref}')
                visit([definitions[ref]], prefix, parents, refs | {ref})
                continue
            path = prefix + _segment(node.get('id'))
            kind = node.get('kind', 'part')
            options = node.get('options')
            if (kind not in ('part', 'colour') or path in seen
                    or not isinstance(options, list) or not options):
                raise ValueError(f'{path} 重复路径、未知类型或缺少选项')
            seen.add(path)
            entries = []
            identifiers = set()
            row = {k: deepcopy(v) for k, v in node.items() if k != 'options'}
            if not isinstance(row.get('name'),str) or not row['name'].strip():
                row['name']=node['id']
            row.update(path=path, kind=kind, options=entries, requires=parents.copy())
            rows.append(row)
            for option in options:
                if not isinstance(option, dict):
                    raise ValueError(f'{path} 选项格式错误')
                key = _segment(option.get('optionId'))
                if key in identifiers or type(option.get('empty', False)) is not bool:
                    raise ValueError(f'{path} 选项重复或空位格式错误 {key}')
                identifiers.add(key)
                if kind == 'colour' and not option.get('empty'):
                    _colour(option, path)
                entries.append({k: deepcopy(v) for k, v in option.items() if k != 'children'})
                visit(option.get('children', []), f'{path}/{key}/', {**parents, path: key}, refs)

    visit(tree.get('roots'), '', {}, set())
    return rows


def available(rows, selected):
    """Return slots reachable with a partial {path: optionId} selection."""
    return [row for row in rows
            if all(selected.get(path) == key for path, key in row['requires'].items())]


def editable(row,selected):
    return all(selected.get(path) in options for path,options in row.get('activeWhen',{}).items())


def invalid(rows, selected):
    """List unreachable paths and obsolete options, preserving the original choices."""
    legal = {row['path']: {o['optionId'] for o in row['options']}
             for row in available(rows, selected)}
    return [p for p, value in selected.items() if value not in legal.get(p, ())]
