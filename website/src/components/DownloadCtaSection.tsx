import { Check, CloudDownload, Copy, Download, HardDriveDownload } from "lucide-react";
import { useState } from "react";
import { DOWNLOAD_CONFIG } from "../config/download";
import { copyText } from "../lib/clipboard";

export function DownloadCtaSection() {
  const [copied, setCopied] = useState(false);

  const handleCopyCode = async () => {
    const ok = await copyText(DOWNLOAD_CONFIG.accessCode);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2200);
    }
  };

  return (
    <section id="download" className="mx-cta-bg py-[92px] lg:py-[104px]">
      <div className="mx-container px-4 text-center sm:px-6 xl:px-0">
        <h2 className="text-[32px] font-semibold leading-[46px] text-[#171717] sm:text-[36px]">
          赋能金融智能决策
        </h2>

        <div className="mx-auto mt-4 flex max-w-xl items-center justify-center gap-5">
          <span className="h-px flex-1 bg-[#CBD5E1]" />
          <span className="text-[16px] text-[#404040]">{DOWNLOAD_CONFIG.subtitle}</span>
          <span className="h-px flex-1 bg-[#CBD5E1]" />
        </div>

        {/* Horizontal 3-channel download bar (no modal) */}
        <div className="mt-9 flex flex-wrap items-center justify-center gap-3.5">
          {/* Primary Channel: 天翼云盘 + inline copyable access code */}
          <div className="inline-flex max-w-full flex-wrap items-stretch overflow-hidden rounded-[8px] shadow-[0_10px_24px_-8px_rgba(43,90,237,0.48)] sm:h-[48px] sm:flex-nowrap">
            <a
              href={DOWNLOAD_CONFIG.downloadUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex min-h-[46px] flex-1 cursor-pointer items-center justify-center gap-2 bg-[#2B5AED] px-5 text-[15px] font-medium text-white transition-colors hover:bg-[#1F4CE0] sm:flex-none sm:px-6"
            >
              <CloudDownload className="size-4 shrink-0" />
              <span>天翼云盘下载</span>
            </a>
            <button
              type="button"
              onClick={handleCopyCode}
              title="点击复制天翼云盘访问码"
              className={`inline-flex min-h-[46px] cursor-pointer items-center justify-center gap-1.5 border-l px-4 font-mono text-[13.5px] font-medium transition-colors ${
                copied
                  ? "border-emerald-400/40 bg-emerald-600 text-white"
                  : "border-white/20 bg-[#1E47CC] text-white/95 hover:bg-[#193DB3]"
              }`}
            >
              <span>{copied ? "已复制" : `访问码 ${DOWNLOAD_CONFIG.accessCode}`}</span>
              {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
            </button>
          </div>

          {/* Secondary Channel 1: 夸克网盘 */}
          <a
            href={DOWNLOAD_CONFIG.quarkUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-[48px] cursor-pointer items-center gap-2 rounded-[8px] border border-[#2B5AED]/50 bg-white px-6 text-[15px] font-medium text-[#2B5AED] shadow-[0_6px_16px_-10px_rgba(43,90,237,0.25)] transition-colors hover:border-[#2B5AED] hover:bg-[#F4F6FD]"
          >
            <HardDriveDownload className="size-4 shrink-0" />
            <span>夸克网盘下载</span>
          </a>

          {/* Secondary Channel 2: GitHub Release Direct */}
          <a
            href={DOWNLOAD_CONFIG.githubDirectUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-[48px] cursor-pointer items-center gap-2 rounded-[8px] border border-[#CBD5E1] bg-white px-6 text-[15px] font-medium text-[#171717] transition-colors hover:border-[#2B5AED]/60 hover:bg-[#F8FAFF] hover:text-[#2B5AED]"
          >
            <Download className="size-4 shrink-0" />
            <span>GitHub 直链下载</span>
          </a>
        </div>

        {/* Compact installer spec & release notes link */}
        <div className="mt-6 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[13.5px] text-[#595959]">
          <span>{DOWNLOAD_CONFIG.platform}</span>
          <span className="text-[#CBD5E1]" aria-hidden="true">
            ·
          </span>
          <span>
            {DOWNLOAD_CONFIG.fileName}（{DOWNLOAD_CONFIG.fileSize}）
          </span>
          <span className="text-[#CBD5E1]" aria-hidden="true">
            ·
          </span>
          <a
            href={DOWNLOAD_CONFIG.releasesUrl}
            target="_blank"
            rel="noreferrer"
            className="text-[#2B5AED] transition-opacity hover:opacity-80"
          >
            查看 {DOWNLOAD_CONFIG.version} 发布说明
          </a>
        </div>
      </div>
    </section>
  );
}
