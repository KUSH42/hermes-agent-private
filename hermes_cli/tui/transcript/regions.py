"""Controller-owned, charged reasoning runs over one selected descriptor page."""
from __future__ import annotations

from collections import OrderedDict
import logging

from .policy import FORMAT_VERSION, encoded_size
from .replay import ReasoningRegion, REASONING_CONTINUED, historical_factory, projected_widget_count
from .resources import CapacityError
from .snapshot import ReasoningSourceTarget
from .store import Page, SegmentCursor, StaleArchiveRead
from ..services.transcript import _ArchiveTraceFilter

_log = logging.getLogger(__name__)
_log.addFilter(_ArchiveTraceFilter())


class ReasoningRegions:
    """Stage complete passive runs before changing any visible region ownership."""

    def __init__(self, window):
        self.window = window
        self.regions = {}
        self.entry_ids = set()
        self.local_choices = {}
        self.activated = None
        # Row use and budget truncation of the last published pass, for the window's row budget.
        self.rows = 0
        self.budget_dropped = False

    def choice_key(self, root):
        return (root['source_session_id'], root['entry_id'])

    def effective(self, root):
        return self.window.local_collapse.get(self.choice_key(root),
            bool(root['metadata'].get('user_collapse_override')))

    @staticmethod
    def valid_root(root, descriptor):
        """SR-1: a run root must belong to the selected capture and format."""
        return (root is not None and root['kind'] == 'reasoning'
                and root['metadata'].get('channel') == 'reasoning'
                and root['format_version'] <= FORMAT_VERSION
                and root['capture_id'] == descriptor['capture_id'])

    def toggle(self, region):
        window, service, root = self.window, self.window.service, region.root
        if (window.closed or region.generation != service.generation or root is None
                or root['source_session_id'] != service.store.session_id):
            return
        key = self.choice_key(root)
        view_local = root['capture_id'] != service.capture_id and not root['sealed']
        if view_local and key not in self.local_choices:
            try:
                if len(self.local_choices) >= window.policy.metadata_cache_entries:
                    raise CapacityError('Retained reasoning choices reached capacity')
                size = max(encoded_size((key, value)) for value in (False, True))
                self.local_choices[key] = window.ledger.reserve('reasoning-local-choice', size, metadata=1)
            except CapacityError:
                _log.debug('Reasoning choice capacity preserves prior choices', exc_info=True)
                window._capacity()
                return
        collapsed = not region.collapsed
        window.local_collapse[key] = collapsed
        window.geometry_root_changed(key, collapsed)
        self.activated = region.key
        for current in self.regions.values():
            if current.root is not None and self.choice_key(current.root) == key:
                current.set_collapsed(collapsed)
        if not view_local:
            service.defer(service.update_overrides, root['entry_id'], None, collapsed)
        window.schedule()

    def rollback(self, key, collapsed):
        self.window.local_collapse.pop(key, None)
        self.window.geometry_root_changed(key, collapsed)
        for region in self.regions.values():
            if region.root is not None and self.choice_key(region.root) == key:
                region.set_collapsed(collapsed)
                if region.key == self.activated:
                    for button in region.query('.history-reasoning-toggle'):
                        button.focus(scroll_visible=False)

    def pending_override(self):
        return any(isinstance(key, tuple) and key not in self.local_choices
                   for key in self.window.local_collapse)

    def pinned(self, view):
        return any(region in view.ancestors and region.key != self.activated
                   and self.window.service.pinned(region) for region in self.regions.values())

    async def _groups(self, descriptors, token, valid, charges):
        window, store = self.window, self.window.service.store
        selected = {(item['source_session_id'], item['entry_id']): item for item in descriptors}
        roots, groups, ordinals = {}, [], {}
        previous = None
        for descriptor in sorted(descriptors, key=lambda item: item['_mount_order_key']):
            if descriptor['metadata'].get('channel') != 'reasoning':
                if (not descriptor['current_revision'] and previous is not None
                        and previous[0] == (descriptor['source_session_id'], descriptor.get('parent_entry_id'))):
                    # The parser can reserve an unused child before entering bounded fallback.
                    # It has no published content and does not split its own root's run.
                    groups[-1]['descriptors'].append(descriptor)
                    continue
                previous = None
                continue
            sid = descriptor['source_session_id']
            root_id = (descriptor['entry_id'] if descriptor['kind'] == 'reasoning'
                       else descriptor.get('parent_entry_id'))
            identity = (sid, root_id)
            if identity not in roots:
                root = selected.get(identity)
                if root is None and root_id is not None:
                    def lookup(limit, identity=identity):
                        root = store.lookup_entry(store.session_id, identity[1],
                            source_session_id=identity[0], token=token)
                        return Page((root,) if root is not None else ())
                    try:
                        page, charge = await window._read(lookup, metadata=1)
                        charges.append(charge)
                    except (CapacityError, StaleArchiveRead):
                        raise
                    except Exception:
                        _log.exception('Reasoning root metadata unavailable')
                        page = Page()
                    if not valid():
                        return []
                    root = page.records[0] if page.records else None
                if root is not None and not self.valid_root(root, descriptor):
                    root = None
                roots[identity] = root
            root = roots[identity]
            # Fixed tool panels keep their parent and sibling order. Only passive runs split.
            host, _header = window.host_for(descriptor, reasoning=False)
            boundaries = tuple(window._entry_order(child) for child in host.children
                if type(child).__name__ in ('ToolPanel', 'SubAgentPanel')
                and window._entry_order(child) is not None
                and window._entry_order(child) < descriptor['_mount_order_key']) if host is not None else ()
            run = (identity, descriptor.get('turn_id'), boundaries)
            if previous != run:
                ordinal = ordinals.get(run, 0)
                ordinals[run] = ordinal + 1
                groups.append(dict(key=(run, ordinal), descriptors=[], root=root, target=None))
            groups[-1]['descriptors'].append(descriptor)
            previous = run
        for group in groups:
            root = group['root']
            if root is None:
                group.update(title='Reasoning (incomplete)', collapsed=False)
                continue
            key = self.choice_key(root)
            if (key not in self.local_choices and key in window.local_collapse
                    and window.local_collapse[key] == bool(root['metadata'].get('user_collapse_override'))):
                window.local_collapse.pop(key)
            group['collapsed'] = self.effective(root)
            group['title'] = (root['metadata'].get('title', 'Reasoning')
                if group['descriptors'][0]['entry_id'] == root['entry_id']
                else REASONING_CONTINUED)
            reference = group['descriptors'][0]['entry_id']
            def resolve(limit, root=root, reference=reference):
                target = store.reasoning_target(root['entry_id'], root['source_session_id'], reference, token)
                return Page((target,) if target is not None else ())
            try:
                page, charge = await window._read(resolve, metadata=1)
                charges.append(charge)
            except (CapacityError, StaleArchiveRead):
                raise
            except Exception:
                _log.exception('Reasoning source target unavailable')
                page = Page()
            if not valid():
                return []
            if page.records:
                group['target'] = ReasoningSourceTarget(**page.records[0])
        return groups

    async def _stage(self, group, valid, remaining, backward):
        window = self.window
        descriptors, root = group['descriptors'], group['root']
        owned = root is not None and root['source_session_id'] == window.service.store.session_id
        charge = window.ledger.reserve('reasoning-region',
            encoded_size(root) + encoded_size(group['key']) + encoded_size(group['target'].__dict__ if group['target'] else None),
            widgets=projected_widget_count(descriptors[0], (), header=owned, reasoning_region=True), metadata=1)
        region = ReasoningRegion(window, group['key'], descriptors[0], root, group['title'],
                                 group['collapsed'], group['target'])
        region.owned.append(charge)
        region.display = False
        try:
            await window._prepare_turn(descriptors[0], valid)
            host, _header = window.host_for(descriptors[0], reasoning=False)
            if host is None or not valid():
                return region, remaining
            await window._mount_ordered(host, region, descriptors[0])
            loaded = []
            bodies = descriptors[:1] if region.collapsed else list(reversed(descriptors)) if backward else descriptors
            for descriptor in bodies:
                if not valid():
                    return region, remaining
                if remaining <= 0 and loaded:
                    region.budget_dropped = True
                    break
                entry, revision = descriptor['entry_id'], descriptor['current_revision']
                if not revision:
                    continue
                body_store = window.service.store.for_session(descriptor['source_session_id'])
                target = window.segment_target
                selected = window.selected_descriptor
                target_matches = (target and target[0] == entry and (selected is None
                    or window.entry_key(selected) == window.entry_key(descriptor)))
                cursor = SegmentCursor(entry, revision, target[1]) if target_matches else None
                direction = target[2] if cursor and len(target) > 2 else 'backward' if backward and cursor is None else 'forward'
                if cursor is None and not window._live_request:
                    old = self.regions.get(group['key'])
                    previous = old.entries.get(window.entry_key(descriptor)) if old is not None else None
                    if (previous is not None and previous[0].descriptor['current_revision'] == revision
                            and previous[0].segments):
                        cursor = SegmentCursor(entry, revision, previous[0].segments[0]['segment_seq'])
                        direction = 'forward'
                reading = window._reading_anchor
                anchor = reading[0] if reading is not None else None
                if (cursor is None and anchor is not None and anchor.entry_id == entry
                        and (anchor.source_session_id is None
                             or anchor.source_session_id == descriptor['source_session_id'])
                        and anchor.source_id is not None and not window._live_request):
                    def locate(limit):
                        position = body_store.locate_segment(entry, revision, anchor.source_id, anchor.source_byte_offset)
                        return Page(({'segment_seq': position},))
                    page, location_charge = await window._read(locate, metadata=1)
                    try:
                        position = page.records[0]['segment_seq']
                        if position is not None:
                            cursor, direction = SegmentCursor(entry, revision, position), 'forward'
                    finally:
                        location_charge.release()
                collapsed = (region.collapsed or window.local_collapse.get(window.entry_key(descriptor),
                    bool(descriptor['metadata'].get('user_collapse_override'))))
                if collapsed:
                    page, body_charge = Page(), window.ledger.reserve('reasoning-collapsed-body')
                else:
                    def read(limit):
                        return body_store.read_segments(entry, revision, cursor, limit, direction=direction)
                    page, body_charge = await window._read(read, metadata=1)
                region.owned.append(body_charge)
                if page.status != 'ok':
                    raise RuntimeError('Reasoning body unavailable')
                segments, rows = [], 0
                for segment in page.records:
                    segments.append(segment)
                    rows += max(1, segment['logical_rows'],
                        (len(segment['text']) + max(1, window.panel.content_size.width) - 1)
                        // max(1, window.panel.content_size.width))
                    if rows >= max(1, remaining):
                        break
                loaded.append((descriptor, sorted(segments, key=lambda item: item['segment_seq']), body_charge, collapsed))
                remaining -= rows + 1
            previous_fallback = False
            for descriptor, segments, body_charge, collapsed in sorted(loaded, key=lambda item: item[0]['entry_seq']):
                count = projected_widget_count(descriptor, segments, header=False, controller=window,
                    collapsed=collapsed, previous_fallback=previous_fallback)
                widgets = window.ledger.reserve('history-widgets:' + descriptor['entry_id'],
                    encoded_size(descriptor), widgets=count)
                region.owned.append(widgets)
                view = historical_factory(descriptor, segments, header=False, controller=window,
                    collapsed=collapsed, staged=True, previous_fallback=previous_fallback)
                if segments:
                    previous_fallback = bool(segments[-1].get('continuation', {}).get('formatting_fallback'))
                region.entries[window.entry_key(descriptor)] = (view, (widgets, body_charge))
                await region.mount(view)
                view.display = not region.collapsed
            # Paragraph spacing must be present in the first published layout.
            window._order_children(region)
            return region, remaining
        except BaseException:
            await window._shield(window._dispose(region, tuple(region.owned)))
            raise

    async def reconcile(self, descriptors, token, valid, *, backward, row_budget):
        window = self.window
        charges, staged = [], []
        committed = False
        try:
            groups = await self._groups(descriptors, token, valid, charges)
            if not valid():
                return False
            ids = {window.entry_key(item) for group in groups for item in group['descriptors']}
            publication = window._seek_publication
            if (publication is not None and not publication.published
                    and window.entry_key(window.selected_descriptor) not in ids):
                self.entry_ids, self.rows, self.budget_dropped = ids, 0, False
                return True  # The non-reasoning target owns publication and releases the retained viewport.
            desired = {}
            remaining = row_budget
            for group in reversed(groups) if backward else groups:
                signature = (tuple((item['entry_id'], item['current_revision'], item['metadata'])
                    for item in group['descriptors']), group['collapsed'], group['title'], window.segment_target)
                old = self.regions.get(group['key'])
                if (old is not None and old.signature == signature
                        and all(window.views.get(entry) is view and view.is_attached
                                for entry, (view, _owned) in old.entries.items())):
                    old.copy_target = group['target']
                    desired[group['key']] = old
                    remaining -= sum(max(1, view.size.height) for view, _owned in old.entries.values())
                    continue
                if old is not None and window.service.pinned(old) and group['key'] != self.activated:
                    raise CapacityError('Reasoning interaction pins the current region')
                region, remaining = await self._stage(group, valid, remaining, backward)
                staged.append(region)
                if not region.is_attached or not valid():
                    return False
                region.signature = signature
                desired[group['key']] = region
            replaced = [region for key, region in self.regions.items() if desired.get(key) is not region]
            if not valid() or not await window._paint_checkpoint():
                return False
            if any(window.service.pinned(region) and region.key != self.activated for region in replaced):
                raise CapacityError('Reasoning interaction pins the current page')
            if not valid():
                return False
            if window._requested_anchor and publication is not None and not publication.published:
                target = next((view for region in desired.values() for entry, (view, _charges) in region.entries.items()
                               if entry == window.entry_key(window.selected_descriptor)), None)
                if target is None or not await window._prepare_target_publication(target, valid):
                    return False
                window._commit_target_publication(valid)
            focused = window.panel.app.focused
            focus = next(((region.key, 'history-reasoning-toggle' if focused.has_class('history-reasoning-toggle')
                          else 'history-reasoning-copy') for region in replaced
                          if focused is not None and focused in region.walk_children()
                          and (focused.has_class('history-reasoning-toggle') or focused.has_class('history-reasoning-copy'))), None)
            with window._geometry_update(*replaced, *staged):
                for region in replaced:
                    region.display = False
                    for entry, (view, _owned) in region.entries.items():
                        if window.views.get(entry) is view:
                            window.views.pop(entry)
                            window.reservations.pop(entry)
                for region in staged:
                    region.display = True
                    for entry, (view, owned) in region.entries.items():
                        view.activate()
                        window.views[entry], window.reservations[entry] = view, owned
                        window._release_painted_tail_for_view(view)
                self.regions, self.entry_ids = desired, ids
                self.rows = row_budget - remaining
                self.budget_dropped = any(region.budget_dropped for region in desired.values())
                window.views = OrderedDict(sorted(window.views.items(), key=lambda item: item[1].descriptor['entry_seq']))
                for region in replaced:
                    # Entry charges move to the retirement record; active entries keep their own pair.
                    window.pending_retirements.append([(region, tuple(region.owned))])
                committed = True
            if focus is not None and focus[0] in desired:
                for button in desired[focus[0]].query('.' + focus[1]):
                    button.focus(scroll_visible=False)
            await window.retire_pending()
            return True
        except StaleArchiveRead:  # il-ex-1-exempt: Stale candidates are discarded before publication and retried by the owner.
            # A receipt retires the whole candidate page before its ownership can publish.
            window.pending = True
            return False
        except CapacityError:
            _log.debug('Reasoning region admission preserves the current viewport', exc_info=True)
            window._capacity()
            return False
        finally:
            if not committed:
                for region in staged:
                    await window._shield(window._dispose(region, tuple(region.owned)))
            for charge in charges:
                charge.release()

    async def clean_empty(self):
        for key, region in tuple(self.regions.items()):
            if any(self.window.views.get(entry) is view for entry, (view, _owned) in region.entries.items()):
                continue
            if self.window._retained(region) or self.window.service.pinned(region):
                continue
            self.regions.pop(key)
            # _drop releases entry charges; the region retains only its own reservation.
            await self.window._shield(self.window._dispose(region, tuple(region.owned)))

    def forget(self, entry, view):
        for region in self.regions.values():
            current = region.entries.get(entry)
            if current is not None and current[0] is view:
                region.entries.pop(entry)
                region.signature = None
                # Reservation is a dataclass: equal sibling charges must not match by value.
                region.owned[:] = [owned for owned in region.owned
                                   if not any(owned is charge for charge in current[1])]
                break

    def close(self):
        for region in self.regions.values():
            for charge in region.owned:
                charge.release()
        self.regions.clear()
        for charge in self.local_choices.values():
            charge.release()
        self.local_choices.clear()
        self.entry_ids.clear()
