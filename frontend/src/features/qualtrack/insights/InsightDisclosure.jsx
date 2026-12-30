import { Children, cloneElement, createContext, useCallback, useContext, useEffect, useId, useRef, useState } from "react";

const SectionsContext = createContext(null);

export function insightAnchorId(sectionId) {
  return `insight-${encodeURIComponent(sectionId)}`;
}

function anchorHref(sectionId) {
  return `#${encodeURIComponent(insightAnchorId(sectionId))}`;
}

function findIndexEntry(entries, hash, ancestors = []) {
  for (const entry of entries) {
    const path = entry.disclosure === false ? ancestors : [...ancestors, entry.id];
    if (anchorHref(entry.id) === hash) return { entry, path };
    const child = entry.children && findIndexEntry(entry.children, hash, path);
    if (child) return child;
  }
  return null;
}

function IndexLinks({ entries, active, onNavigate, branches, setBranches, ancestors = [] }) {
  return (
    <ul className="insights-index-links">
      {entries.map((entry) => {
        const path = entry.disclosure === false ? ancestors : [...ancestors, entry.id];
        const hasChildren = !!entry.children?.length;
        const listId = `index-children-${encodeURIComponent(entry.id)}`;
        const containsActive = hasChildren && !!findIndexEntry(entry.children, anchorHref(active || ""));
        const open = hasChildren && (branches[entry.id] ?? (entry.children.length <= 6 || containsActive));
        return (
          <li key={entry.id}>
            <div className="insights-index-row">
              <a href={anchorHref(entry.id)} aria-current={active === entry.id ? "location" : undefined}
                onClick={(event) => {
                  if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                  event.preventDefault();
                  if (hasChildren) setBranches((current) => ({ ...current, [entry.id]: true }));
                  onNavigate(entry, path);
                }}>{entry.label}</a>
              {hasChildren && <button type="button" className="insights-index-branch" aria-expanded={open} aria-controls={listId}
                aria-label={`${open ? "Collapse" : "Expand"} ${entry.label} in report index`}
                onClick={() => setBranches((current) => ({ ...current, [entry.id]: !open }))}>
                <span className="insight-disclosure-chevron" aria-hidden="true" />
              </button>}
            </div>
            {hasChildren && <div id={listId} hidden={!open}>
              <IndexLinks entries={entry.children} active={active} onNavigate={onNavigate} branches={branches} setBranches={setBranches} ancestors={path} />
            </div>}
          </li>
        );
      })}
    </ul>
  );
}

function InsightIndex({ entries, active, onNavigate }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [branches, setBranches] = useState({});
  const listId = useId();
  return (
    <nav className="insights-index" aria-label="Report index">
      <h2 className="insights-index-title">Report index</h2>
      <button type="button" className="insights-index-toggle" aria-expanded={mobileOpen} aria-controls={listId}
        onClick={() => setMobileOpen((value) => !value)}>
        Report index <span aria-hidden="true" className="insight-disclosure-chevron" />
      </button>
      <div className="insights-index-content" id={listId} data-open={mobileOpen}>
        <IndexLinks entries={entries} active={active} branches={branches} setBranches={setBranches} onNavigate={(entry, path) => {
          setMobileOpen(false);
          onNavigate(entry, path);
        }} />
      </div>
    </nav>
  );
}

export function InsightSections({ children, index }) {
  const [expanded, setExpanded] = useState({});
  const [active, setActive] = useState(null);
  const [destination, setDestination] = useState(null);
  const handledHash = useRef(null);

  const navigateTo = useCallback((entry, path) => {
    setExpanded((current) => {
      const next = { ...current };
      for (const id of path) next[id] = true;
      return next;
    });
    setActive(entry.id);
    setDestination({ id: entry.id });
    const hash = anchorHref(entry.id);
    handledHash.current = hash;
    if (window.location.hash !== hash) window.history.replaceState(window.history.state, "", hash);
  }, []);

  const closeCard = useCallback((sectionId, groupId) => {
    setActive(groupId);
    setDestination({ id: sectionId });
    const hash = anchorHref(groupId);
    handledHash.current = hash;
    window.history.replaceState(window.history.state, "", hash);
  }, []);

  // A copied index link also works when the report and its parent sections start collapsed.
  useEffect(() => {
    function followHash() {
      const hash = window.location.hash;
      if (!hash) {
        handledHash.current = null;
        return;
      }
      if (handledHash.current === hash) return;
      const match = findIndexEntry(index, hash);
      if (match) navigateTo(match.entry, match.path);
    }
    followHash();
    window.addEventListener("hashchange", followHash);
    return () => window.removeEventListener("hashchange", followHash);
  }, [index, navigateTo]);

  useEffect(() => {
    if (!destination) return;
    const target = document.getElementById(insightAnchorId(destination.id));
    if (!target) return;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [destination]);

  return (
    <SectionsContext.Provider value={{ expanded, setExpanded, active, navigateTo, closeCard }}>
      <div className="insights-layout">
        <InsightIndex entries={index} active={active} onNavigate={navigateTo} />
        <div className="qualtrack-insights">{children}</div>
      </div>
    </SectionsContext.Provider>
  );
}

// The card uses the same data and chart component as its full-width detail view.
export function InsightCard({ sectionId, title, description, children, selected, onOpen }) {
  const titleId = useId();
  return (
    <article id={selected ? undefined : insightAnchorId(sectionId)} tabIndex={-1}
      className={`insight-card${selected ? " insight-card-selected" : ""}`} aria-labelledby={titleId}>
      <h3 id={titleId}><button type="button" aria-expanded={selected} onClick={onOpen}>
        <span>{title}</span><span className="insight-card-expand" aria-hidden="true">{selected ? "−" : "↗"}</span>
      </button></h3>
      <div className="insight-card-preview" aria-hidden="true">{cloneElement(children, { preview: true })}</div>
      {description && <p className="insight-card-summary">{description}</p>}
    </article>
  );
}

export function InsightGallery({ groupId, children }) {
  const { active, navigateTo, closeCard } = useContext(SectionsContext);
  const cards = Children.toArray(children);
  const selected = cards.find((card) => card.props.sectionId === active);
  const detailHeading = useId();
  return (
    <div className="insight-gallery">
      {selected && <section key={selected.props.sectionId} className="insight-gallery-detail" id={insightAnchorId(selected.props.sectionId)} tabIndex={-1} aria-labelledby={detailHeading}>
        <header><h3 id={detailHeading}>{selected.props.title}</h3>
          <button type="button" onClick={() => closeCard(selected.props.sectionId, groupId)}>Close chart</button>
        </header>
        {selected.props.children}
      </section>}
      <div className="insight-gallery-grid">
        {cards.map((card) => cloneElement(card, {
          selected: card === selected,
          onOpen: () => card === selected ? closeCard(card.props.sectionId, groupId) : navigateTo({ id: card.props.sectionId }, [card.props.sectionId]),
        }))}
      </div>
    </div>
  );
}

export default function InsightDisclosure({ sectionId, title, description, defaultOpen = false, nested = false, children }) {
  const { expanded, setExpanded } = useContext(SectionsContext);
  const contentId = useId();
  const headingId = useId();
  const open = expanded[sectionId] ?? defaultOpen;
  const Heading = nested ? "h3" : "h2";

  return (
    <section id={insightAnchorId(sectionId)} tabIndex={-1}
      className={`insight-disclosure${nested ? " insight-disclosure-nested" : ""}`} aria-labelledby={headingId}>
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
