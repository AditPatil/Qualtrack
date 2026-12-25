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

export default function IssueCard({
  title, issueId, referenceType, shop, priority, priorityLabel, administrativeReason, status, text, vehicleHistory, children,
}) {
  const [open, setOpen] = useState(false);
  const headingId = useId();
  const actionId = useId();
  const badge = priority ? priorityLabel || priority : administrativeReason;

  return (
    <article className="qualtrack-issue-card">
      <header className="qualtrack-issue-heading">
        <div>
          <h3 id={headingId}>{title} <small className="qualtrack-issue-reference">#{issueId}</small></h3>
          {shop && <p className="qualtrack-issue-shop">{shop}</p>}
        </div>
        <span className="qualtrack-issue-status">{status}</span>
      </header>
      <p className="qualtrack-issue-preview qualtrack-issue-clamp">{text}</p>
      {vehicleHistory}
      <footer className="qualtrack-issue-actions">
        {badge && <span className={"qualtrack-priority " + (priority || "")}>{badge}</span>}
        <button type="button" className="qualtrack-issue-open" id={actionId}
          aria-labelledby={actionId + " " + headingId} aria-haspopup="dialog" onClick={() => setOpen(true)}>
          View issue
        </button>
      </footer>
      {open && <IssueDialog title={title} issueId={issueId} referenceType={referenceType}
        priority={priority} badge={badge} status={status} onClose={() => setOpen(false)}>
        {children}
      </IssueDialog>}
    </article>
  );
}
