"""Relative search difficulty. The model never samples or changes the search stream.

Count each legal branch once. Shared ancestors and mutually exclusive mounts
are conditional choices, not independent rolls. A descriptor has no evidence
for correlations in the game's RNG.
The time bands are orientation only, never a probability or a countdown.
"""
from collections import defaultdict
from copy import deepcopy
from itertools import product
from math import prod

from .match import _LEGACY, _LEGACY_PATHS, EMPTY_GROUPS, NAMES, evidence, effective_rule
from .paint import PRIMARY, SECONDARY, OVERLAY, BASE

# SENTINELPROC stacks FIXED over OVERLAY over BASE. Layer 1 is opaque,
# layer 3 exposes only parts of BASE. The seed still has a primary swatch.
_OVERLAY_EFFECTS = {
    '1': ('1 · 固定哨兵橙', '固定橙棕色，完全盖住主漆'),
    '2': ('2 · 主色拼银灰', '银灰拼色，最显主漆，找白色或纯色首选'),
    '3': ('3 · 暗黑机甲', '黑灰为主，主漆仅影响局部细节'),
    '4': ('4 · 双色分区', '主漆与副漆分区显示'),
}
FIELDS = ('must', 'absentGroups', 'exclude')


def hard_count(rule):
    rule = effective_rule(rule)
    return sum(len(rule.get(k, ())) for k in FIELDS) + sum(
        group['mode'] != 'prefer' for group in rule.get('paint', ()))


def _level(fraction):
    # Reference rate: 117 candidate shapes after ecology filtering in 29.95 s
    # across three 767-address regions with two workers, including warm-up.
    # Bands correspond to about 5, 20 and 60 minutes at that one reference rate.
    if not fraction:
        return '存在冲突', '先处理冲突再开抽'
    for limit, label, hint in ((5, '轻松', '通常几分钟'), (20, '适中', '通常十余分钟'),
                               (60, '稀有', '可能要几十分钟到一小时')):
        if fraction * 4 * 60 * limit >= 1:
            return label, hint
    return '极难', '可能要几小时或更久'


class _Branches:
    """Project just the slots involved in semantic features once per catalogue.

    Each independent root has a small list of alternatives. All remaining
    attachments are evaluated by subtree sums only when constrained. No
    Cartesian product of complete ships is constructed.
    """
    def __init__(self, rows):
        self.rows = {p: r for p, r in rows.items() if r['kind'] == 'part'}
        self.options = {p: {o['optionId'] for o in r['options']} for p, r in self.rows.items()}
        self.children = defaultdict(list)
        self.profiles = {}
        self.events = {}
        self.root = {}
        alias = {}
        core = set()
        for p in self.rows:
            # A partial catalogue can use short paths. An alias is safe only
            # when every option unambiguously identifies the same native slot.
            names = {_LEGACY.get(oid) for oid in self.options[p]}
            if p in _LEGACY_PATHS:
                alias[p] = p
            elif len(names) == 1 and None not in names:
                alias[p] = next(iter(names))
        # The offline picker flattens some branches. Recover the parent only
        # when its native path and the exact mounting option are both known.
        originals = {name: p for p, name in alias.items()}
        for p, row in self.rows.items():
            required = row['requires']
            native = alias.get(p, p)
            if native != p and native.count('/') >= 2:
                owner, choice, _ = native.rsplit('/', 2)
                parent = originals.get(owner)
                if parent not in required and choice in self.options.get(parent, ()):
                    required = {**self.rows[parent]['requires'], parent: choice}
            if required:
                parent = max(required, key=len)
                self.children[parent, required[parent]].append(p)
                required = {**self.rows[parent]['requires'], **required}
                self.rows[p] = dict(row, requires=required)
            self.root[p] = next(iter(required), p)
            if p in alias:
                core.update((p, *required))

        def variants(path):
            if path not in core:
                yield {}, [path], 1
                return
            for oid in sorted(self.options[path]):
                groups = [variants(c) for c in self.children[path, oid]]
                for children in product(*groups):
                    selected = {path: oid}
                    free = []
                    weight = 1 / len(self.options[path])
                    for choices, other, scale in children:
                        selected.update(choices)
                        free.extend(other)
                        weight *= scale
                    yield selected, free, weight

        for root in dict.fromkeys(self.root.values()):
            paths = [p for p in self.rows if p in core and self.root[p] == root]
            subset = [dict(self.rows[p], path=alias.get(p, p),
                           requires={alias.get(k, k): v for k, v in self.rows[p]['requires'].items()})
                      for p in paths]
            profiles = self.profiles[root] = []
            for choices, free, scale in variants(root):
                # Use exactly the same physical occupancy and alternate mounts
                # as the real matcher, including V legs vs a lower wing.
                picks = [dict(path=alias.get(p, p), optionId=v) for p, v in choices.items()]
                facts = evidence({'selections': picks}, subset) if subset else {}
                for key in NAMES:
                    if facts.get(key) is not None:
                        self.events[key] = root, key
                for p in paths:
                    for prefix in ('slot:', 'empty:'):
                        self.events[prefix+p] = root, prefix+alias.get(p, p)
                profiles.append((choices, free, scale, facts))
        self.native = _LEGACY_PATHS <= self.rows.keys()
        # Freeze the topology before serving concurrent preview/check requests.
        self.children = dict(self.children)

    def fraction(self, conditions):
        allowed = {}
        semantic = defaultdict(list)
        for key, yes in conditions:
            if key in self.events:
                root, feature = self.events[key]
                semantic[root].append((feature, yes))
                continue
            if key.startswith('part:') and '=' in key:
                path, choice = key[5:].rsplit('=', 1)
                options = {choice}
            elif key.startswith(('slot:', 'empty:')):
                kind, path = key.split(':', 1)
                if path not in self.rows:
                    continue
                options = self.options[path] - set(self.rows[path]['emptyIds'])
                yes = yes == (kind == 'slot')
            else:
                continue
            if path not in self.rows:
                continue
            pool = allowed.setdefault(path, self.options[path].copy())
            if yes:
                pool.intersection_update(options)
                for parent, choice in self.rows[path]['requires'].items():
                    allowed.setdefault(parent, self.options[parent].copy()).intersection_update([choice])
            else:
                pool.difference_update(options)

        def subtree(path):
            choices = allowed.get(path, self.options[path])
            return sum(prod(subtree(c) for c in self.children.get((path, oid), ()))
                       for oid in sorted(choices)) / len(self.options[path])

        fraction = 1
        affected = {self.root[p] for p in allowed} | set(semantic)
        for root, variants in self.profiles.items():
            if root not in affected:
                continue
            total = 0
            for selected, free, scale, facts in variants:
                if any(p in allowed and v not in allowed[p] for p, v in selected.items()):
                    continue
                if any(facts.get(k) is not None and facts[k] != yes for k, yes in semantic[root]):
                    continue
                total += scale * prod(subtree(c) for c in free)
            fraction *= total
        return min(1, fraction)


class Guidance:
    def __init__(self, paths, labels, colour_paths):
        self.paths, self.labels = paths, labels
        self.colour_paths = colour_paths
        self.branches = _Branches(paths)
        self.paint = {p: {o['lockKey']: o['optionId'] for o in r['options']}
                      for p, r in paths.items() if r['kind'] == 'colour'}
        self.channels = {p: r['activeWhen'] for p, r in paths.items()
                         if r['kind'] == 'colour' and r.get('activeWhen')}
        # Avoid applying known texture descriptions to partial or changed catalogues.
        overlays = paths.get(OVERLAY, {}).get('options', ())
        self.overlay_effects = _OVERLAY_EFFECTS if (
            {o['optionId']: o.get('paintChannel') for o in overlays}
            == {'1': None, '2': None, '3': None, '4': SECONDARY}
            and self.channels.get(PRIMARY) == {BASE: ['1']}
            and self.channels.get(SECONDARY) == {OVERLAY: ['4']}
        ) else {}
        # Keep the raw activation conditions intact for preview and editing.
        # Search also accounts for paint hidden under opaque material layers.
        if self.overlay_effects and all(o.get('paintVisibility') for o in overlays):
            for path in (PRIMARY, SECONDARY):
                visible = [o['optionId'] for o in overlays if o['paintVisibility'][path] != '隐藏']
                self.channels[path] = {**self.channels[path], OVERLAY: visible}
        primary = set(self.paint.get(PRIMARY, {}).values())
        self.distinct = len(primary) > 1 and primary == set(self.paint.get(SECONDARY, {}).values())
        self.empty = {}
        for p, row in self.branches.rows.items():
            for oid in row['emptyIds']:
                for key in EMPTY_GROUPS.get(oid, ()):
                    self.empty.setdefault(key, 'empty:'+p)

    def _paint_limits(self, rule):
        # Direct locks are valid in old designs. A grouped paint key is
        # visible only if its material switch selects the right channel.
        pool = {p: set(opts.values()) for p, opts in self.paint.items()}
        constrained, locked = set(), set()
        for field in FIELDS:
            for key in rule[field]:
                path = self.colour_paths.get(key)
                if not path:
                    continue
                constrained.add(path)
                value = self.paint[path][key]
                if field == 'must':
                    locked.add(path)
                    pool[path].intersection_update([value])
                else:
                    pool[path].discard(value)
        groups = {}
        for group in rule.get('paint', ()):
            path = group['path']
            if group['mode'] == 'prefer' or path not in pool:
                continue
            constrained.add(path)
            groups[path] = group
            if group['mode'] == 'must':
                locked.add(path)
        for path, group in groups.items():
            if path not in self.channels:
                choices = {self.paint[path].get(k) for k in group['keys']}
                if group['mode'] == 'must':
                    pool[path].intersection_update(choices)
                else:
                    pool[path].difference_update(choices)

        return pool, constrained, locked, groups

    def _paint_advice(self, rule, pool, locked):
        # Keep eligibility independent of the one texture shown in the preview.
        # A secondary-paint rule can be changed later without editing overlays.
        allowed = sorted(pool.get(OVERLAY, ()))
        advice = dict(allowedOverlays=allowed, canExcludeOrange=False, orangeHint='')
        if not self.overlay_effects or PRIMARY not in locked or '1' not in allowed:
            return advice
        hint = '固定哨兵橙会完全盖住主漆，选中的主漆色号无法显示。'
        if allowed == ['1']:
            vetoes = set(rule['exclude'] + rule['absentGroups'])
            for g in rule.get('paint', ()):
                if g['path'] == OVERLAY and g['mode'] == 'exclude':
                    vetoes.update(g['keys'])
            if all(k in vetoes for k, v in self.paint[OVERLAY].items() if v != '1'):
                advice['orangeHint'] = hint + '请先放开一种非橙覆盖层。'
                return advice
            hint += '排除后将放开原来的覆盖层锁定。'
        elif '3' in allowed:
            hint += '暗黑机甲以黑灰为主。'
        advice.update(canExcludeOrange=True, orangeHint=hint)
        return advice

    def exclude_orange(self, rule):
        """Edit hard overlay eligibility only, retaining all unrelated vetoes and preferences."""
        pool, _, locked, _ = self._paint_limits(rule)
        if not self._paint_advice(rule, pool, locked)['canExcludeOrange']:
            return rule
        orange = next(k for k, v in self.paint[OVERLAY].items() if v == '1')
        out = deepcopy(rule)
        out['matchMode'] = 'constraints'
        out['must'] = [k for k in out['must'] if k != orange]
        out['prefer'] = [p for p in out['prefer'] if p['id'] != orange]
        groups = out.setdefault('paint', [])
        layer = next((g for g in groups if g['path'] == OVERLAY), None)
        if not layer:
            groups.append(dict(path=OVERLAY, keys=[orange], mode='exclude', weight=1))
        elif layer['mode'] == 'exclude':
            layer['keys'].append(orange)
        else:
            layer['keys'] = [k for k in layer['keys'] if k != orange]
            # An older direct lock may have narrowed a newer set to just
            # orange. Keep any alternatives that reappear after removing it.
            remaining = set(layer['keys']).difference(out['exclude'], out['absentGroups'])
            if not remaining:
                layer.update(mode='exclude', keys=[orange], weight=1)
            elif layer['mode'] == 'prefer':
                # v3 allows only one set per channel. A direct veto leaves the
                # other preferred overlays together as one weighted choice.
                out['exclude'].append(orange)
        return out

    def _colours(self, rule, costs, warnings, problems):
        pool, constrained, locked, groups = self._paint_limits(rule)
        advice = self._paint_advice(rule, pool, locked)
        if not constrained:
            return 1, advice
        if SECONDARY in locked:
            active = self.channels.get(SECONDARY, {}).get(OVERLAY)
            if active and pool.get(OVERLAY, set()) - set(active):
                if not pool[OVERLAY].intersection(active):
                    problems.append('选中的覆盖层都不显示副漆。放宽覆盖层或把副漆改成「最好有」。')
                else:
                    warnings.append('部分覆盖层不显示副漆。锁死副漆会更难出货，建议改成「最好有」。')

        if self.overlay_effects and locked.intersection((PRIMARY, OVERLAY)):
            visible = pool[OVERLAY]
            if SECONDARY in locked:
                visible = visible.intersection(self.channels[SECONDARY][OVERLAY])
            if PRIMARY in locked and visible and visible.isdisjoint(self.channels[PRIMARY].get(OVERLAY, visible)):
                problems.append('固定哨兵橙盖住主漆，无法命中主漆条件。请排除固定橙或放宽主漆。')
            elif '1' in visible and advice['orangeHint']:
                warnings.append(advice['orangeHint'])
            else:
                masked = [f'覆盖层 {i} {self.overlay_effects[i][1]}' for i in ('1', '3') if i in visible]
                if masked:
                    warnings.append('。'.join(masked) + '。想突出主漆，建议选择主色拼银灰。')

        # Each material switch is counted once, even if it gates several
        # channels. A disabled channel passes an exclusion but never a must.
        gated = self.channels.keys() & constrained
        switches = sorted({s for path in gated for s in self.channels[path] if s in pool})
        total = 0
        for values in product(*(sorted(pool[s]) for s in switches)):
            selected = dict(zip(switches, values))
            active = pool.copy()
            for p in gated:
                if any(selected.get(s) not in choices for s, choices in self.channels[p].items()):
                    # Hidden swatches never satisfy must. A veto against
                    # invisible paint leaves every native index available.
                    active[p] = set() if p in locked else set(self.paint[p].values())
                    continue
                if p not in groups:
                    continue
                group = groups[p]
                entries = {self.paint[p].get(k) for k in group['keys']}
                active[p] = pool[p] & entries if group['mode'] == 'must' else pool[p] - entries
            share = prod((1 if p in switches else len(options)) / len(self.paint[p])
                         for p, options in active.items())
            if share and self.distinct:
                # textures._palette advances past an already drawn index.
                # Do not infer equality from RGB rounded for the UI.
                a, b = active[PRIMARY], active[SECONDARY]
                n = len(self.paint[PRIMARY])
                share *= (1 - len(a & b) / (len(a) * len(b))) * n / (n - 1)
            total += share

        if not total and not problems:
            if PRIMARY in constrained and SECONDARY in constrained:
                problems.append('主漆和副漆没有能搭配的色号。请给其中一种漆多选几个颜色。')
            else:
                problems.append('涂装已没有可选组合。请检查覆盖层和排除的颜色。')
        names = [name for key, name in ((PRIMARY, '主漆'), (SECONDARY, '副漆'), (OVERLAY, '覆盖层'))
                 if key in locked]
        if len(names) >= 2 and total < 1 - 1e-10:
            costs.append((1 / total if total else float('inf'), '同时锁定' + '、'.join(names)))
        else:
            for p in self.paint:
                if p not in constrained:
                    continue
                n = len(self.paint[p])
                group = groups.get(p)
                count = len(pool[p])
                if group and p in self.channels:
                    count = len(group['keys']) if group['mode'] == 'must' else n - len(group['keys'])
                if 0 <= count < n and total < 1 - 1e-10:
                    title = {PRIMARY:'主漆', SECONDARY:'副漆', OVERLAY:'覆盖层'}.get(p, '涂装')
                    costs.append((n / max(1, count), f'{title}限选 {count}/{n}'))
        return min(1, total), advice

    def _label(self, key, yes):
        name = self.labels.get(key, '部件')
        if '_' in name or '=' in name or '/' in name:
            name = '部件'
        if not yes:
            name = (name+'留空') if key.startswith('slot:') else '不要'+name
        return name

    def _conditions(self, rule):
        return list(dict.fromkeys((k, field == 'must') for field in FIELDS for k in rule[field]
                                  if k in self.labels and k not in self.colour_paths))

    def assess(self, rule, errors):
        rule = effective_rule(rule)
        warnings, problems, costs = [], [], []
        fraction, paint = self._colours(rule, costs, warnings, problems)
        previous = 1
        prefix = []
        for key, yes in sorted(self._conditions(rule), key=lambda item: item[0].count('/')):
            prefix.append((key, yes))
            remaining = self.branches.fraction(prefix)
            if not remaining:
                # Reduce a failed conjunction to the incompatible terms.
                for term in prefix.copy():
                    trial = [t for t in prefix if t != term]
                    if not self.branches.fraction(trial):
                        prefix = trial
                titles = '、'.join(self._label(*t) for t in prefix[:3])
                problems.append(titles + '不能同时满足，请放宽其中一项。')
                break
            if remaining < previous - 1e-10:
                costs.append((previous / remaining, self._label(key, yes)))
            previous = remaining
        if errors and not problems:
            problems.append('有条件相互矛盾或已失效，请在总览中检查。')
        count = hard_count(rule)
        if count > 5:
            warnings.append(f'已锁定 {count} 项。建议只留 3～5 项，把小部件改成「最好有」。')
        level, estimate = _level(0 if problems else fraction * previous)
        factors = list(dict.fromkeys(label for _, label in sorted(costs, key=lambda x: -x[0])))
        return dict(level=level, estimate=estimate, hardCount=count, factors=factors[:3], paint=paint,
                    warnings=warnings, notes=[], conflicts=problems, canRelax=rule != self.relax(rule))

    def _priority(self, key):
        if key in ('wing.lowerSurface', 'wing.upperSurface') or self.colour_paths.get(key) == PRIMARY:
            return 0
        if key in ('landing.basic', 'landing.tank', 'slot.lowerV', 'wing.longFlipWithFin'):
            return 1
        if key == 'skirt.heavy':
            return 2
        if key.startswith(('slot:', 'part:')):
            path = key[5:].rsplit('=', 1)[0]
            row = self.paths.get(path, {})
            name = row.get('id', path.rsplit('/', 1)[-1])
            if name in ('wing', '_WINGS_'):
                return 0
            if name == '_CARRIAGE_' and path.split('/').count(name) > 1:
                return 3  # Individual bracket, not the main support.
            if name in ('upper', 'lower', 'blade', '_WINGSO_', '_WINGSU_', '_WINGS1_', '_WINGS1B_',
                        '_WINGS1C_', '_WINGS1H_', '_NWTOP_', '_NWBOT_', '_TRUNKTOP_', '_TRUNKBOT_',
                        '_CARRIAGE_'):
                return 0
            if name in ('pit', '_PIT_', 'skirt', '_SKIRT_'):
                return 2
        return 3

    def relax(self, rule):
        """Soften existing locks only. Never promote previews or change a veto."""
        rule = effective_rule(rule)
        out = deepcopy(rule)
        preferences = {p['id'] for p in out['prefer']}
        # Exclusions are deliberate vetoes. Never invert them into preferences.
        remaining = 5 - len(rule['exclude']) - sum(g['mode'] == 'exclude' for g in rule.get('paint', ()))
        for group in out.get('paint', ()):
            if group['mode'] == 'must':
                if group['path'] == PRIMARY:
                    remaining -= 1
                else:
                    group['mode'] = 'prefer'
        terms = dict.fromkeys((k, field == 'must') for field in ('must', 'absentGroups') for k in rule[field])
        kept = [(k, False) for k in dict.fromkeys(rule['exclude'])]
        demoted = set()
        for key, yes in sorted(terms, key=lambda item: self._priority(item[0])):
            soft = key if yes else ('empty:'+key[5:] if key.startswith('slot:') else self.empty.get(key))
            priority = self._priority(key)
            important = priority == 0 or (priority <= 2 and remaining > 0)
            if not soft or (important and self.branches.fraction(kept + [(key, yes)])):
                kept.append((key, yes))
                remaining -= 1
                continue
            demoted.add((key, yes))
            if soft not in preferences:
                out['prefer'].append(dict(id=soft, weight=1))
                preferences.add(soft)
        for field in ('must', 'absentGroups'):
            out[field] = [k for k in rule[field] if (k, field == 'must') not in demoted]
        if out != rule:
            out['matchMode'] = 'constraints'
        return out
