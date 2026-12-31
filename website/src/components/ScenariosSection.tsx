import {
  Activity,
  Briefcase,
  CheckCircle2,
  Cpu,
  FileCheck2,
  GraduationCap,
  Users,
} from "lucide-react";
import { SCENARIOS, SECTION_INTROS, type ScenarioCard } from "../data/content";

function SceneIcon({ kind }: { kind: ScenarioCard["iconKey"] }) {
  const Icon =
    kind === "portfolio"
      ? Briefcase
      : kind === "risk"
        ? Activity
        : kind === "research"
          ? GraduationCap
          : kind === "circuit"
            ? Cpu
            : kind === "audit"
              ? FileCheck2
              : Users;
  return <Icon className="size-7 text-white/90" strokeWidth={1.7} />;
}

function BentoCard({
  card,
  className,
}: {
  card: ScenarioCard;
  className?: string;
}) {
  return (
    <div
      className={`group relative overflow-hidden rounded-[12px] bg-[#162038] ${className ?? ""}`}
    >
      <img
        src={card.image}
        alt={card.title}
        className="absolute inset-0 size-full object-cover transition-transform duration-500 group-hover:scale-105"
      />
      <div className="absolute inset-0 bg-gradient-to-b from-[#0A1328]/78 via-[#0A1328]/45 to-[#0A1328]/65 transition-opacity duration-300" />

      {/* Top header: white title + amber micro-underline + subtitle + right icon */}
      <div className="relative z-10 flex items-start justify-between p-6">
        <div>
          <h3 className="text-[22px] font-semibold leading-[30px] text-white">{card.title}</h3>
          <div className="mt-2.5 h-[3px] w-8 rounded-full bg-[#F59E0B]" />
          <p className="mt-2.5 text-[14px] leading-5 text-white/85">{card.subtitle}</p>
        </div>
        <SceneIcon kind={card.iconKey} />
      </div>

      {/* Hover white bottom overlay with 2x2 4-char tags matching mixin.zdxlz.com */}
      <div className="absolute inset-x-0 bottom-0 z-20 translate-y-full bg-white px-6 py-5 shadow-[0_-8px_24px_rgba(0,0,0,0.12)] transition-transform duration-300 ease-out group-hover:translate-y-0">
        <div className="grid grid-cols-2 gap-x-4 gap-y-2.5">
          {card.tags.map((tag) => (
            <div key={tag} className="flex items-center gap-2 text-[14px] font-medium text-[#171717]">
              <CheckCircle2 className="size-4 shrink-0 text-[#2B5AED]" />
              <span>{tag}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function ScenariosSection() {
  const [portfolio, risk, research, circuit, audit, team] = SCENARIOS;

  return (
    <section id="scenarios" className="bg-white py-[84px] lg:py-[96px]">
      <div className="mx-container px-4 sm:px-6 xl:px-0">
        <div className="mx-auto mb-[52px] max-w-2xl text-center">
          <h2 className="text-[32px] font-semibold leading-[46px] text-[#171717] sm:text-[34px]">
            应用场景
          </h2>
          <p className="mt-3 text-[15.5px] leading-[26px] text-[#595959]">
            {SECTION_INTROS.scenarios}
          </p>
        </div>

        {/* Asymmetric interlocking bento grid modeled on mixin.zdxlz.com 多场景触达 */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
          {/* Column 1: Tall + Short */}
          <div className="flex min-w-0 flex-col gap-5">
            <BentoCard card={portfolio} className="h-[340px]" />
            <BentoCard card={risk} className="h-[220px]" />
          </div>

          {/* Column 2: Short + Tall */}
          <div className="flex flex-col gap-5">
            <BentoCard card={circuit} className="h-[220px]" />
            <BentoCard card={research} className="h-[340px]" />
          </div>

          {/* Column 3: Tall + Short */}
          <div className="flex flex-col gap-5">
            <BentoCard card={audit} className="h-[340px]" />
            <BentoCard card={team} className="h-[220px]" />
          </div>
        </div>
      </div>
    </section>
  );
}
