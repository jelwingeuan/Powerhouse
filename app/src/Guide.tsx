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
        <Section title="What next" sub="Today opens with the first of these that applies">
          <ol>
            <li>An alert to acknowledge, a stop breach first.</li>
            <li>A feed that stopped, when you can fix it. Then setup that isn't finished.</li>
            <li>The end-of-day questions, until the next open. After that they come below number 4.</li>
            <li>A plan a gate is blocking, nearest to its trigger first. Then a plan that ends within two trading days.</li>
            <li>Your first plan, while you have none.</li>
            <li>A plan that couldn't be checked, or a watchlist that's still empty.</li>
          </ol>
          <p>When none applies, it says nothing needs you and this is a normal day.</p>
        </Section>
        <Disclaimer />
      </div>
    </main>
  );
}
