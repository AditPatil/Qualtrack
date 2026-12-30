import { formatDateTime } from "../dates.js";
import "./ShopWork.css";

export function photoURL(complaintId, photoId) {
  return `/api/qualtrack/complaints/${complaintId}/one-pager/photos/${photoId}`;
}

export function stageLabel(stage) {
  return stage === "before" ? "Before" : stage === "after" ? "After" : "Work evidence";
}

export default function ShopWorkHistory({ complaintId, records, config }) {
  if (!records?.length) return <p className="shop-work-muted">No shop work updates recorded yet.</p>;
  const shops = config?.shop_labels || config?.shops || {};
  return (
    <ol className="shop-work-history">
      {records.map((record) => (
        <li key={record.id}>
          <header><strong>{shops[record.shop] || record.shop.replaceAll("_", " ")}</strong>
            <span>{formatDateTime(record.created_at)}{record.author ? ` · ${record.author}` : ""}</span>
          </header>
          {!!record.changes.length && <dl className="shop-work-changes">{record.changes.map((change) => (
            <div key={change.key}><dt>{change.label}</dt><dd>{change.value || "Cleared"}</dd>
              {change.previous && change.previous !== change.value && <dd><details><summary>Previous value</summary><p>{change.previous}</p></details></dd>}
            </div>
          ))}</dl>}
          {!record.changes.length && !record.photos.length && <p>One-pager photo selection updated.</p>}
          {!!record.photos.length && <div className="shop-work-photo-grid">{record.photos.map((photo) => (
            <figure key={photo.id}>
              <a href={photoURL(complaintId, photo.id)} target="_blank" rel="noreferrer"><img src={photoURL(complaintId, photo.id)} alt={photo.caption || photo.filename} loading="lazy" /></a>
              <figcaption><strong>{stageLabel(photo.stage)}</strong> · {photo.caption || photo.filename}<br />
                <span>{photo.included ? "On one-pager" : "Work history only"}</span>
              </figcaption>
            </figure>
          ))}</div>}
        </li>
      ))}
    </ol>
  );
}
