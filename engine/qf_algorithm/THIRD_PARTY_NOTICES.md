# 第三方组件与许可证说明

依赖版本由 `uv.lock` 锁定，完整组件名和版本见 CycloneDX `SBOM.cdx.json`。下表列出源码包直接使用的运行与验证依赖；实际安装时还应保留各发行包携带的许可证正文。

| 组件 | 锁定版本 | 许可证 |
|---|---:|---|
| cqlib | 1.3.11 | Apache-2.0 |
| filetype | 1.2.0 | MIT |
| h5py | 3.16.0 | BSD-3-Clause |
| numpy | 2.4.6 | BSD-3-Clause、0BSD、MIT、Zlib、CC0-1.0组合声明 |
| openpyxl | 3.1.5 | MIT |
| pandas | 3.0.3 | BSD-3-Clause |
| pandera | 0.32.1 | MIT |
| pyarrow | 25.0.0 | Apache-2.0 |
| pydantic | 2.12.5 | MIT |
| pypdf | 6.14.2 | BSD-3-Clause |
| scikit-learn | 1.9.0 | BSD-3-Clause |
| scipy | 1.17.1 | BSD系列许可，发行包含完整声明 |
| statsmodels | 0.14.6 | BSD系列许可 |
| pytest | 9.0.1 | MIT |
| ruff | 0.14.7 | MIT |
| TypeScript | 5.9.3 | Apache-2.0 |

本包的Node评审运行入口只使用Node.js标准库；TypeScript仅用于合同构建和类型检查。Node.js运行时适用其自身许可证。量子硬件SDK及平台服务仍受其发行许可和平台条款约束。
