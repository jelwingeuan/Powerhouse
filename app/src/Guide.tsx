import { Keys } from "./Keys";
import { Disclaimer, Section } from "./today/parts";
import "./pages.css";

/** Guide: how Powerhouse works, a section each. */
export default function Guide() {
  return (
    <main className="page">
      <header className="top">
        <h1 className="section-title">Guide</h1>
      </header>
      <div className="board">
        <Section title="Keys" sub="Every action works without a pointer">
          <Keys />
        </Section>
        <Disclaimer />
      </div>
    </main>
  );
}
