const stages = [
  {
    name: "RTL Design",
    detail: "Author and version the RTL that starts every flow.",
  },
  {
    name: "Design Verification",
    detail: "Prove behavior with regressions tied to each revision.",
  },
  {
    name: "Logic Synthesis",
    detail: "Turn RTL into gates with reproducible runs.",
  },
  {
    name: "Design for Test",
    detail: "Insert and validate scan and test structures.",
  },
  {
    name: "Static Timing Analysis",
    detail: "Close timing with metrics tracked per run.",
  },
  {
    name: "Place and Route",
    detail: "Build the physical layout and iterate to closure.",
  },
  {
    name: "Signoff and Tapeout",
    detail: "Validate every artifact before release.",
  },
];

export function FlowStages() {
  return (
    <section className="section" id="flow">
      <div className="container">
        <header className="section__header">
          <p className="eyebrow">The flow</p>
          <h2>Seven stages, one connected pipeline.</h2>
          <p className="section__lede">
            Dependencies are configurable, stages run in parallel, and feedback
            loops stay visible from first RTL to final signoff.
          </p>
        </header>
        <ol className="flow-grid">
          {stages.map((stage, index) => (
            <li className="flow-card" key={stage.name}>
              <span className="flow-card__index">
                {String(index + 1).padStart(2, "0")}
              </span>
              <h3>{stage.name}</h3>
              <p>{stage.detail}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
