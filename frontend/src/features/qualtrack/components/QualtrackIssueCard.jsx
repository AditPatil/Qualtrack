import { useEffect, useId, useRef, useState } from "react";

export function IssueDialog({ title, issueId, referenceType, priority, badge, status, onClose, children }) {
  const dialog = useRef(null);
  const headingId = useId();

  useEffect(() => {
    if (!dialog.current.open) dialog.current.showModal();
  }, []);

  function close() {
    dialog.current.close();
    onClose();
  }

  return (
    <dialog
      ref={dialog}
      className="qualtrack-issue-dialog"
      aria-labelledby={headingId}
      onCancel={(event) => {
        if (event.target !== dialog.current) return;
        event.preventDefault();
        close();
      }}
    >
      <header className="qualtrack-issue-dialog-heading">
        <div className="qualtrack-issue-dialog-title">
          <h2 id={headingId}>{title}</h2>
          <span>{referenceType} #{issueId}</span>
        </div>
        <div className="qualtrack-issue-dialog-actions">
          {badge && <span className={"qualtrack-priority " + (priority || "")}>{badge}</span>}
          <span className="qualtrack-issue-status" data-status={status?.toLowerCase()}>{status}</span>
          <button type="button" onClick={close}>Close</button>
        </div>
      </header>
      <div className="qualtrack-issue-dialog-body">{children}</div>
    </dialog>
  );
}

export function IssueList({ children }) {
  return (
    <div className="qualtrack-issue-list" role="region" aria-label="Issues" tabIndex={0}>
      <table>
        <thead>
          <tr><th scope="col">Issue</th><th scope="col">Complaint</th><th scope="col">Vehicle history</th><th scope="col">Category</th><th scope="col">Status</th></tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export default function IssueCard({
  title, issueId, referenceType, shop, priority, priorityLabel, administrativeReason, status, text, vin, vehicleHistory, children,
}) {
  const [open, setOpen] = useState(false);
  const badge = priority ? priorityLabel || priority : administrativeReason;
  const metadata = [title, vin || (referenceType === "Complaint" && "VIN not recorded"), shop && shop !== title && shop].filter(Boolean);

  return (
    <tr className="qualtrack-issue-card qualtrack-issue-row" onClick={(event) => {
      if (!event.target.closest("button, a, dialog")) setOpen(true);
    }}>
      <td className="qualtrack-row-reference">#{issueId}</td>
      <td>
        <button type="button" className="qualtrack-row-complaint"
          aria-label={`View issue #${issueId}: ${text || title}`} aria-haspopup="dialog" onClick={() => setOpen(true)}>
          {text || title}
        </button>
        {!!metadata.length && <span className="qualtrack-row-meta">{metadata.join(" · ")}</span>}
        {open && <IssueDialog title={title} issueId={issueId} referenceType={referenceType}
          priority={priority} badge={badge} status={status} onClose={() => setOpen(false)}>
          {children}
        </IssueDialog>}
      </td>
      <td>{vehicleHistory || "—"}</td>
      <td>{badge ? <span className={"qualtrack-priority " + (priority || "")}>{badge}</span> : "—"}</td>
      <td><span className="qualtrack-issue-status" data-status={status?.toLowerCase()}>{status}</span></td>
    </tr>
  );
}
