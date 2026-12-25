/** Line icons on a 24 by 24 grid. */
const PATHS = {
  power: 'M12 3v8.5M6.8 6.6a8 8 0 1 0 10.4 0',
  moon: 'M20 14.4A8.4 8.4 0 0 1 9.6 4a8.4 8.4 0 1 0 10.4 10.4Z',
  restart: 'M20 12a8 8 0 1 1-2.5-5.8M20.2 3v4.6h-4.6',
  lock: 'M6 11h12v9H6zM8.4 11V7.8a3.6 3.6 0 0 1 7.2 0V11',
  fingerprint:
    'M12 10.4c.9 0 1.6.7 1.6 1.6 0 3.2-.5 6-1.6 8.6M8.6 18.9c.8-2.1 1.3-4.4 1.3-6.9a2.1 2.1 0 0 1 .3-1.1M5.2 16.6c.5-1.5.8-3 .8-4.6a6 6 0 0 1 8.6-5.4M17.4 9.4c.4.8.6 1.7.6 2.6 0 2.4-.3 4.8-.9 7M3 12.6V12a9 9 0 0 1 14.6-7M20 7.9c.6 1.2 1 2.6 1 4.1 0 1.4-.1 2.8-.3 4.1',
  plug: 'M9 3v5M15 3v5M6 8h12v3.2a6 6 0 0 1-12 0zM12 17.2V21',
  eye: 'M2.6 12S6 5.6 12 5.6 21.4 12 21.4 12 18 18.4 12 18.4 2.6 12 2.6 12ZM12 14.8a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6Z',
  history: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM12 7.4V12l3.2 2',
  settings: 'M4 7.5h8.6M17.4 7.5H20M4 16.5h2.6M11.4 16.5H20M15 9.9a2.4 2.4 0 1 0 0-4.8 2.4 2.4 0 0 0 0 4.8ZM9 18.9a2.4 2.4 0 1 0 0-4.8 2.4 2.4 0 0 0 0 4.8Z',
  back: 'M14.5 5 7.5 12l7 7',
  forward: 'm9.5 5 7 7-7 7',
  copy: 'M8.5 8.5V4.5h11v11h-4M4.5 8.5h11v11h-11z',
  check: 'm5 12.6 4.6 4.4L19 7.4',
  close: 'm6 6 12 12M18 6 6 18',
  phone: 'M7.5 2.8h9v18.4h-9zM10.8 18h2.4',
  laptop: 'M5 5h14v10.5H5zM2.5 19h19',
  voice: 'M12 3a3 3 0 0 1 3 3v5.2a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3ZM5.6 11.4a6.4 6.4 0 0 0 12.8 0M12 17.8V21',
  contrast: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM12 3.5v17M12 7.8h7.2M12 12h8.5M12 16.2h7.2',
  widget: 'M4 4h7v7H4zM15 4h5v7h-5zM4 15h16v5H4z',
  bell: 'M6.2 16.5V11a5.8 5.8 0 0 1 11.6 0v5.5l1.6 2H4.6zM10 21.2h4',
  open: 'M8.5 6H18v9.5M17.6 6.4 6 18',
  save: 'M12 3.5V15M7.5 10.6l4.5 4.5 4.5-4.5M5 20h14',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name, size = 24 }: { name: IconName; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}
