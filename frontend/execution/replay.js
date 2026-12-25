// One controller per execution. Polling and rendering belong to the shell.
export function createReplay(onChange) {
  let record = null, cursor = 0, rate = 1, timer = null;
  let following = true, destroyed = false;
  const end = () => record?.events.length ?? 0;

  function merge(next) {
    if (destroyed || !Array.isArray(next?.events)) return;
    if (record && (record.kind !== next.kind || record.id !== next.id)) return;

    // The API returns ordered, overlapping suffixes. Never skip a gap, so
    // the next poll can still ask for everything after the last known seq.
    const added = [];
    for (const event of next.events) {
      if (event.seq === end() + added.length + 1) added.push(event);
    }
    if (record && !added.length && next.version === record.version &&
        next.status === record.status &&
        JSON.stringify(next.team) === JSON.stringify(record.team)) return;
    const events = record?.events ?? [];
    record = {...next, events: added.length ? events.concat(added) : events};
    if (following) cursor = end();
    onChange();
  }

  function stop() {
    if (timer !== null) clearInterval(timer);
    timer = null;
  }

  function seek(seq, follow = false) {
    if (destroyed || !Number.isFinite(seq)) return;
    const position = Math.max(0, Math.min(end(), Math.trunc(seq)));
    if (position === cursor && following === follow && timer === null) return;
    stop();
    following = follow;
    cursor = position;
    onChange();
  }

  function start() {
    timer = setInterval(() => {
      cursor++;
      if (cursor === end()) stop();
      onChange();
    }, 1000 / rate);
  }

  function play() {
    if (destroyed || !end() || timer !== null) return;
    following = false;
    if (cursor === end()) cursor = 0;
    start();
    onChange();
  }

  function speed(value) {
    if (destroyed || !Number.isFinite(value) || value <= 0 || value === rate) return;
    rate = value;
    if (timer !== null) {
      stop();
      start();
    }
    onChange();
  }

  return {
    merge, play, speed,
    seek: seq => seek(seq),
    step: delta => seek(cursor + delta),
    pause: () => seek(cursor),
    live: () => seek(end(), true),
    destroy() { destroyed = true; stop(); },
    get record() { return record; },
    get cursor() { return cursor; },
    get playing() { return timer !== null; },
    get following() { return following; },
    get rate() { return rate; },
  };
}
