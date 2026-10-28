import { CallToAction } from "../components/CallToAction";
import { Features } from "../components/Features";
import { FlowStages } from "../components/FlowStages";
import { Footer } from "../components/Footer";
import { Hero } from "../components/Hero";
import { NavBar } from "../components/NavBar";

export function HomePage() {
  return (
    <div className="theme-light">
      <NavBar />
      <main id="top">
        <Hero />
        <FlowStages />
        <Features />
        <CallToAction />
      </main>
      <Footer />
    </div>
  );
}
