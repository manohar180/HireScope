import { useEffect, useRef } from "react";
export function Mesh() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const node = ref.current!;
    function draw() {
      const w = node.clientWidth,
        h = node.clientHeight,
        d = devicePixelRatio;
      node.width = w * d;
      node.height = h * d;
      const ctx = node.getContext("2d")!;
      ctx.scale(d, d);
      ctx.fillStyle = "#6159e6";
      for (let i = 0; i < 32; i++)
        for (let x = 0; x < w; x += 10) {
          const t = x / w;
          const y =
            h *
            (0.47 +
              0.18 * Math.sin(t * 11 + 1.4 + i * 0.044) +
              0.015 * (i - 16) +
              0.065 * Math.cos(18 * t + i * 0.09));
          ctx.globalAlpha =
            (0.06 + 0.29 * Math.sin((Math.PI * i) / 32)) *
            Math.pow(Math.abs(t * 2 - 1), 2);
          ctx.beginPath();
          ctx.arc(x, y, 1.25, 0, Math.PI * 2);
          ctx.fill();
        }
    }
    const observer = new ResizeObserver(draw);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return <canvas className="mesh" ref={ref} aria-hidden="true" />;
}
export function City({ index }: { index: number }) {
  return (
    <svg
      aria-hidden="true"
      className="city"
      viewBox="0 0 360 108"
      preserveAspectRatio="none"
      fill="currentColor"
    >
      <circle cx={index === 1 ? 212 : 268} cy="56" r="38" opacity=".18" />
      <path
        d="M0 86h20V71h20V59h14v25h32V67h23v14h41V44h16v28h13V55h20v15h43V38h22v32h27V56h22v27h31V59h16v49H0"
        opacity=".19"
      />
      {index === 0 ? (
        <g>
          <path
            opacity=".65"
            d="M140 105V74h24V62h24V51h11v-5h42v5h11v11h24v12h24v31zM200 43q1-18 20-23 19 5 20 23zM162 59q0-10 8-13 8 3 8 13zm100 0q0-10 8-13 8 3 8 13z"
          />
          <path
            stroke="currentColor"
            strokeWidth="2"
            d="M220 13v15m-50 13v8m100-8v8"
          />
          <path
            stroke="white"
            strokeWidth="3"
            strokeDasharray="4 4"
            opacity=".76"
            d="M204 61h32m-67 9h102m-115 12h128m-128 8h128"
          />
        </g>
      ) : index === 1 ? (
        <g opacity=".74">
          <path d="M213 102l6-60-8-4v-5l8-2 2-31 2 31 9 2v5l-8 4 6 60zM248 98V45h16v53zm21 0V29l14 8v61zm18 0V51h22v47zM143 98q29-54 65 0z" />
          <path
            stroke="white"
            strokeDasharray="1 3"
            strokeWidth="8"
            d="M254 51v37m21-45v44m19-30v32"
          />
        </g>
      ) : (
        <g opacity=".65">
          <path d="M149 100V59l15-12 13 12v41zm35 0V24l22-4v80zm27 0V50h18v50zm25 0V34l10-13 10 13v66zm26 0V57h31v43zm37 0V46h17v54z" />
          <path
            stroke="white"
            strokeWidth="10"
            strokeDasharray="1 3"
            d="M162 65v25m32-60v64m25-39v35m26-49v52m31-30v27"
          />
        </g>
      )}
      <path
        d="M0 96q7-15 18-9 17-30 39-3 12-15 24-1 20-26 43 3 19-9 29 7 41-4 61 3 35-10 63-5 12-18 23-7 9-21 29-9 15-21 31-7v40H0"
        opacity=".44"
      />
      <path d="M0 101q110-12 180 0t180-8v15H0" opacity=".7" />
      <path
        stroke="currentColor"
        fill="none"
        strokeWidth="1.5"
        d="M80 50q5-2 9 3 3-6 9-6m3-10q4-2 7 2 3-5 7-5"
      />
    </svg>
  );
}
