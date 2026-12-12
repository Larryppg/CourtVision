const icons = {
  people: <><circle cx="9" cy="8" r="3.5"/><path d="M2 20v-1a7 5 0 0 1 14 0v1zM16 5a3.5 3.5 0 0 1 0 6.5M18 14.5A5 5 0 0 1 22 20h-3"/></>,
  person: <><circle cx="12" cy="7.5" r="3.75"/><path d="M4.5 20c0-3.6 3-6 7.5-6s7.5 2.4 7.5 6z"/></>,
  compare: <><rect x="2" y="4" width="8" height="16" rx="2"/><rect x="14" y="4" width="8" height="16" rx="2"/><path d="m5 10 2.5 2L5 14zm12 0 2.5 2-2.5 2z" fill="currentColor" strokeWidth="1"/></>,
  chart: <><path d="M4 3v16q0 1 1 1h16M8 15v-3m5 3V5m5 10V9" strokeWidth="2.2"/></>,
  chevron: <path d="m9 5 7 7-7 7" strokeWidth="2.3"/>,
  arrow: <path d="M4 12h16m-7-7 7 7-7 7" strokeWidth="2"/>,
  help: <><circle cx="12" cy="12" r="9.5"/><path d="M9 9a3 3 0 1 1 4.6 2.5C12.4 12.2 12 13 12 14m0 3h.01" strokeWidth="2"/></>,
  close: <path d="M6 6l12 12M18 6 6 18"/>,
  clock: <><path d="M3 4v5h5M3 9a9 9 0 1 1 0 6"/><path d="M12 7v5l3 2"/></>,
  video: <><rect x="2" y="4.5" width="20" height="15" rx="3"/><path d="m10 9 5 3-5 3z" fill="currentColor" strokeWidth="1.25"/></>,
  court: <><rect x="2" y="5" width="20" height="14" rx="1"/><path d="M12 5v14M8 5v14M16 5v14M2 12h6m8 0h6"/></>,
  play: <path d="M6 4a1 1 0 0 1 1.5-.87l13 8a1 1 0 0 1 0 1.74l-13 8A1 1 0 0 1 6 20z" fill="currentColor" stroke="none"/>,
  pause: <g fill="currentColor" stroke="none"><rect x="5" y="4" width="5" height="16" rx="1"/><rect x="14" y="4" width="5" height="16" rx="1"/></g>,
  previous: <path d="M5 5v14m14 0L8 12l11-7z" fill="currentColor"/>,
  next: <path d="M19 5v14M5 19l11-7L5 5z" fill="currentColor"/>,
  upload: <path d="M12 15V3M7 8l5-5 5 5M4 13v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5"/>,
  list: <path d="M3 5h.5M3 12h.5M3 19h.5M8 5h13M8 12h13M8 19h13" strokeWidth="2"/>,
  pin: <path d="M4 4h16v13H9l-5 4zm4 5h8m-8 4h5"/>,
};

export function Icon({ name, size = 20 }: { name: keyof typeof icons; size?: number }) {
  return <svg aria-hidden="true" className="icon" viewBox="0 0 24 24" width={size} height={size}
    fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    {icons[name]}
  </svg>;
}
