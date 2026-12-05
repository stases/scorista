// The app's mark, as in build/icon.svg: five staff lines and one notehead in the box the reader drew around it.

export function Mark({ size }: { size: number }) {
  return (
    <svg className="mark" width={size} height={size} viewBox="100 100 824 824" aria-hidden="true">
      <rect x="100" y="100" width="824" height="824" rx="186" fill="#FBFAF7" />
      <rect x="100.5" y="100.5" width="823" height="823" rx="185.5" fill="none" stroke="#000000" strokeOpacity="0.1" strokeWidth="2" />
      <path d="M214 362H810M214 437H810M214 512H810M214 587H810M214 662H810" stroke="#15171A" strokeWidth="14" />
      <ellipse cx="566" cy="474.5" rx="50" ry="36" transform="rotate(-22 566 474.5)" fill="#15171A" />
      <rect x="488" y="410" width="156" height="129" rx="6" fill="none" stroke="#2F6FE4" strokeWidth="13" />
    </svg>
  );
}
