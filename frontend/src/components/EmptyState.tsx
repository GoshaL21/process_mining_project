/** Canvas before the first log: what the tool does, and where to begin. */

/** Flat graph on the left, the same process as three subprocesses on the right. */
function Schematic() {
  const flat = [[14, 44], [44, 16], [48, 70], [82, 38], [88, 78], [118, 12], [124, 58]];
  const links = [[0, 1], [0, 2], [1, 3], [2, 3], [1, 5], [2, 4], [3, 6], [4, 6], [5, 6], [3, 5], [4, 3], [2, 6]];
  return (
    <svg className="schematic" viewBox="0 0 380 92" aria-hidden="true">
      <g className="edges">
        {links.map(([a, b]) => <path key={`${a}-${b}`} d={`M${flat[a][0]} ${flat[a][1]} ${flat[b][0]} ${flat[b][1]}`} />)}
      </g>
      {flat.map(([x, y]) => <rect key={`${x}-${y}`} className="activity" x={x - 10} y={y - 6} width="20" height="12" rx="2.5" />)}
      <path className="becomes" d="M156 46h22m-7-6 7 6-7 6" />
      <path className="edges aggregated" d="M210 46h22M276 46h16M336 46h16" />
      <circle className="start" cx="204" cy="46" r="7" />
      <circle className="end" cx="360" cy="46" r="7" />
      {[232, 292].map((x) => (
        <g key={x}>
          <rect className="subprocess behind" x={x + 3} y="35" width="44" height="28" rx="4" />
          <rect className="subprocess" x={x} y="32" width="44" height="28" rx="4" />
        </g>
      ))}
    </svg>
  );
}

export default function EmptyState({ onOpen }: { onOpen: () => void }) {
  return (
    <div className="empty">
      <Schematic />
      <h2>Open an event log to see its process</h2>
      <p>
        The process is drawn from left to right and split into subprocesses that you can open one by one. Use a CSV or XES
        file in which every event has a case ID, an activity and a timestamp.
      </p>
      <button className="btn primary" onClick={onOpen}>Choose a file</button>
      <p className="hint">You can also drop the file here.</p>
    </div>
  );
}
