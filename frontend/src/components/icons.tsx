import type { SVGProps } from 'react';

/** Tiny inline icon set (no icon dependency). All icons are decorative. */

type IconProps = SVGProps<SVGSVGElement> & { size?: number };

function base({ size = 18, ...props }: IconProps) {
  return {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'currentColor',
    'aria-hidden': true,
    focusable: false,
    ...props,
  } as const;
}

export function IconPlus(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6V5Z" />
    </svg>
  );
}

export function IconUpload(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M11 16V8.8L8.4 11.4 7 10l5-5 5 5-1.4 1.4L13 8.8V16h-2ZM5 18h14v2H5v-2Z" />
    </svg>
  );
}

export function IconTrash(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M9 3h6l1 2h4v2H4V5h4l1-2Zm-3 6h12l-.9 12H6.9L6 9Zm4 2v8h1v-8h-1Zm3 0v8h1v-8h-1Z" />
    </svg>
  );
}

export function IconShare(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M18 16a3 3 0 0 1 2.2.98L20 17v.02A3 3 0 1 1 18 16Zm0 2a1 1 0 1 0 0 2 1 1 0 0 0 0-2ZM6 10a3 3 0 1 1 0 6 3 3 0 0 1 0-6Zm0 2a1 1 0 1 0 0 2 1 1 0 0 0 0-2Zm12-8a3 3 0 1 1 0 6 3 3 0 0 1 0-6Zm0 2a1 1 0 1 0 0 2 1 1 0 0 0 0-2Z" />
      <path d="M8.6 10.9 15.4 7l.9 1.8-6.8 3.9-.9-1.8Zm0 2.2.9-1.8 6.8 3.9-.9 1.8-6.8-3.9Z" />
    </svg>
  );
}

export function IconCheck(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M9.5 16.2 5.3 12l-1.4 1.4 5.6 5.6L20.1 7.4 18.7 6 9.5 16.2Z" />
    </svg>
  );
}

export function IconClose(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.6 6.4 5Z" />
    </svg>
  );
}

export function IconRefresh(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M12 5a7 7 0 0 1 6.3 4H20V4h-2v2.2A9 9 0 1 0 21 12h-2a7 7 0 1 1-7-7Z" />
    </svg>
  );
}

export function IconHistory(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M12 4a8 8 0 1 1-6.9 4H3l3-3 3 3H6.2A6 6 0 1 0 12 6V4Z" />
      <path d="M11 8h2v4.6l3 1.7-1 1.8-4-2.2V8Z" />
    </svg>
  );
}

export function IconDownload(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M11 4h2v8.2l2.6-2.6 1.4 1.4-5 5-5-5 1.4-1.4L11 12.2V4ZM5 18h14v2H5v-2Z" />
    </svg>
  );
}

export function IconDocument(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M6 3h8l4 4v14H6V3Zm2 2v14h8V8h-3V5H8Zm6 .4V7h1.6L14 5.4ZM9 11h6v1.5H9V11Zm0 3h6v1.5H9V14Zm0 3h4v1.5H9V17Z" />
    </svg>
  );
}

export function IconBulletList(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M4 6.5a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3Zm4 .5h12v2H8V7Zm-4 5a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3Zm4 .5h12v2H8v-2Zm-4 5a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3Zm4 .5h12v2H8v-2Z" />
    </svg>
  );
}

export function IconNumberList(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M3 5h3v2H4v1h2v4H3V9h2V8H3V5Zm1 9h2v1H4v2h2v1H3v-4h1Zm3-7.5h14v2H7v-2Zm0 5h14v2H7v-2Zm0 5h14v2H7v-2Z" />
    </svg>
  );
}
