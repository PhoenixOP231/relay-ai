import { memo } from "react";
import logo from "./relay.svg";

export function Brand() {
  return (
    <span className="brand">
      <img alt="" src={logo} width="29" height="29" />
      Relay
    </span>
  );
}

// A contour engraving. Each ridge fades into the valley and hides the layer behind it.
const peaks = [
  [103, 94, 93, 82, 76, 64, 69, 60, 76, 72, 59, 44, 54, 58, 52, 69, 72, 83, 87, 94, 98],
  [105, 98, 93, 88, 81, 75, 58, 45, 58, 64, 73, 78, 76, 81, 86, 88, 82, 91, 94, 101, 100],
  [107, 103, 103, 100, 95, 88, 90, 87, 92, 88, 83, 81, 74, 66, 63, 55, 63, 72, 88, 98, 104],
  [110, 101, 94, 82, 72, 78, 81, 86, 95, 96, 101, 103, 106, 105, 100, 95, 91, 99, 104, 106, 109],
];
function contours(ys: number[], index: number) {
  const lines = Array.from({ length: 24 }, (_, line) => {
    const path = [];
    for (let x = 0; x < 400; x += 2) {
      const segment = Math.floor(x / 20),
        t = x / 20 - segment;
      const edge = ys[segment] * (1 - t) + ys[segment + 1] * t;
      const u = x + index * 21 + line * 0.92;
      const jagged =
        1.3 * Math.sin(u * 0.47) +
        0.7 * Math.sin(u * 1.3) +
        1.8 * Math.sin(u * 0.19) +
        0.5 * Math.sin(u * 2.4);
      const y = edge + ((120 - edge) * line) / 24 + jagged * (1 - line / 24);
      path.push(`${x} ${y.toFixed(1)}`);
    }
    return `M${path.join(" ")}`;
  });
  return { fill: `${lines[0]} L400 122 H0 Z`, stroke: lines.join("") };
}
const hills = peaks.map(contours);
export const Landscape = memo(function Landscape() {
  return (
    <svg className="landscape" aria-hidden="true" viewBox="0 0 400 124">
      <defs>
        <radialGradient
          id="fade"
          cx=".5"
          cy=".45"
          r=".5"
          gradientTransform="translate(0 -.11) scale(1 1.2)"
        >
          <stop offset=".57" stopColor="white" />
          <stop offset="1" stopColor="black" />
        </radialGradient>
        <mask id="edge">
          <rect width="400" height="124" fill="url(#fade)" />
        </mask>
        <pattern id="grain" width="3" height="4" patternUnits="userSpaceOnUse">
          <path d="M0 1H3 M0 3H3" stroke="var(--paper)" strokeWidth=".35" opacity=".65" />
        </pattern>
      </defs>
      <g mask="url(#edge)" fill="currentColor">
        <circle cx="194" cy="54" r="43" />
        <circle cx="194" cy="54" r="43" fill="url(#grain)" />
        {hills.map(({ stroke, fill }, index) => (
          <g key={fill}>
            <path d={fill} fill="var(--paper)" />
            <path
              d={stroke}
              stroke="currentColor"
              strokeWidth={0.55 + index * 0.22}
              opacity={0.58 + index * 0.14}
              fill="none"
            />
          </g>
        ))}
      </g>
      <path
        d="M252 26q3 -1 5 2q2 -4 6 -4 M267 35q3 -1 5 2q1 -3 5 -4 M240 36q2 0 4 2q2 -3 4 -3"
        stroke="var(--ink)"
        strokeWidth="1.3"
        strokeLinecap="round"
        fill="none"
      />
    </svg>
  );
});
