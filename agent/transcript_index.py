"""SessionDB's rebuildable selected-order index and bounded build transactions."""
from __future__ import annotations

import json
import logging
import sqlite3
import time

from hermes_cli.tui.transcript.geometry import GeometryHint, GeometryHints
from hermes_cli.tui.transcript.policy import POLICY, canonical_json, encoded_size

_log = logging.getLogger(__name__)

ORDER_SCHEMA = """
CREATE TABLE IF NOT EXISTS ui_order_state (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL, phase TEXT NOT NULL,
    watermark INTEGER NOT NULL, frozen INTEGER NOT NULL, maximum INTEGER NOT NULL,
    depth INTEGER NOT NULL DEFAULT 0, entry_cursor INTEGER NOT NULL DEFAULT 0,
    segment_cursor INTEGER NOT NULL DEFAULT -1,
    segment_count INTEGER NOT NULL DEFAULT 0, segment_rows INTEGER NOT NULL DEFAULT 0,
    entries INTEGER NOT NULL DEFAULT 0, logical_rows INTEGER NOT NULL DEFAULT 0,
    replay_commit INTEGER NOT NULL DEFAULT 0, replay_ordinal INTEGER NOT NULL DEFAULT -1
);
CREATE TABLE IF NOT EXISTS ui_order_lineage (
    viewing_session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL, depth INTEGER NOT NULL,
    source_session TEXT NOT NULL, cutoff INTEGER,
    PRIMARY KEY(viewing_session,generation,depth),
    UNIQUE(viewing_session,generation,source_session)
);
CREATE TABLE IF NOT EXISTS ui_order_entries (
    viewing_session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL, view_sequence INTEGER NOT NULL,
    source_session TEXT NOT NULL, entry_id TEXT NOT NULL,
    revision INTEGER NOT NULL, logical_rows INTEGER NOT NULL, descriptor TEXT NOT NULL,
    PRIMARY KEY(viewing_session,generation,view_sequence),
    UNIQUE(viewing_session,generation,source_session,entry_id)
);
CREATE INDEX IF NOT EXISTS idx_ui_order_identity
    ON ui_order_entries(viewing_session,generation,entry_id,source_session);
CREATE TABLE IF NOT EXISTS ui_order_events (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    commit_seq INTEGER NOT NULL, ordinal INTEGER NOT NULL, capture_id TEXT NOT NULL,
    entry_id TEXT NOT NULL, previous_revision INTEGER, new_revision INTEGER NOT NULL,
    PRIMARY KEY(session_id,commit_seq,ordinal)
);
CREATE INDEX IF NOT EXISTS idx_ui_order_event_entry
    ON ui_order_events(session_id,entry_id,commit_seq,ordinal);
CREATE INDEX IF NOT EXISTS idx_ui_revision_commit
    ON ui_revisions(session_id,entry_id,commit_seq DESC,revision DESC);
CREATE TABLE IF NOT EXISTS ui_revision_geometry (
    session_id TEXT NOT NULL, entry_id TEXT NOT NULL, revision INTEGER NOT NULL,
    segment_count INTEGER NOT NULL, logical_rows INTEGER NOT NULL,
    PRIMARY KEY(session_id,entry_id,revision),
    FOREIGN KEY(session_id,entry_id,revision) REFERENCES ui_revisions ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS ui_geometry_hints_v1 (
    session_id TEXT NOT NULL, entry_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision >= 1),
    profile_key TEXT NOT NULL CHECK(length(profile_key) = 64),
    collapsed INTEGER NOT NULL CHECK(collapsed IN (0, 1)),
    rows INTEGER NOT NULL CHECK(rows >= 0),
    logical_rows INTEGER NOT NULL CHECK(logical_rows >= 0),
    written INTEGER NOT NULL,
    PRIMARY KEY(session_id,entry_id,revision,profile_key,collapsed),
    FOREIGN KEY(session_id,entry_id,revision) REFERENCES ui_revisions ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_ui_geometry_hint_written ON ui_geometry_hints_v1(written);
CREATE TRIGGER IF NOT EXISTS ui_geometry_revision AFTER INSERT ON ui_revisions BEGIN
    INSERT INTO ui_revision_geometry VALUES(new.session_id,new.entry_id,new.revision,0,0);
END;
CREATE TRIGGER IF NOT EXISTS ui_geometry_replace BEFORE INSERT ON ui_revision_segments BEGIN
    UPDATE ui_revision_geometry SET segment_count=segment_count-1,
      logical_rows=logical_rows-COALESCE((SELECT CASE WHEN s.text='' THEN 0 ELSE s.logical_rows END
        FROM ui_revision_segments r JOIN ui_segments s USING(session_id,entry_id,segment_id)
        WHERE r.session_id=new.session_id AND r.entry_id=new.entry_id
        AND r.revision=new.revision AND r.segment_seq=new.segment_seq),0)
    WHERE session_id=new.session_id AND entry_id=new.entry_id AND revision=new.revision
      AND EXISTS(SELECT 1 FROM ui_revision_segments WHERE session_id=new.session_id
        AND entry_id=new.entry_id AND revision=new.revision AND segment_seq=new.segment_seq);
END;
CREATE TRIGGER IF NOT EXISTS ui_geometry_segment AFTER INSERT ON ui_revision_segments BEGIN
    UPDATE ui_revision_geometry SET segment_count=segment_count+1,
      logical_rows=logical_rows+(SELECT CASE WHEN text='' THEN 0 ELSE logical_rows END
        FROM ui_segments WHERE session_id=new.session_id AND entry_id=new.entry_id
        AND segment_id=new.segment_id)
    WHERE session_id=new.session_id AND entry_id=new.entry_id AND revision=new.revision;
END;
CREATE TRIGGER IF NOT EXISTS ui_geometry_delete AFTER DELETE ON ui_revision_segments BEGIN
    UPDATE ui_revision_geometry SET segment_count=segment_count-1,
      logical_rows=logical_rows-COALESCE((SELECT CASE WHEN text='' THEN 0 ELSE logical_rows END
        FROM ui_segments WHERE session_id=old.session_id AND entry_id=old.entry_id
        AND segment_id=old.segment_id),0)
    WHERE session_id=old.session_id AND entry_id=old.entry_id AND revision=old.revision;
END;
"""


class ArchivePreparing(RuntimeError):
    """The requested session has no current complete derived generation."""


class StaleArchiveRead(RuntimeError):
    """A receipt or generation change invalidates the complete navigation read."""


class TranscriptIndex:
    """Query methods mixed into SessionDB; its lock and transaction owner apply."""

    _geometry_writes_disabled = False

    def transcript_geometry_hints(self, keys, byte_limit, policy=POLICY):
        """Read one bounded set of hints; invalid disposable rows become delete keys."""
        if (len(keys) > policy.page_entries or type(byte_limit) is not int
                or not 0 <= byte_limit <= policy.read_page_bytes):
            raise ValueError('Invalid geometry hint read bounds')
        result = GeometryHints()
        with self._lock:
            for key in keys:
                row = self._conn.execute(
                    'SELECT rows,logical_rows,written FROM ui_geometry_hints_v1 '
                    'WHERE session_id=? AND entry_id=? AND revision=? AND profile_key=? AND collapsed=?',
                    key.values).fetchone()
                if row is None:
                    continue
                try:
                    hint = GeometryHint(key, row['rows'], row['logical_rows'])
                    if type(row['written']) is not int:
                        raise ValueError('Invalid geometry write order')
                except (ValueError, TypeError):
                    # A corrupt cache row is disposable; the window queues a bounded delete.
                    candidate = GeometryHints(result.hints, (*result.corrupt, key))
                else:
                    candidate = GeometryHints((*result.hints, hint), result.corrupt)
                if candidate.byte_size <= byte_limit:
                    result = candidate
        return result

    def transcript_write_geometry_hints(self, changes, policy=POLICY):
        """Write cache batches without stopping source admission on a cache error."""
        if self._geometry_writes_disabled:
            return False

        def write(conn):
            if self._geometry_writes_disabled:
                return False
            if len(changes) > policy.page_entries:
                raise ValueError('Geometry writes exceed one page')
            written = conn.execute('SELECT COALESCE(MAX(written),0) FROM ui_geometry_hints_v1').fetchone()[0]
            for key, pair in changes:
                if pair is None:
                    conn.execute('DELETE FROM ui_geometry_hints_v1 WHERE session_id=? AND entry_id=? '
                                 'AND revision=? AND profile_key=? AND collapsed=?', key.values)
                    continue
                hint = GeometryHint(key, *pair)
                previous = conn.execute('SELECT rows,logical_rows FROM ui_geometry_hints_v1 '
                    'WHERE session_id=? AND entry_id=? AND revision=? AND profile_key=? AND collapsed=?',
                    key.values).fetchone()
                if previous is not None and tuple(previous) == pair:
                    continue
                written += 1
                conn.execute('INSERT INTO ui_geometry_hints_v1 VALUES(?,?,?,?,?,?,?,?) '
                    'ON CONFLICT(session_id,entry_id,revision,profile_key,collapsed) DO UPDATE SET '
                    'rows=excluded.rows,logical_rows=excluded.logical_rows,written=excluded.written',
                    (*key.values, hint.rows, hint.logical_rows, written))
            conn.execute('DELETE FROM ui_geometry_hints_v1 WHERE rowid IN '
                '(SELECT rowid FROM (SELECT rowid,ROW_NUMBER() OVER '
                '(PARTITION BY session_id,entry_id,revision ORDER BY written DESC) AS n '
                'FROM ui_geometry_hints_v1) WHERE n>?)', (policy.geometry_hint_profiles_per_entry,))
            conn.execute('DELETE FROM ui_geometry_hints_v1 WHERE rowid IN '
                '(SELECT rowid FROM ui_geometry_hints_v1 ORDER BY written DESC LIMIT -1 OFFSET ?)',
                (policy.geometry_hint_records,))
            return True

        try:
            return self._execute_write(write)
        except (sqlite3.IntegrityError, sqlite3.OperationalError):
            _log.warning('Geometry hint batch dropped; later cache writes remain enabled', exc_info=True)
        except sqlite3.DatabaseError:
            with self._lock:
                first = not self._geometry_writes_disabled
                self._geometry_writes_disabled = True
            if first:
                _log.exception('Geometry hint writes disabled for this SessionDB instance')
        except Exception:
            _log.exception('Geometry hint batch failed')
        return False

    @staticmethod
    def _order_watermark(conn, session):
        return conn.execute("SELECT COALESCE(MAX(commit_seq),0) FROM ui_receipts WHERE session_id=?",
                            (session,)).fetchone()[0]

    def _order_activate(self, conn, session, *, rebuild=False):
        state = conn.execute("SELECT * FROM ui_order_state WHERE session_id=?", (session,)).fetchone()
        if state is not None and not rebuild:
            return dict(state)
        generation = state['generation'] + 1 if state else 1
        watermark = self._order_watermark(conn, session)
        maximum = conn.execute("SELECT COALESCE(MAX(entry_seq),0) FROM ui_entries WHERE session_id=?",
                               (session,)).fetchone()[0]
        conn.execute("INSERT OR REPLACE INTO ui_order_state "
                     "(session_id,generation,phase,watermark,frozen,maximum,replay_commit) "
                     "VALUES(?,?,'ancestry',?,?,?,?)",
                     (session,generation,watermark,watermark,maximum,watermark))
        conn.execute("INSERT INTO ui_order_lineage VALUES(?,?,0,?,NULL)", (session,generation,session))
        return dict(conn.execute("SELECT * FROM ui_order_state WHERE session_id=?", (session,)).fetchone())

    def transcript_prepare(self, session, policy=POLICY, *, rebuild=False):
        """Run one persisted batch, then release the write lock before returning."""
        started = time.monotonic()

        def write(conn):
            locked = time.monotonic()
            state = self._order_activate(conn, session, rebuild=rebuild)
            if state['phase'] == 'ready' and state['watermark'] != self._order_watermark(conn,session):
                state = self._order_activate(conn,session,rebuild=True)
            used = records = 0
            while records < policy.page_entries and used < policy.read_page_bytes:
                phase = state['phase']
                if phase in ('ready', 'unavailable'):
                    break
                if phase == 'ancestry':
                    source = conn.execute("SELECT source_session FROM ui_order_lineage "
                        "WHERE viewing_session=? AND generation=? AND depth=?",
                        (session,state['generation'],state['depth'])).fetchone()[0]
                    exists = conn.execute("SELECT 1 FROM sessions WHERE id=?", (source,)).fetchone()
                    link = conn.execute("SELECT * FROM ui_lineage WHERE child_session_id=?", (source,)).fetchone()
                    records += 1
                    used += len(source.encode('utf-8'))
                    if not exists:
                        state['phase'] = 'unavailable'
                    elif link is None or link['transition_type'] != 'compression':
                        state['phase'] = 'entries'
                    elif conn.execute("SELECT 1 FROM ui_order_lineage WHERE viewing_session=? "
                            "AND generation=? AND source_session=?",
                            (session,state['generation'],link['parent_session_id'])).fetchone():
                        state['phase'] = 'unavailable'
                    else:
                        state['depth'] += 1
                        conn.execute("INSERT INTO ui_order_lineage VALUES(?,?,?,?,?)",
                            (session,state['generation'],state['depth'],link['parent_session_id'],link['parent_commit_seq']))
                    continue
                if phase == 'entries':
                    lineage = conn.execute("SELECT * FROM ui_order_lineage WHERE viewing_session=? "
                        "AND generation=? AND depth=?", (session,state['generation'],state['depth'])).fetchone()
                    source, cutoff = lineage['source_session'], lineage['cutoff']
                    entry = conn.execute("SELECT * FROM ui_entries WHERE session_id=? AND entry_seq>? "
                        "AND entry_seq<=? ORDER BY entry_seq LIMIT 1",
                        (source,state['entry_cursor'],state['maximum'] if cutoff is None else 2**63-1)).fetchone()
                    records += 1
                    if entry is None:
                        if state['depth']:
                            state.update(depth=state['depth']-1,entry_cursor=0)
                        else:
                            state['phase'] = 'replay'
                        continue
                    revision = entry['current_revision']
                    if cutoff is None:
                        event = conn.execute("SELECT previous_revision FROM ui_order_events WHERE session_id=? "
                            "AND entry_id=? AND commit_seq>? ORDER BY commit_seq,ordinal LIMIT 1",
                            (source,entry['entry_id'],state['frozen'])).fetchone()
                        if event is not None:
                            revision = event[0]
                    else:
                        chosen = conn.execute("SELECT revision FROM ui_revisions WHERE session_id=? AND entry_id=? "
                            "AND commit_seq<=? AND revision<=? ORDER BY commit_seq DESC,revision DESC LIMIT 1",
                            (source,entry['entry_id'],cutoff,revision)).fetchone()
                        revision = chosen[0] if chosen else None
                    if revision is None:
                        state['entry_cursor'] = entry['entry_seq']
                        continue
                    geometry = self._order_geometry(conn,source,entry['entry_id'],revision)
                    if geometry is None:
                        # The repeated entry header is context for this segment work unit.
                        records -= 1
                        segments = conn.execute("SELECT r.segment_seq,CASE WHEN s.text='' THEN 0 "
                            "ELSE s.logical_rows END AS rows FROM ui_revision_segments r "
                            "JOIN ui_segments s USING(session_id,entry_id,segment_id) "
                            "WHERE r.session_id=? AND r.entry_id=? AND r.revision=? AND r.segment_seq>? "
                            "ORDER BY r.segment_seq LIMIT ?", (source,entry['entry_id'],revision,
                            state['segment_cursor'],policy.page_entries-records)).fetchall()
                        for segment in segments:
                            state['segment_cursor'] = segment['segment_seq']
                            state['segment_count'] += 1
                            state['segment_rows'] += segment['rows']
                        records += len(segments)
                        used += sum(encoded_size(dict(segment)) for segment in segments)
                        if segments:
                            continue
                        records += 1
                        geometry = dict(segment_count=state['segment_count'],logical_rows=state['segment_rows'])
                        conn.execute("INSERT OR IGNORE INTO ui_revision_geometry VALUES(?,?,?,?,?)",
                            (source,entry['entry_id'],revision,geometry['segment_count'],geometry['logical_rows']))
                    descriptor = self._order_descriptor(conn,source,entry['entry_id'],revision,geometry)
                    size = encoded_size(descriptor)
                    if size > policy.read_page_bytes:
                        raise ValueError('Archive descriptor exceeds preparation limit')
                    if used + size > policy.read_page_bytes:
                        break
                    used += size
                    self._order_put(conn,state,descriptor)
                    state.update(entry_cursor=entry['entry_seq'],segment_cursor=-1,segment_count=0,segment_rows=0)
                    continue
                if phase == 'replay':
                    event = conn.execute("SELECT * FROM ui_order_events WHERE session_id=? AND "
                        "(commit_seq,ordinal)>(?,?) ORDER BY commit_seq,ordinal LIMIT 1",
                        (session,state['replay_commit'],state['replay_ordinal'])).fetchone()
                    records += 1
                    if event is None:
                        state['watermark'] = self._order_watermark(conn,session)
                        state['phase'] = 'ready'
                        continue
                    geometry = self._order_geometry(conn,session,event['entry_id'],event['new_revision'])
                    if geometry is None:
                        raise ArchivePreparing('Published revision geometry is not ready')
                    descriptor = self._order_descriptor(conn,session,event['entry_id'],event['new_revision'],geometry)
                    size = encoded_size(descriptor)
                    if used + size > policy.read_page_bytes:
                        break
                    used += size
                    self._order_put(conn,state,descriptor)
                    state.update(replay_commit=event['commit_seq'],replay_ordinal=event['ordinal'])
            fields = [key for key in state if key != 'session_id']
            conn.execute('UPDATE ui_order_state SET '+','.join(key+'=?' for key in fields)+' WHERE session_id=?',
                         tuple(state[key] for key in fields)+(session,))
            return dict(status=state['phase'],records=records,decoded_bytes=used,
                        generation=state['generation'],watermark=state['watermark'],
                        lock_seconds=time.monotonic()-locked)

        result = self._execute_write(write)
        result['transaction_seconds'] = time.monotonic()-started
        return result

    @staticmethod
    def _order_geometry(conn,session,entry,revision):
        if revision == 0:
            return dict(segment_count=0,logical_rows=0)
        row = conn.execute("SELECT segment_count,logical_rows FROM ui_revision_geometry "
                           "WHERE session_id=? AND entry_id=? AND revision=?", (session,entry,revision)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _order_descriptor(conn,session,entry,revision,geometry):
        row = conn.execute("SELECT e.*,c.format_version,c.state AS capture_state,r.sealed,r.metadata "
            "FROM ui_entries e JOIN ui_captures c USING(session_id,capture_id) "
            "LEFT JOIN ui_revisions r ON r.session_id=e.session_id AND r.entry_id=e.entry_id "
            "AND r.revision=? WHERE e.session_id=? AND e.entry_id=?", (revision,session,entry)).fetchone()
        result = dict(row)
        result.update(current_revision=revision,metadata=json.loads(result['metadata'] or '{}'),**geometry)
        return result

    @staticmethod
    def _order_put(conn,state,descriptor):
        session, generation = state['session_id'],state['generation']
        source, entry = descriptor['session_id'],descriptor['entry_id']
        old = conn.execute("SELECT view_sequence,logical_rows FROM ui_order_entries "
            "WHERE viewing_session=? AND generation=? AND source_session=? AND entry_id=?",
            (session,generation,source,entry)).fetchone()
        sequence = old['view_sequence'] if old else state['entries']+1
        descriptor.update(source_session_id=source,entry_seq=sequence)
        state['logical_rows'] += descriptor['logical_rows']-(old['logical_rows'] if old else 0)
        if old is None:
            state['entries'] += 1
        conn.execute("INSERT OR REPLACE INTO ui_order_entries VALUES(?,?,?,?,?,?,?,?)",
            (session,generation,sequence,source,entry,descriptor['current_revision'],
             descriptor['logical_rows'],canonical_json(descriptor)))

    def _order_publish(self,conn,session,capture,commit,events):
        state_row = conn.execute("SELECT * FROM ui_order_state WHERE session_id=?", (session,)).fetchone()
        if state_row is None:
            return
        state = dict(state_row)
        for ordinal,(entry,previous,revision) in enumerate(events):
            conn.execute("INSERT INTO ui_order_events VALUES(?,?,?,?,?,?,?)",
                         (session,commit,ordinal,capture,entry,previous,revision))
            if state['phase'] == 'ready':
                geometry = self._order_geometry(conn,session,entry,revision)
                if geometry is None:
                    state['phase'] = 'ancestry'
                    # A migrated revision needs bounded preparation before navigation.
                    continue
                self._order_put(conn,state,self._order_descriptor(conn,session,entry,revision,geometry))
        if state['phase'] == 'ready':
            state['watermark'] = commit
        conn.execute("UPDATE ui_order_state SET phase=?,watermark=?,entries=?,logical_rows=? WHERE session_id=?",
                     (state['phase'],state['watermark'],state['entries'],state['logical_rows'],session))

    def transcript_read_token(self,session):
        with self._lock:
            row = self._conn.execute("SELECT generation,watermark,phase FROM ui_order_state WHERE session_id=?",
                                     (session,)).fetchone()
            if row is None or row['phase'] != 'ready' or row['watermark'] != self._order_watermark(self._conn,session):
                raise ArchivePreparing('Archive preparation required')
            return (session,row['generation'],row['watermark'])

    def transcript_clean_index(self,session,policy=POLICY):
        """Discard a bounded set of events no unfinished epoch can require."""
        def write(conn):
            state = conn.execute("SELECT phase,frozen,watermark FROM ui_order_state WHERE session_id=?",
                                 (session,)).fetchone()
            if state is None:
                return 0
            cutoff = state['watermark'] if state['phase'] == 'ready' else state['frozen']
            return conn.execute("DELETE FROM ui_order_events WHERE rowid IN "
                "(SELECT rowid FROM ui_order_events WHERE session_id=? AND commit_seq<=? "
                "ORDER BY commit_seq,ordinal LIMIT ?)", (session,cutoff,policy.page_entries)).rowcount
        return self._execute_write(write)

    def _order_validate(self,conn,session,token=None):
        row = conn.execute("SELECT * FROM ui_order_state WHERE session_id=?", (session,)).fetchone()
        if row is None or row['phase'] != 'ready' or row['watermark'] != self._order_watermark(conn,session):
            if token is not None:
                raise StaleArchiveRead('Archive receipt advanced')
            raise ArchivePreparing('Archive preparation required')
        if token is not None and token != (session,row['generation'],row['watermark']):
            raise StaleArchiveRead('Archive generation changed')
        return row

    def transcript_index_page(self,session,cursor,direction,entry_limit,byte_limit,token=None):
        if entry_limit <= 0 or byte_limit <= 0 or direction not in ('forward','backward'):
            raise ValueError('Invalid archive page')
        backward = direction == 'backward'
        boundary = cursor if cursor is not None else (2**63-1 if backward else 0)
        with self._lock:
            state = self._order_validate(self._conn,session,token)
            rows = self._conn.execute("SELECT o.descriptor,c.state AS capture_state FROM ui_order_entries o "
                "JOIN ui_captures c ON c.session_id=o.source_session "
                "AND c.capture_id=json_extract(o.descriptor,'$.capture_id') WHERE viewing_session=? "
                "AND generation=? AND view_sequence"+ ('<?' if backward else '>?')+
                ' ORDER BY view_sequence '+('DESC' if backward else 'ASC')+' LIMIT ?',
                (session,state['generation'],boundary,entry_limit+1))
            page = self._transcript_page((dict(json.loads(row[0]),capture_state=row["capture_state"]) for row in rows),cursor,byte_limit,lambda item:item['entry_seq'])
            if len(page['records']) > entry_limit:
                page.update(records=page['records'][:entry_limit],has_more=True,
                            cursor=page['records'][entry_limit-1]['entry_seq'])
            return page

    def transcript_index_lookup(self,session,entry,source=None,revision=None,token=None):
        with self._lock:
            if self._conn.execute("SELECT 1 FROM sessions WHERE id=?",(session,)).fetchone() is None:
                return None
            state = self._order_validate(self._conn,session,token)
            query = ("SELECT o.descriptor,c.state AS capture_state FROM ui_order_entries o "
                     "JOIN ui_captures c ON c.session_id=o.source_session "
                     "AND c.capture_id=json_extract(o.descriptor,'$.capture_id') "
                     "WHERE viewing_session=? AND generation=? AND entry_id=?")
            args = [session,state['generation'],entry]
            if source is not None:
                query += ' AND source_session=?'
                args.append(source)
            rows = self._conn.execute(query+' LIMIT 2',args).fetchall()
            if len(rows) != 1:
                return None
            descriptor = dict(json.loads(rows[0][0]),capture_state=rows[0]['capture_state'])
            if revision is not None and revision != descriptor['current_revision']:
                if revision < 1 or revision > descriptor['current_revision']:
                    return None
                geometry = self._order_geometry(self._conn,descriptor['session_id'],entry,revision)
                if geometry is None:
                    # Explicit older revisions retain the historical query semantics.
                    previous = self._transcript_lookup_unlocked(descriptor['session_id'],entry,revision)
                    previous.update(source_session_id=descriptor['source_session_id'],entry_seq=descriptor['entry_seq'])
                    return previous
                previous = self._order_descriptor(self._conn,descriptor['session_id'],entry,revision,geometry)
                previous.update(source_session_id=descriptor['source_session_id'],entry_seq=descriptor['entry_seq'])
                return previous
            return descriptor

    def transcript_index_extent(self,session,token=None):
        with self._lock:
            state = self._order_validate(self._conn,session,token)
            return dict(first_seq=1 if state['entries'] else None,last_seq=state['entries'] or None,
                        entries=state['entries'],logical_rows=state['logical_rows'])

    def transcript_mount_batch(self,session,descriptors,byte_limit,token=None):
        from hermes_cli.tui.transcript.store import display_order_key

        anchors = tuple({item['metadata']['mount_order_after'] for item in descriptors
                         if item['metadata'].get('mount_order_after') is not None})
        with self._lock:
            state = self._order_validate(self._conn,session,token)
            found = {}
            if anchors:
                rows = self._conn.execute("SELECT entry_id,descriptor FROM ui_order_entries "
                    "WHERE viewing_session=? AND generation=? AND entry_id IN ("+','.join('?' for _ in anchors)+')',
                    (session,state['generation'],*anchors))
                for row in rows:
                    found.setdefault(row['entry_id'],[]).append(json.loads(row['descriptor']))
            result = []
            for item in descriptors:
                metadata = item['metadata']
                key = display_order_key(item['entry_seq'])
                if 'mount_order_after' in metadata:
                    sequence = metadata.get('mount_order_sequence')
                    if type(sequence) is not int:
                        raise ValueError('Mounting boundary has no integer ordinal')
                    anchor_id = metadata['mount_order_after']
                    candidates = found.get(anchor_id,[])
                    if anchor_id is None:
                        key = display_order_key(0,mount_sequence=sequence)
                    elif len(candidates) != 1 or candidates[0].get('turn_id') != item.get('turn_id'):
                        raise ValueError('Mounting anchor is missing or belongs to another turn')
                    else:
                        key = display_order_key(candidates[0]['entry_seq'],mount_sequence=sequence)
                result.append(dict(item,_mount_order_key=key))
            if sum(encoded_size(item) for item in result) > byte_limit:
                raise ValueError('Resolved archive page exceeds read limit')
            return dict(records=tuple(result),cursor=None,status='ok',has_more=False,required_bytes=0)
