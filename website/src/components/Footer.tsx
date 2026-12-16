import { DOWNLOAD_CONFIG } from "../config/download";

export function Footer() {
  return (
    <footer className="bg-[#101216] text-white">
      <div className="mx-container px-4 sm:px-6 xl:px-0">
        {/* Top Navigation Grid — symmetrical 4 columns × 3 items */}
        <div className="grid gap-10 pb-14 pt-16 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <div className="text-[18px] font-medium text-white">产品导航</div>
            <ul className="mt-4 space-y-2.5 text-[15px] text-white/70">
              <li>
                <a href="#top" className="transition-colors hover:text-white">
                  首页
                </a>
              </li>
              <li>
                <a href="#advantages" className="transition-colors hover:text-white">
                  产品优势
                </a>
              </li>
              <li>
                <a href="#capabilities" className="transition-colors hover:text-white">
                  产品功能
                </a>
              </li>
            </ul>
          </div>

          <div>
            <div className="text-[18px] font-medium text-white">业务应用</div>
            <ul className="mt-4 space-y-2.5 text-[15px] text-white/70">
              <li>
                <a href="#scenarios" className="transition-colors hover:text-white">
                  应用场景
                </a>
              </li>
              <li>
                <a href="#evidence" className="transition-colors hover:text-white">
                  核心实证
                </a>
              </li>
              <li>
                <a href="#download" className="transition-colors hover:text-white">
                  下载安装
                </a>
              </li>
            </ul>
          </div>

          <div>
            <div className="text-[18px] font-medium text-white">下载通道</div>
            <ul className="mt-4 space-y-2.5 text-[15px] text-white/70">
              <li>
                <a
                  href={DOWNLOAD_CONFIG.downloadUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="transition-colors hover:text-white"
                >
                  天翼云盘（访问码 {DOWNLOAD_CONFIG.accessCode}）
                </a>
              </li>
              <li>
                <a
                  href={DOWNLOAD_CONFIG.quarkUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="transition-colors hover:text-white"
                >
                  夸克网盘下载
                </a>
              </li>
              <li>
                <a
                  href={DOWNLOAD_CONFIG.githubDirectUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="transition-colors hover:text-white"
                >
                  GitHub Release（{DOWNLOAD_CONFIG.version}）
                </a>
              </li>
            </ul>
          </div>

          <div>
            <div className="text-[18px] font-medium text-white">技术生态</div>
            <ul className="mt-4 space-y-2.5 text-[15px] text-white/70">
              <li>
                <a
                  href="https://qc.zdxlz.com/"
                  target="_blank"
                  rel="noreferrer"
                  className="transition-colors hover:text-white"
                >
                  天衍量子计算云平台
                </a>
              </li>
              <li>
                <a
                  href={DOWNLOAD_CONFIG.repoUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="transition-colors hover:text-white"
                >
                  项目主页与产品说明
                </a>
              </li>
              <li>开放标准 Agent Skills</li>
            </ul>
          </div>
        </div>

        {/* Brand Divider Row */}
        <div className="flex flex-col items-start justify-between gap-4 border-t border-white/10 py-6 sm:flex-row sm:items-center">
          <div className="flex items-center gap-3">
            <img
              src="./brand-logo.png"
              alt="量融智枢"
              className="size-8 rounded-lg object-cover"
            />
            <div>
              <div className="text-[16px] font-semibold tracking-wide text-white">
                {DOWNLOAD_CONFIG.productName}
              </div>
              <div className="text-[12px] text-white/55">{DOWNLOAD_CONFIG.subtitle}</div>
            </div>
          </div>

          <div className="text-[14px] text-white/60">
            {DOWNLOAD_CONFIG.platform} · {DOWNLOAD_CONFIG.fileName}（{DOWNLOAD_CONFIG.fileSize}）
          </div>
        </div>

        {/* Bottom Copyright */}
        <div className="border-t border-white/10 py-5 text-center text-[13px] text-white/50">
          © 2026 {DOWNLOAD_CONFIG.productName}（LiangRong Nexus · GNU AGPL-3.0）
        </div>
      </div>
    </footer>
  );
}
