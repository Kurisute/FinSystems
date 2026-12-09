export interface MacroSeriesMeta {
  id: string;
  shortLabel: string;
  fullName: string;
  region: "US" | "CN";
  group: "US_RATES" | "CN_RATES" | "INFLATION";
  nativeFreq: "DAILY" | "MONTHLY";
  stepCurve?: boolean;
  categoryTag: string;
  color: string;
  dashed?: boolean;
  roleDesc: string;
}

export const MACRO_SERIES_CATALOG: MacroSeriesMeta[] = [
  {
    id: "US_SOFR",
    shortLabel: "美国SOFR",
    fullName: "美国有担保隔夜融资利率 (SOFR)",
    region: "US",
    group: "US_RATES",
    nativeFreq: "DAILY",
    categoryTag: "美元回购基准",
    color: "#22d3ee",
    roleDesc: "以美债为抵押的隔夜回购市场日度成交利率（NY Fed 每日发布），替代 LIBOR 的全球美元流动性基准",
  },
  {
    id: "US_EFFR",
    shortLabel: "美国EFFR",
    fullName: "美国有效联邦基金利率 (EFFR)",
    region: "US",
    group: "US_RATES",
    nativeFreq: "DAILY",
    categoryTag: "银行间无担保",
    color: "#818cf8",
    dashed: true,
    roleDesc: "美国存款机构间无担保隔夜拆借日度成交中位利率；SOFR-EFFR 日度利差走阔反映回购资金趋紧",
  },
  {
    id: "US_FFR",
    shortLabel: "美联储FFR上限",
    fullName: "美联储联邦基金目标利率 (上限)",
    region: "US",
    group: "US_RATES",
    nativeFreq: "DAILY",
    stepCurve: true,
    categoryTag: "FOMC政策上限",
    color: "#60a5fa",
    roleDesc: "FOMC 议息会议设定的联邦基金利率走廊上限（阶梯曲线），全球风险资产总阀门",
  },
  {
    id: "US_2Y",
    shortLabel: "美债2Y",
    fullName: "美国2年期国债收益率",
    region: "US",
    group: "US_RATES",
    nativeFreq: "DAILY",
    categoryTag: "联储预期风向标",
    color: "#c084fc",
    dashed: true,
    roleDesc: "每个交易日更新的短端美债收益率，对未来 1~2 年美联储加息/降息路径预期最敏感",
  },
  {
    id: "US_10Y",
    shortLabel: "美债10Y",
    fullName: "美国10年期国债收益率",
    region: "US",
    group: "US_RATES",
    nativeFreq: "DAILY",
    categoryTag: "全球/港股折现锚",
    color: "#38bdf8",
    roleDesc: "每个交易日更新的全球风险资产与港股科技龙头 DCF 估值分母端核心无风险利率锚",
  },
  {
    id: "CN_SHIBOR_ON",
    shortLabel: "SHIBOR隔夜",
    fullName: "中国隔夜SHIBOR同业拆放利率",
    region: "CN",
    group: "CN_RATES",
    nativeFreq: "DAILY",
    categoryTag: "国内隔夜资金面",
    color: "#fbbf24",
    roleDesc: "全国银行间同业拆借中心每个交易日发布的隔夜拆放利率，对标美国 SOFR/EFFR，高频反映银行体系流动性松紧",
  },
  {
    id: "CN_SHIBOR_1W",
    shortLabel: "SHIBOR 1W",
    fullName: "中国1周(7D)SHIBOR拆放利率",
    region: "CN",
    group: "CN_RATES",
    nativeFreq: "DAILY",
    categoryTag: "跨周资金价格",
    color: "#f472b6",
    dashed: true,
    roleDesc: "每个交易日发布的 7 天期银行间同业拆放利率，贴近央行 7 天逆回购政策利率走廊中枢",
  },
  {
    id: "CN_LPR_1Y",
    shortLabel: "中国1Y LPR",
    fullName: "中国1年期LPR贷款市场报价利率",
    region: "CN",
    group: "CN_RATES",
    nativeFreq: "MONTHLY",
    stepCurve: true,
    categoryTag: "企业信贷基准",
    color: "#f59e0b",
    roleDesc: "国内实体企业短期信贷定价基准，每月 20 日由人民银行授权公布（日/周视图按生效阶梯延展）",
  },
  {
    id: "CN_LPR_5Y",
    shortLabel: "中国5Y LPR",
    fullName: "中国5年期以上LPR (房贷锚)",
    region: "CN",
    group: "CN_RATES",
    nativeFreq: "MONTHLY",
    stepCurve: true,
    categoryTag: "中长期/按揭锚",
    color: "#fb7185",
    dashed: true,
    roleDesc: "国内居民中长期按揭贷款与企业中长期资本开支融资成本核心定价锚（每月 20 日报价）",
  },
  {
    id: "CN_2Y",
    shortLabel: "中债2Y",
    fullName: "中国2年期国债收益率",
    region: "CN",
    group: "CN_RATES",
    nativeFreq: "DAILY",
    categoryTag: "国内短端国债",
    color: "#34d399",
    dashed: true,
    roleDesc: "每个交易日更新的国内短端无风险国债收益率，结合 10Y 国债可高频观测收益率曲线陡峭化/平坦化",
  },
  {
    id: "CN_10Y",
    shortLabel: "中债10Y",
    fullName: "中国10年期国债收益率",
    region: "CN",
    group: "CN_RATES",
    nativeFreq: "DAILY",
    categoryTag: "A股DCF折现锚",
    color: "#ef4444",
    roleDesc: "每个交易日更新的 A 股核心资产 DCF 估值无风险利率锚（估值引擎内置 ≥2.0% 保守保底保护）",
  },
  {
    id: "US_CPI_YOY",
    shortLabel: "美国CPI同比",
    fullName: "美国CPI未季调同比增速",
    region: "US",
    group: "INFLATION",
    nativeFreq: "MONTHLY",
    categoryTag: "美国通胀",
    color: "#a855f7",
    roleDesc: "按月发布的美国终端消费通胀同比增速，直接制约美联储降息节奏与美元实际利率",
  },
  {
    id: "CN_CPI_YOY",
    shortLabel: "中国CPI同比",
    fullName: "中国CPI居民消费价格同比",
    region: "CN",
    group: "INFLATION",
    nativeFreq: "MONTHLY",
    categoryTag: "国内消费通胀",
    color: "#f97316",
    roleDesc: "按月发布的国内终端消费价格同比；10Y国债减 CPI 可近似观测国内实际无风险利率",
  },
  {
    id: "CN_PPI_YOY",
    shortLabel: "中国PPI同比",
    fullName: "中国PPI工业生产者出厂价格同比",
    region: "CN",
    group: "INFLATION",
    nativeFreq: "MONTHLY",
    categoryTag: "工业品价格周期",
    color: "#10b981",
    roleDesc: "按月发布的工业品出厂价格同比，领先反映 A 股中上游顺周期名义盈利拐点与上下游利润剪刀差",
  },
];

export const MACRO_META_BY_ID: Record<string, MacroSeriesMeta> = Object.fromEntries(
  MACRO_SERIES_CATALOG.map((m) => [m.id, m])
);

export const DEFAULT_RATE_CHART_IDS = [
  "US_SOFR",
  "US_FFR",
  "US_10Y",
  "CN_SHIBOR_ON",
  "CN_LPR_1Y",
  "CN_10Y",
];

export const DEFAULT_INFLATION_CHART_IDS = [
  "US_CPI_YOY",
  "CN_CPI_YOY",
  "CN_PPI_YOY",
];
