import { ArrowRight, Check, Copy, Cpu, Download, Layers, Shield } from "lucide-react";
import { useEffect, useState } from "react";
import { DOWNLOAD_CONFIG } from "../config/download";
import { CORE_PILLARS, HERO_SLIDES } from "../data/content";
import { copyText } from "../lib/clipboard";

function PillarIcon({ kind }: { kind: "precision" | "collab" | "hardware" }) {
  const Icon = kind === "precision" ? Shield : kind === "collab" ? Layers : Cpu;
  return (
    <div className="relative flex size-[54px] shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-[#5B8DEF] via-[#2B5AED] to-[#1A43C7] text-white shadow-[0_8px_18px_-6px_rgba(43,90,237,0.45)]">
      <div className="pointer-events-none absolute inset-0 rounded-2xl bg-gradient-to-tr from-transparent via-white/15 to-white/35" />
      <Icon className="relative size-6" strokeWidth={1.8} />
    </div>
  );
}

export function HeroSection() {
  const [index, setIndex] = useState(0);
  const [copied, setCopied] = useState(false);
  const slide = HERO_SLIDES[index] ?? HERO_SLIDES[0];

  useEffect(() => {
    const timer = window.setInterval(() => {
      setIndex((prev) => (prev + 1) % HERO_SLIDES.length);
    }, 6800);
    return () => window.clearInterval(timer);
  }, []);

  const handleCopyCode = async () => {
    const ok = await copyText(DOWNLOAD_CONFIG.accessCode);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2200);
    }
  };

  return (
    <section id="top">
      {/* Main 640px Hero Banner matching mixin.zdxlz.com */}
      <div className="mx-hero-bg relative overflow-hidden">
        <div className="mx-container relative flex min-h-[580px] flex-col justify-center px-4 pb-16 pt-14 sm:px-6 lg:min-h-[640px] lg:py-0 xl:px-0">
          <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12">
            {/* Left ~50% copy + pill CTAs */}
            <div className="min-w-0 lg:col-span-6">
              <p className="text-[17px] leading-7 text-[#171717] sm:text-[18px]">
                {slide.eyebrowPrefix}
                <span className="font-semibold text-[#2B5AED]">{slide.eyebrowHighlight}</span>
                {slide.eyebrowSuffix ?? ""}
              </p>

              <h1 className="mt-3 text-[34px] font-semibold leading-[1.24] tracking-tight text-[#171717] sm:text-[42px]">
                {slide.headline}
              </h1>

              <p className="mt-5 max-w-[532px] text-[16px] leading-[28px] text-[#404040]">
                {slide.description}
              </p>

              <div className="mt-9 flex flex-wrap items-center gap-4">
                <a
                  href={DOWNLOAD_CONFIG.downloadUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex h-[50px] cursor-pointer items-center gap-3 rounded-full bg-[#2B5AED] pl-3.5 pr-7 text-[16px] font-medium text-white shadow-[0_10px_24px_-8px_rgba(43,90,237,0.55)] transition-all hover:bg-[#1F4CE0]"
                >
                  <span className="flex size-7 items-center justify-center rounded-full bg-white text-[#2B5AED]">
                    <Download className="size-4" />
                  </span>
                  <span>{slide.primaryCta}</span>
                </a>

                {slide.secondaryCta && slide.secondaryHref && (
                  <a
                    href={slide.secondaryHref}
                    className="inline-flex h-[50px] cursor-pointer items-center gap-3 rounded-full bg-white pl-3.5 pr-7 text-[16px] font-medium text-[#2B5AED] shadow-[0_8px_22px_-10px_rgba(23,23,23,0.16)] transition-all hover:bg-[#F8FAFF]"
                  >
                    <span className="flex size-7 items-center justify-center rounded-full bg-[#2B5AED] text-white">
                      <ArrowRight className="size-4" />
                    </span>
                    <span>{slide.secondaryCta}</span>
                  </a>
                )}
              </div>

              {/* Clean inline access-code pill & quick jump to all 3 download channels */}
              <div className="mt-5 flex flex-wrap items-center gap-x-3 gap-y-2 text-[13.5px] text-[#595959]">
                <span className="inline-flex items-center gap-1.5">
                  <span>天翼访问码</span>
                  <button
                    type="button"
                    onClick={handleCopyCode}
                    className={`inline-flex cursor-pointer items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono text-[12.5px] font-medium transition-colors ${
                      copied
                        ? "border-emerald-500/40 bg-emerald-50 text-emerald-700"
                        : "border-[#2B5AED]/25 bg-white/85 text-[#2B5AED] hover:border-[#2B5AED]/60 hover:bg-white"
                    }`}
                  >
                    <span>{copied ? "已复制" : DOWNLOAD_CONFIG.accessCode}</span>
                    {copied ? <Check className="size-3" /> : <Copy className="size-3" />}
                  </button>
                </span>
                <span className="text-[#CBD5E1]" aria-hidden="true">
                  |
                </span>
                <a
                  href="#download"
                  className="text-[#404040] transition-colors hover:text-[#2B5AED]"
                >
                  夸克网盘 · GitHub 直链 →
                </a>
              </div>
            </div>

            {/* Right ~50% floating 3D blue-white tech visual */}
            <div className="flex min-w-0 items-center justify-center lg:col-span-6 lg:justify-end">
              <img
                key={slide.id}
                src={slide.image}
                alt={slide.imageAlt}
                className="max-h-[450px] w-full max-w-[580px] object-contain drop-shadow-[0_24px_42px_rgba(43,90,237,0.18)] transition-opacity duration-300"
              />
            </div>
          </div>

          {/* Bottom-centered dash indicators */}
          <div className="mt-8 flex items-center justify-center gap-2.5 lg:absolute lg:bottom-6 lg:left-1/2 lg:mt-0 lg:-translate-x-1/2">
            {HERO_SLIDES.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                aria-label={`切换到第 ${idx + 1} 屏`}
                onClick={() => setIndex(idx)}
                className={`h-[4px] cursor-pointer rounded-full transition-all ${
                  idx === index ? "w-7 bg-[#2B5AED]" : "w-5 bg-[#2B5AED]/25 hover:bg-[#2B5AED]/45"
                }`}
              />
            ))}
          </div>
        </div>
      </div>

      {/* 100px #F4F6FD 3-Column Core Pillars Strip */}
      <div className="bg-[#F4F6FD]">
        <div className="mx-container grid divide-y divide-[#2B5AED]/12 px-4 sm:px-6 md:grid-cols-3 md:divide-x md:divide-y-0 xl:px-0">
          {CORE_PILLARS.map((pillar) => (
            <div
              key={pillar.title}
              className="flex items-center justify-start gap-4 py-6 md:justify-center md:py-[23px]"
            >
              <PillarIcon kind={pillar.iconKey} />
              <div>
                <div className="text-[18px] font-medium leading-[26px] text-[#171717]">
                  {pillar.title}
                </div>
                <div className="mt-0.5 text-[14px] leading-[22px] text-[#595959]">
                  {pillar.subtitle}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
