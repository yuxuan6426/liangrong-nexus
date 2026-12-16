# 数据与成果使用说明

本包用于量融智枢算法成果的评审、阅读与本地复现。随包提供处理后数据、冻结面板、参数、模型状态、计算结果和来源索引。各项来源、父文件 SHA-256 与内容角色见 `provenance/package_sources.json`；全量处理后数据覆盖见 `data/coverage_manifest.json`。

软件源码的评审使用范围以随包 `COMPETITION_EVALUATION_NOTICE.md` 为准；依赖组件按各自许可使用，详见 `THIRD_PARTY_NOTICES.md`。第三方市场数据的权利由其权利人保留，本包的交付不扩大其原有授权范围。合成计算示例由固定随机种子生成，并在结果摘要中标记 `TEAM_SYNTHETIC_SIX_ASSET`。

冻结文件按原始字节保存。`data/experiment_registry.json` 内历史路径与执行身份用于来源追溯；统一入口按包内映射读取其对应内容。用户计算写入新的运行目录。硬件结果按随包回执中的设备、线路、Query ID、shots 与原执行身份解释。
