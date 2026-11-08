import React from "react";
const S = ({ size = 20, color, children, fill = "none", style, ...rest }) => <svg
  {...rest}
  width={size}
  height={size}
  viewBox="0 0 24 24"
  fill={fill}
  stroke="currentColor"
  strokeWidth="1.8"
  strokeLinecap="round"
  strokeLinejoin="round"
  style={{ color, display: "block", ...style }}
>
    {children}
  </svg>;
export const IconPhone = (p) => <S {...p}>
    <path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z" />
  </S>;
export const IconScreen = (p) => <S {...p}>
    <rect x="3" y="3.5" width="18" height="12.5" rx="3.5" />
    <path d="M12 17.2 L8.2 21.5 L15.8 21.5 Z" fill="currentColor" stroke="none" />
  </S>;
export const IconQuote = ({ color, bg = "#363636", size = 20, style, ...rest }) => <svg {...rest} width={size} height={size} viewBox="0 0 24 24" style={{ color, display: "block", ...style }}>
    <path
  fill="currentColor"
  d="M12 2.5C6.2 2.5 2.5 6.5 2.5 11.2c0 2.9 1.6 5.5 4 7.1l-1.2 3.4c-.1.4.3.7.6.5l4-2.1c.7.2 1.4.3 2.1.3 5.8 0 9.5-4 9.5-8.9S17.8 2.5 12 2.5z"
/>
    {
  /* 内部两个引号：豆包截图是右引号对（"），用 matrix(-1,0,0,1,24,0) 把左引号 path 水平镜像成右引号 */
}
    <g transform="matrix(-1,0,0,1,24,0)">
      <path fill={bg} d="M9.2 8.6c-1.9.5-3.2 2.1-3.2 4.2 0 1.7 1 2.8 2.3 2.8 1.2 0 2.1-.9 2.1-2.1 0-1.1-.8-1.9-1.7-2.1.3-1.1 1.1-1.9 2.1-2.3z" />
      <path fill={bg} d="M16.2 8.6c-1.9.5-3.2 2.1-3.2 4.2 0 1.7 1 2.8 2.3 2.8 1.2 0 2.1-.9 2.1-2.1 0-1.1-.8-1.9-1.7-2.1.3-1.1 1.1-1.9 2.1-2.3z" />
    </g>
  </svg>;
export const IconMic = ({ color, size = 20, style, ...rest }) => <svg {...rest} width={size} height={size} viewBox="0 0 24 24" style={{ color, display: "block", ...style }}>
    <rect x="9" y="2" width="6" height="11" rx="3" fill="currentColor" />
    <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    <path d="M12 18v3" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
  </svg>;
export const IconMicOff = ({ color, slashColor, size = 20, style, ...rest }) => <svg {...rest} width={size} height={size} viewBox="0 0 24 24" style={{ color, display: "block", ...style }}>
    <rect x="9" y="2" width="6" height="11" rx="3" fill="currentColor" />
    <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    <path d="M12 18v3" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    <path d="M3.5 3.5l17 17" stroke={slashColor || "#ff453a"} strokeWidth="2" strokeLinecap="round" />
  </svg>;
export const IconHangup = (p) => <S {...p} fill="currentColor" stroke="none">
    <path d="M12 8C6.8 8 2.7 11.1 2.5 15.2c0 .7.5 1.3 1.2 1.3h2.5c.7 0 1.2-.5 1.3-1.2.1-1 .3-1.8.7-2.3.3-.4 1-.7 1.8-.9.6-.1 1.3-.2 2-.2s1.4.1 2 .2c.8.2 1.5.5 1.8.9.4.5.6 1.3.7 2.3.1.7.6 1.2 1.3 1.2h2.5c.7 0 1.2-.6 1.2-1.3C21.3 11.1 17.2 8 12 8z" />
  </S>;
export const IconInterrupt = (p) => <S {...p}>
    <circle cx="12" cy="12" r="9" />
    <rect x="8" y="8" width="8" height="8" rx="2" fill="currentColor" stroke="none" />
  </S>;
export const IconCopy = (p) => <S {...p}>
    <rect x="9" y="9" width="11" height="11" rx="2" />
    <path d="M5 15V5a2 2 0 0 1 2-2h10" />
  </S>;
export const IconExpand = (p) => <S {...p}>
    <path d="M9.5 4H4v5.5" />
    <path d="M4 4l7 7" />
    <path d="M14.5 20H20v-5.5" />
    <path d="M20 20l-7-7" />
  </S>;
export const IconMinus = (p) => <S {...p}>
    <path d="M5 12h14" />
  </S>;
export const IconClose = (p) => <S {...p}>
    <path d="M6 6l12 12M18 6L6 18" />
  </S>;
