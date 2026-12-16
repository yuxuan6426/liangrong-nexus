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
    image: "./art/hero-slide-1.png",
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
    image: "./art/hero-slide-2.png",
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
    icon: "./art/adv-1.png",
  },
  {
    title: "四角色智能协同，开箱即用",
    description:
      "预置量融统筹官、量化风控师、量子编译专家与实验审计官四位专职智能体，自然语言高效调度全链路任务。",
    icon: "./art/adv-2.png",
  },
  {
    title: "拓扑感知编译，高效低耗",
    description:
      "融合固定基数 XY-QAOA 与资源感知架构搜索，实现零 SWAP 拓扑映射，压缩二比特门与深度并生成 QCIS。",
    icon: "./art/adv-3.png",
  },
  {
    title: "原生桌面部署，灵活安全",
    description:
      "Windows 桌面客户端一键安装启动，集成 7 项开放标准量子金融技能与天衍密钥管理，适配私有投研与实训。",
    icon: "./art/adv-4.png",
  },
];

export const CAPABILITY_TABS: CapabilityTab[] = [
  {
    id: "workbench",
    title: "多角色智能工作台",
    description:
      "四位专职专家与协作实验室频道实时联动，自然语言串联组合筛选、线路求解与审计核验，关键结论自动留痕。",
    highlights: ["四位专职角色分工", "多频道并行协同"],
    stageImage: "./art/cap-1.png",
    stageAlt: "量融智枢多角色智能工作台蓝白 3D 产品示意",
    stageBadge: "协同工作台",
    stageCaption: "多智能体任务编排与对话决策空间",
    iconKey: "workbench",
  },
  {
    id: "tianyan",
    title: "天衍量子云接入",
    description:
      "统一管理主流大模型引擎与中国电信天衍连接密钥，在桌面端快捷联通超导量子计算真机与云端仿真算力。",
    highlights: ["天衍密钥统一管理", "仿真与真机一键联通"],
    stageImage: "./art/cap-2.png",
    stageAlt: "量融智枢对接中电信天衍量子计算云平台示意",
    stageBadge: "量子云连接",
    stageCaption: "中国电信天衍超导量子云安全接入",
    iconKey: "tianyan",
  },
  {
    id: "bridge",
    title: "风险图与数学桥",
    description:
      "贯通防前视决策时钟、收缩协方差估计与有向风险溢出图，精准完成金融优化目标向量子哈密顿量的恒等转换。",
    highlights: ["4.16×10⁻¹⁷ 映射精度", "有向风险溢出建模"],
    stageImage: "./art/cap-3.png",
    stageAlt: "金融风险网络向量子 QUBO 与 Ising 哈密顿量映射示意",
    stageBadge: "数学建模引擎",
    stageCaption: "金融风险图向 QUBO / Ising 哈密顿量转换",
    iconKey: "bridge",
  },
  {
    id: "audit",
    title: "线路编译与统计审计",
    description:
      "集成固定基数 XY-QAOA 变分求解与资源感知编译，同步完成天衍回执计数核验、分布散度分析与显著性检验。",
    highlights: ["零 SWAP 硬件映射", "Holm 多重显著检验"],
    stageImage: "./art/cap-4.png",
    stageAlt: "固定基数 XY-QAOA 线路编译与统计审计示意",
    stageBadge: "编译与审计",
    stageCaption: "XY-QAOA 线路编译与天衍回执对账",
    iconKey: "audit",
  },
];

export const SCENARIOS: ScenarioCard[] = [
  {
    id: "portfolio",
    title: "组合投资优化",
    subtitle: "公募基金、券商自营、资管机构",
    image: "./art/scene-1.png",
    tags: ["离散选股", "基数约束", "换手控制", "组合再平衡"],
    iconKey: "portfolio",
  },
  {
    id: "risk",
    title: "风险传导分析",
    subtitle: "金融机构风控与研究部门",
    image: "./art/scene-2.png",
    tags: ["收缩协方差", "溢出网络", "尾部评估", "波动监测"],
    iconKey: "risk",
  },
  {
    id: "research",
    title: "量化科研教学",
    subtitle: "高等院校、重点实验室、研究院",
    image: "./art/scene-3.png",
    tags: ["算法复现", "课程实训", "论文实证", "技能扩展"],
    iconKey: "research",
  },
  {
    id: "circuit",
    title: "量子线路编译",
    subtitle: "量子软件与算法工程团队",
    image: "./art/scene-4.png",
    tags: ["拓扑映射", "噪声感知", "门数压缩", "真机提交"],
    iconKey: "circuit",
  },
  {
    id: "audit",
    title: "实验回执审计",
    subtitle: "模型验证与量化内审团队",
    image: "./art/scene-6.png",
    tags: ["计数守恒", "散度校验", "显著检验", "谱系追踪"],
    iconKey: "audit",
  },
  {
    id: "team",
    title: "多专家协同投研",
    subtitle: "跨学科金融工程与量化团队",
    image: "./art/scene-5.png",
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
