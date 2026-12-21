export interface HeroSlide {
  id: string;
  eyebrowPrefix: string;
  eyebrowHighlight: string;
  eyebrowSuffix?: string;
  headline: string;
  description: string;
  primaryCta: string;
  secondaryCta?: string;
  secondaryHref?: string;
  image: string;
  imageAlt: string;
}

export interface CorePillar {
  title: string;
  subtitle: string;
  iconKey: "precision" | "collab" | "hardware";
}

export interface AdvantageItem {
  title: string;
  description: string;
  icon: string;
}

export interface CapabilityTab {
  id: string;
  title: string;
  description: string;
  highlights: [string, string];
  stageImage: string;
  stageAlt: string;
  stageBadge: string;
  stageCaption: string;
  iconKey: "workbench" | "tianyan" | "bridge" | "audit";
}

export interface ScenarioCard {
  id: string;
  title: string;
  subtitle: string;
  image: string;
  tags: [string, string, string, string];
  iconKey: "portfolio" | "risk" | "research" | "circuit" | "audit" | "team";
}

export interface StatCard {
  value: string;
  label: string;
  detail: string;
}

export const HERO_SLIDES: HeroSlide[] = [
  {
    id: "main",
    eyebrowPrefix: "融合 ",
    eyebrowHighlight: "量子计算与多智能体协同",
    eyebrowSuffix: " 的",
    headline: "量融智枢，赋能金融智能决策",
    description:
      "面向高维离散组合优化与风控决策难题，将金融风险图建模、量子线路求解与四角色专家工作台融为一体。",
    primaryCta: "天翼云盘下载",
    secondaryCta: "查看产品功能",
    secondaryHref: "#capabilities",
    image: "./art/hero-slide-1.png?v=20261216b",
    imageAlt: "量融智枢量子金融桌面工作台主视觉",
  },
  {
    id: "tianyan",
    eyebrowPrefix: "直连 ",
    eyebrowHighlight: "中国电信天衍量子计算云平台",
    headline: "量融智枢 × 天衍超导量子云",
    description:
      "原生集成天衍连接密钥管理与硬件拓扑编译链路，打通本地量化建模、超导真机执行与测量回执对账全流程。",
    primaryCta: "天翼云盘下载",
    secondaryCta: "核心实证规模",
    secondaryHref: "#evidence",
    image: "./art/hero-slide-2.png?v=20261216b",
    imageAlt: "量融智枢对接天衍超导量子计算云平台主视觉",
  },
];

export const CORE_PILLARS: CorePillar[] = [
  {
    title: "精确建模",
    subtitle: "风险图与哈密顿量双精度恒等",
    iconKey: "precision",
  },
  {
    title: "多智协同",
    subtitle: "四位专职智能体高效分工联动",
    iconKey: "collab",
  },
  {
    title: "真机实证",
    subtitle: "天衍超导云端直连与统计审计",
    iconKey: "hardware",
  },
];

export const SECTION_INTROS = {
  advantages: "贯通金融建模、量子求解、智能协同与本地交付全链路，让前沿量子算法真正服务日常投研决策",
  capabilities: "围绕协同调度、量子云接、数学建模与真机审计四大核心模块，打造开箱即用的桌面决策闭环",
  scenarios: "面向金融资管、风险控制、高校科研与量子算法工程团队，提供结构化专业场景支撑",
  evidence: "基于真实市场面板与天衍-287 超导量子真机归档数据，构建全流程可量化验证的能力基线",
};

export const ADVANTAGES: AdvantageItem[] = [
  {
    title: "双精度数学映射，误差可控",
    description:
      "将收益预测、收缩协方差与换手摩擦等价转为 QUBO 与 Ising 哈密顿量，12,516 个状态严格恒等一致。",
    icon: "./art/adv-1.png?v=20261216b",
  },
  {
    title: "四角色智能协同，开箱即用",
    description:
      "预置量融统筹官、量化风控师、量子编译专家与实验审计官四位专职智能体，自然语言高效调度全链路任务。",
    icon: "./art/adv-2.png?v=20261216b",
  },
  {
    title: "拓扑感知编译，高效低耗",
    description:
      "融合固定基数 XY-QAOA 与资源感知架构搜索，实现零 SWAP 拓扑映射，压缩二比特门与深度并生成 QCIS。",
    icon: "./art/adv-3.png?v=20261216b",
  },
  {
    title: "原生桌面部署，灵活安全",
    description:
      "Windows 桌面客户端一键安装启动，集成 7 项开放标准量子金融技能与天衍密钥管理，适配私有投研与实训。",
    icon: "./art/adv-4.png?v=20261216b",
  },
];

export const CAPABILITY_TABS: CapabilityTab[] = [
  {
    id: "workbench",
    title: "多角色智能工作台",
    description:
      "全新 Swiss-Grid 蓝白品牌工作台，内置 6 枚定制角色/实验室 SVG 图标与 Ctrl+B 沉浸侧栏收纳，展开式量子金融工具链逐条呈现环境检视、天衍探测与行情拉取耗时。",
    highlights: ["Swiss-Grid · 6 枚定制 SVG", "Ctrl+B 沉浸侧栏 · 展开式工具链"],
    stageImage: "./art/cap-1.png?v=20261221",
    stageAlt: "量融智枢 v2.3.0 多角色智能工作台与展开式量子金融工具链实景",
    stageBadge: "v2.3.0 工作台实景",
    stageCaption: "四角色定制 SVG 图标、Ctrl+B 沉浸侧栏与展开式 6 步量子金融工具链",
    iconKey: "workbench",
  },
  {
    id: "tianyan",
    title: "天衍量子云与数据源",
    description:
      "原生集成中国电信天衍量子计算云平台、Tushare Pro 金融行情接口与 13 家本地/国内官方大模型矩阵，支持一键连通验真、全中文设置面板与自动密钥脱敏。",
    highlights: ["天衍 12+ 台算力直连", "Tushare 与国产模型矩阵"],
    stageImage: "./art/cap-2.png?v=20261221",
    stageAlt: "量融智枢 v2.3.0 天衍量子云与 Tushare Pro 实时连通验真设置实景",
    stageBadge: "v2.3.0 数据与算力实景",
    stageCaption: "中国电信天衍超导量子云、Tushare Pro 与国产大模型一键连通验真",
    iconKey: "tianyan",
  },
  {
    id: "bridge",
    title: "风险图与数学桥",
    description:
      "贯通防前视决策时钟、Ledoit-Wolf 收缩协方差与有向风险溢出图，精准完成金融优化目标向量子 Ising 哈密顿量的恒等转换。",
    highlights: ["4.16×10⁻¹⁷ 映射精度", "12,516 态严格恒等"],
    stageImage: "./art/cap-3.png?v=20261216c",
    stageAlt: "金融风险溢出图向 QUBO 与 Ising 哈密顿量映射等距 3D 架构图",
    stageBadge: "数学建模架构",
    stageCaption: "有向风险溢出图向 QUBO / Ising 哈密顿量精确转换",
    iconKey: "bridge",
  },
  {
    id: "audit",
    title: "线路编译与统计审计",
    description:
      "集成固定基数 XY-QAOA 变分编译与零 SWAP 拓扑映射，同步完成天衍-287 真机 1,000 线路回执计数核验、分布散度与 Holm-Bonferroni 显著性检验。",
    highlights: ["零 SWAP · QCIS 编译", "1,024,000 Shots 配对审计"],
    stageImage: "./art/cap-4.png?v=20261216c",
    stageAlt: "XY-QAOA 线路编译与天衍-287 超导真机配对统计审计等距 3D 架构图",
    stageBadge: "编译与审计架构",
    stageCaption: "固定基数 XY-QAOA 编译与天衍-287 真机回执统计对账",
    iconKey: "audit",
  },
];

export const SCENARIOS: ScenarioCard[] = [
  {
    id: "portfolio",
    title: "组合投资优化",
    subtitle: "公募基金、券商自营、资管机构",
    image: "./art/scene-1.png?v=20261216b",
    tags: ["离散选股", "基数约束", "换手控制", "组合再平衡"],
    iconKey: "portfolio",
  },
  {
    id: "risk",
    title: "风险传导分析",
    subtitle: "金融机构风控与研究部门",
    image: "./art/scene-2.png?v=20261216b",
    tags: ["收缩协方差", "溢出网络", "尾部评估", "波动监测"],
    iconKey: "risk",
  },
  {
    id: "research",
    title: "量化科研教学",
    subtitle: "高等院校、重点实验室、研究院",
    image: "./art/scene-3.png?v=20261216b",
    tags: ["算法复现", "课程实训", "论文实证", "技能扩展"],
    iconKey: "research",
  },
  {
    id: "circuit",
    title: "量子线路编译",
    subtitle: "量子软件与算法工程团队",
    image: "./art/scene-4.png?v=20261216b",
    tags: ["拓扑映射", "噪声感知", "门数压缩", "真机提交"],
    iconKey: "circuit",
  },
  {
    id: "audit",
    title: "实验回执审计",
    subtitle: "模型验证与量化内审团队",
    image: "./art/scene-6.png?v=20261216b",
    tags: ["计数守恒", "散度校验", "显著检验", "谱系追踪"],
    iconKey: "audit",
  },
  {
    id: "team",
    title: "多专家协同投研",
    subtitle: "跨学科金融工程与量化团队",
    image: "./art/scene-5.png?v=20261216b",
    tags: ["任务编排", "过程留痕", "纪要导出", "知识沉淀"],
    iconKey: "team",
  },
];

export const STATS_ITEMS: StatCard[] = [
  { value: "1,000 条", label: "天衍真机线路", detail: "1,024,000 次超导真机采样" },
  { value: "999 条", label: "云端配对验证", detail: "31,464 项配对指标零偏差" },
  { value: "4.16×10⁻¹⁷", label: "数学映射精度", detail: "12,516 个组合状态严格恒等" },
  { value: "7 项", label: "开放标准技能", detail: "覆盖建模、编译与统计审计" },
];
