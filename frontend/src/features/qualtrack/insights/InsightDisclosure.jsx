import { createContext, useContext, useId, useState } from "react";

const SectionsContext = createContext(null);

export function InsightSections({ children }) {
  const [expanded, setExpanded] = useState({});
  return (
    <SectionsContext.Provider value={{ expanded, setExpanded }}>
      <div className="qualtrack-insights">{children}</div>
    </SectionsContext.Provider>
  );
}

export default function InsightDisclosure({ sectionId, title, description, defaultOpen = false, nested = false, children }) {
  const { expanded, setExpanded } = useContext(SectionsContext);
  const contentId = useId();
  const headingId = useId();
  const open = expanded[sectionId] ?? defaultOpen;
  const Heading = nested ? "h3" : "h2";

  return (
    <section className={`insight-disclosure${nested ? " insight-disclosure-nested" : ""}`} aria-labelledby={headingId}>
      <Heading className="insight-disclosure-heading" id={headingId}>
        <button type="button" aria-expanded={open} aria-controls={contentId}
          onClick={() => setExpanded((current) => ({ ...current, [sectionId]: !(current[sectionId] ?? defaultOpen) }))}>
          <span className="insight-disclosure-label"><span>{title}</span>{description && <small>{description}</small>}</span>
          <span className="insight-disclosure-chevron" aria-hidden="true" />
        </button>
      </Heading>
      <div className="insight-disclosure-content" id={contentId} hidden={!open}>
        {open && children}
      </div>
    </section>
  );
}
