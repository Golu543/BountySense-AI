// A sampled wireframe landscape and radar beacons, drawn locally.
const hills = (x: number, z: number) => {
  const t = z / 29
  const peak = (center: number, width: number) => Math.exp(-((x - center) ** 2) / width ** 2)
  return (
    161 +
    69 * t -
    (94 - 34 * t) * peak(327 + 126 * t, 89) -
    (39 + 42 * t) * peak(568 - 80 * t, 91) -
    36 * peak(135 + 101 * t, 74) +
    Math.sin(x / 51 - t * 5) * 11 -
    12 * Math.cos(x / 94 + t * 3)
  )
}
function path(points: number[][]) {
  return points.map(([x, y], i) => (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1)).join('')
}
const rows = Array.from({ length: 30 }, (_, z) =>
  path(Array.from({ length: 134 }, (_, i) => [i * 5, hills(i * 5, z)])),
)
const cols = Array.from({ length: 68 }, (_, i) =>
  path(
    rows.map((_, z) => {
      const x = i * 11 - 50 * (1 - z / 29)
      return [x, hills(x, z)]
    }),
  ),
)
export function Landscape() {
  return (
    <svg className="terrain" viewBox="0 0 635 244" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="fade">
          <stop stopColor="white" stopOpacity="0" />
          <stop offset=".5" stopColor="white" />
        </linearGradient>
        <linearGradient id="ocean" x2=".05" y2="1">
          <stop stopColor="#65ffe0" />
          <stop offset=".45" stopColor="#28e8ab" />
          <stop offset="1" stopColor="#008e85" stopOpacity=".25" />
        </linearGradient>
        <radialGradient id="halo">
          <stop stopColor="#0dffad" stopOpacity=".5" />
          <stop offset="1" stopColor="#0ec783" stopOpacity="0" />
        </radialGradient>
        <mask id="terrain-mask">
          <rect width="100%" height="100%" fill="url(#fade)" />
        </mask>
        <pattern id="dots" width="20" height="20" patternUnits="userSpaceOnUse">
          <circle r=".85" cx="5" cy="5" fill="#35c895" opacity=".45" />
        </pattern>
      </defs>
      <g mask="url(#terrain-mask)">
        <rect width="100%" height="100%" fill="url(#dots)" />
        <path d={rows.join(' ')} fill="none" stroke="url(#ocean)" strokeWidth=".85" opacity=".8" />
        <path d={cols.join(' ')} fill="none" stroke="url(#ocean)" strokeWidth=".75" opacity=".48" />
        {[
          [333, 3, 33],
          [503, 19, 68],
          [213, 12, 71],
          [582, 3, 32],
          [409, 18, 102],
        ].map(([x, z, y]) => (
          <g key={x} transform={'translate(' + x + ' ' + y + ')'}>
            <path
              d={'M0 0V' + (hills(x, z) - y)}
              stroke="#52ffc7"
              strokeDasharray="3 3"
              opacity=".75"
            />
            <circle r="25" fill="url(#halo)" />
            <circle r="9" fill="none" stroke="#6affca" opacity=".35" />
            <circle r="3.5" fill="#acffdc" stroke="#24ffb0" />
          </g>
        ))}
      </g>
    </svg>
  )
}

export function Radar() {
  return (
    <svg width="148" height="102" viewBox="0 0 148 102" aria-hidden="true">
      <defs>
        <linearGradient id="sweep" x1="0" y1="1" x2="1" y2=".3">
          <stop stopColor="#20e3aa" stopOpacity="0" />
          <stop offset="1" stopColor="#20e3aa" stopOpacity=".32" />
        </linearGradient>
      </defs>
      <g transform="translate(74 51)" fill="none" stroke="currentColor">
        <circle r="47" opacity=".3" strokeDasharray="2 4" />
        <circle r="38" opacity=".3" />
        <circle r="26" opacity=".36" />
        <circle r="14" opacity=".4" />
        <path d="M-53 0H53M0 -50V50" opacity=".24" />
        <path d="M0 0V-38A38 38 0 0 1 32 -20Z" fill="url(#sweep)" stroke="none" />
        <path d="M0 0L32 -20" strokeWidth="1.6" />
        <circle r="3" fill="currentColor" />
        <circle cx="-22" cy="14" r="3" fill="currentColor" opacity=".6" />
        <circle cx="15" cy="-14" r="3" fill="currentColor" />
        <path d="M-65 -16h6m-3 -3v6M52 18h7m-3.5 -3.5v7M41 -34h5m-2.5 -2.5v5" opacity=".55" />
      </g>
    </svg>
  )
}
