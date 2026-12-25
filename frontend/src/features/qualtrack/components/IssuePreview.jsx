import { useState } from "react";

export default function IssuePreview({ text }) {
  const [expanded, setExpanded] = useState(false);
  const expandable = text.length > 100 || text.includes("\n");
  return (
    <>
      <p className={"qualtrack-complaint-text" + (expandable && !expanded ? " qualtrack-issue-clamp" : "")}>{text}</p>
      {expandable && (
        <button className="qualtrack-link qualtrack-issue-expand" type="button" aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}>{expanded ? "Show less" : "Show more"}</button>
      )}
    </>
  );
}
