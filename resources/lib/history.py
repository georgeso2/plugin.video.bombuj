"""Cross-process playback tickets and local position snapshots."""
import math
import time
import uuid
from .database import title


def number(value, default, low, high):
    try:
        return min(high, max(low, int(value)))
    except (ValueError, TypeError):
        return default


def ticket(db, item, start=False, **options):
    key, data = title(item)
    sid = uuid.uuid4().hex
    with db.transaction() as con:
        con.execute("DELETE FROM records WHERE kind='session' AND expires<?", (time.time(),))
        previous = db.get('progress', key, {}, con)
        if not options.get('track',True) and not options.get('advance'):
            key, data, previous = sid, {}, {}
        db.put('session', sid, dict(options, key=key, item=data, start=start,
                                    generation=db.get('generation', key, {}, con),
                                    position=previous.get('position', 0) if not previous.get('done') else 0,
                                    duration=previous.get('duration', 0), created=time.time()), con, time.time()+180)
    return sid


def reset(db, item, done=False):
    key, data = title(item)
    with db.transaction() as con:
        db.put('generation', key, {'id':uuid.uuid4().hex}, con)
        db.remove('progress', key, con)
        con.execute("DELETE FROM records WHERE kind='pending' AND substr(id,66)=?", (key,))
        if done:
            db.put('progress', key, dict(item=data, done=True, position=0, duration=0), con)


def claim(db, sid):
    if not sid or not db.ready:
        return
    with db.transaction() as con:
        rec = db.get('session', sid, con=con)
        if not rec or not 0 <= time.time()-rec['created'] <= 180:
            return
        db.remove('session', sid, con)
        if rec['generation'] != db.get('generation', rec['key'], {}, con):
            return
        rec['generation'] = {'id':sid}
        if rec.get('track',True) or rec.get('advance',False):
            db.put('generation', rec['key'], rec['generation'], con)
        return rec


def resume(rec, duration):
    pos = rec['position']
    if not rec['start'] and abs(duration-rec['duration']) <= max(5, duration*.03) and 5 <= pos < duration-5:
        return pos


def save(db, rec, position, duration, threshold, error=False):
    if not math.isfinite(duration) or not 0 < position <= duration:
        return False
    done = not error and position * 100 >= duration * threshold
    key = rec['key']
    with db.transaction() as con:
        if rec['generation'] != db.get('generation', key, {}, con):
            return False
        db.put('progress', key, dict(item=rec['item'], position=position, duration=duration, done=done), con)
    return done
