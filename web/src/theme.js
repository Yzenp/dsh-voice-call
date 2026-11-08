export const theme = {
  colors: {
    bg: "#363636",
    iconDim: "#9b9b9b",
    // 未激活统一色（所有图标常态，2026-09-04 用户拍板"未激活一律灰"）
    iconBright: "#d7d7d7",
    // 激活统一色（字幕开/共享中）
    micGreen: "#6cc682",
    micGreenAA: "#76c78a",
    hangupRed: "#ff453a",
    textGray: "#a4a4a4",
    textWhite: "#ffffff",
    bubbleUserBg: "#424242",
    bubbleUserText: "#e3e3e3",
    dotBlue: "#6589ff",
    tooltipBg: "#444749",
    windowControl: "#ebebeb",
    pillDivider: "#4e4e4e",
    logoBlue: "#2353E2",
    // 实测品牌蓝（SVG 固定值；用户 2026-09-04 确认"这个蓝好看"）
    logoLight: "#9acdf8",
    ripple1: "#535353",
    ripple2: "#424242",
    ripple3: "#393939",
    indicator: "#d0d0d0"
  },
  size: {
    // 2026-09-04 用户拍板 ×2：卡片/胶囊过大 → 缩小 80%（当前 300×390/450、210×52 的 0.8 档）
    cardRadius: 28,
    statePage: { w: 240, h: 312 },
    subtitlePage: { w: 240, h: 360 },
    pill: { w: 190, h: 44, radius: 22 },
    entryButton: 30,
    logoDiscState: 104,
    logoDiscLoading: 72,
    miniAvatar: 26,
    dots: 10,
    bars: { w: 10, h: 26 },
    // 增长幅度加大：灵敏度（10px 点 → 26px 柱）
    bubbleDots: 6
  },
  layout: {
    // 打断控件：字号/图标改为与"请开始说话"一致（用户 2026-09-04 拍板）
    interrupt: { gap: 4, iconSize: 16, fontSize: 13 }
  }
};
export const posStorageKey = "dsh-voice-card-pos";
