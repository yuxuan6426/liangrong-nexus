import { AdvantagesSection } from "./components/AdvantagesSection";
import { CapabilitiesSection } from "./components/CapabilitiesSection";
import { DownloadCtaSection } from "./components/DownloadCtaSection";
import { FloatingDock } from "./components/FloatingDock";
import { Footer } from "./components/Footer";
import { HeroSection } from "./components/HeroSection";
import { Navbar } from "./components/Navbar";
import { ScenariosSection } from "./components/ScenariosSection";
import { StatsBannerSection } from "./components/StatsBannerSection";

export default function App() {
  return (
    <div className="min-h-screen bg-white text-[#171717]">
      <Navbar />
      <main>
        <HeroSection />
        <AdvantagesSection />
        <CapabilitiesSection />
        <ScenariosSection />
        <StatsBannerSection />
        <DownloadCtaSection />
      </main>
      <Footer />
      <FloatingDock />
    </div>
  );
}
