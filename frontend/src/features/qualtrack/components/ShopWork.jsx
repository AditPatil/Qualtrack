import { useEffect, useRef, useState } from "react";
import { newRequestId, qualtrackRequest } from "../api.js";
import ShopWorkHistory, { photoURL, stageLabel } from "./ShopWorkHistory.jsx";
import "./ShopWork.css";

const MAX_UPLOADS = 8;

function Editor({ task, config, editable }) {
  const path = `/complaints/${task.complaint_id}/one-pager/shop-work`;
  const [draft, setDraft] = useState(null);
  const [edits, setEdits] = useState({});
  const [author, setAuthor] = useState("");
  const [uploads, setUploads] = useState([]);
  const [selected, setSelected] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const requestId = useRef(null);
  const urls = useRef(new Set());

  function load(data) {
    setDraft(data);
    setEdits({});
    setSelected(data.work_history.flatMap((work) => work.photos).filter((photo) => photo.included).map((photo) => photo.id));
    requestId.current = null;
  }

  function clearUploads() {
    for (const url of urls.current) URL.revokeObjectURL(url);
    urls.current.clear();
    setUploads([]);
  }

  useEffect(() => {
    const controller = new AbortController();
    qualtrackRequest(path, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) load(data); })
      .catch((err) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [path, revision]);

  useEffect(() => {
    const active = urls.current;
    return () => { for (const url of active) URL.revokeObjectURL(url); active.clear(); };
  }, []);

  const previousPhotos = draft?.work_history.flatMap((record) => record.photos) || [];
  const ordinaryCount = draft?.photos.filter((photo) => photo.category === "plant_action" && photo.work_id == null).length || 0;
  const selectedCount = ordinaryCount + selected.length + uploads.filter((photo) => photo.included).length;
  const limit = draft?.photo_limit || 4;
  const changes = Object.fromEntries(Object.entries(edits).filter(([key, value]) => value !== draft?.values[key]));
  const selectionChanged = previousPhotos.some((photo) => selected.includes(photo.id) !== photo.included);
  const dirty = Object.keys(changes).length > 0 || uploads.length > 0 || selectionChanged;
  const canEdit = editable && draft && draft.shop_id === task.shop;

  function changed() {
    requestId.current = null;
    setNotice("");
  }

  function addFiles(event) {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    if (!files.length) return;
    if (uploads.length + files.length > MAX_UPLOADS || files.some((file) => file.size > 10 * 1024 * 1024)) {
      setError(`Up to ${MAX_UPLOADS} photos per update, 10 MB or smaller each.`);
      return;
    }
    let remaining = Math.max(0, limit - selectedCount);
    const next = files.map((file) => {
      const url = URL.createObjectURL(file);
      urls.current.add(url);
      return { file, url, caption: "", stage: "other", included: remaining-- > 0 };
    });
    setUploads((previous) => [...previous, ...next]);
    setError("");
    changed();
  }

  function updatePhoto(url, patch) {
    setUploads((previous) => previous.map((photo) => photo.url === url ? { ...photo, ...patch } : photo));
    changed();
  }

  function removePhoto(url) {
    URL.revokeObjectURL(url);
    urls.current.delete(url);
    setUploads((previous) => previous.filter((photo) => photo.url !== url));
    changed();
  }

  async function save(event) {
    event.preventDefault();
    if (busy || !dirty || selectedCount > limit) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      requestId.current ||= newRequestId();
      const body = new FormData();
      body.append("payload", JSON.stringify({ request_id: requestId.current, version: draft.version, task_id: task.id,
        shop: task.shop, author, changes, selected_existing: selected,
        photos: uploads.map(({ caption, stage, included }) => ({ caption, stage, included })) }));
      uploads.forEach((photo) => body.append("files", photo.file));
      const data = await qualtrackRequest(path, { method: "POST", body });
      clearUploads();
      load(data);
      setNotice("Shop work saved. The one-pager and vehicle history have been updated.");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function reload() {
    if (dirty && !window.confirm("Reload the saved one-pager and discard unsaved work?")) return;
    clearUploads();
    setDraft(null);
    setError("");
    setNotice("");
    setRevision((value) => value + 1);
  }

  return (
    <div className="shop-work-editor">
      {!draft && !error && <p role="status">Loading shared one-pager fields…</p>}
      {error && <p role="alert" className="shop-work-error">{error} <button type="button" onClick={reload} disabled={busy}>Reload saved fields</button></p>}
      {notice && <p role="status" className="shop-work-notice">{notice}</p>}
      {draft && editable && !canEdit && <p role="alert">This complaint is assigned to a different shop. Refresh the issue to edit.</p>}
      {canEdit && <form onSubmit={save}>
        <fieldset disabled={busy} className="shop-work-fields">
          <legend>Update one-pager fields</legend>
          <p className="shop-work-muted">These are the current shared values. Edit the relevant fields and save to update the one-pager. Previous values remain in the work history.</p>
          <label className="shop-work-author">Recorded by (optional)<input value={author} maxLength={120} onChange={(e) => { setAuthor(e.target.value); changed(); }} placeholder="Name" /></label>
          <div className="shop-work-field-grid">{draft.work_fields.map((field) => (
            <label className={field.multiline ? "shop-work-long" : undefined} key={field.key}>{field.key === "background" ? "Investigation findings / background" : field.label}
              {field.multiline ? <textarea rows={3} maxLength={field.limit} value={edits[field.key] ?? draft.values[field.key]} onChange={(e) => { setEdits((previous) => ({ ...previous, [field.key]: e.target.value })); changed(); }} />
                : <input maxLength={field.limit} value={edits[field.key] ?? draft.values[field.key]} onChange={(e) => { setEdits((previous) => ({ ...previous, [field.key]: e.target.value })); changed(); }} />}
            </label>
          ))}</div>
          <div className="shop-work-evidence">
            <h4>Work photographs</h4>
            <p className="shop-work-muted">{selectedCount} of {limit} plant action photos selected for the one-pager{ordinaryCount ? ` (${ordinaryCount} existing one-pager photos)` : ""}. All uploaded work photos are kept in history.</p>
            {selectedCount > limit && <p role="alert">Deselect photos to stay within the one-pager limit.</p>}
            <label className="shop-work-upload">Add before/after photos<input type="file" accept="image/jpeg,image/png,image/webp" multiple onChange={addFiles} disabled={uploads.length >= MAX_UPLOADS} /></label>
            {!!uploads.length && <div className="shop-work-photo-grid">{uploads.map((photo) => (
              <figure key={photo.url} className="shop-work-photo-edit">
                <img src={photo.url} alt={photo.file.name} /><figcaption>{photo.file.name}</figcaption>
                <label>Type<select value={photo.stage} onChange={(e) => updatePhoto(photo.url, { stage: e.target.value })}><option value="other">Work evidence</option><option value="before">Before</option><option value="after">After</option></select></label>
                <label>Description<textarea rows={2} maxLength={500} value={photo.caption} onChange={(e) => updatePhoto(photo.url, { caption: e.target.value })} /></label>
                <label className="shop-work-check"><input type="checkbox" checked={photo.included} onChange={(e) => updatePhoto(photo.url, { included: e.target.checked })} /> Include in one-pager</label>
                <button type="button" onClick={() => removePhoto(photo.url)}>Remove from update</button>
              </figure>
            ))}</div>}
            {!!previousPhotos.length && <details className="shop-work-existing"><summary>Manage previously uploaded photo selection ({previousPhotos.length})</summary>
              <div className="shop-work-photo-grid">{previousPhotos.map((photo) => (
                <figure key={photo.id} className="shop-work-photo-edit"><img src={photoURL(task.complaint_id, photo.id)} alt={photo.caption || photo.filename} loading="lazy" />
                  <figcaption>{stageLabel(photo.stage)} · {photo.caption || photo.filename}</figcaption>
                  <label className="shop-work-check"><input type="checkbox" checked={selected.includes(photo.id)} onChange={(e) => {
                    setSelected((previous) => e.target.checked ? [...previous, photo.id] : previous.filter((id) => id !== photo.id)); changed();
                  }} /> Include in one-pager</label>
                </figure>
              ))}</div>
            </details>}
          </div>
          <div className="shop-work-save"><button type="submit" disabled={!dirty || busy || selectedCount > limit}>{busy ? "Saving work…" : "Save shop work"}</button></div>
        </fieldset>
      </form>}
      {draft && <section className="shop-work-history-panel"><h4>Previous shop work</h4><ShopWorkHistory complaintId={task.complaint_id} records={draft.work_history} config={config} /></section>}
    </div>
  );
}

export default function ShopWork({ task, config, editable }) {
  const [opened, setOpened] = useState(false);
  const [started, setStarted] = useState(false);
  if (!task.complaint_id) return null;
  return (
    <section className="shop-work-section">
      <header><div><h3>Shop work</h3><p className="shop-work-muted">Record investigations, actions and photo evidence in the shared one-pager.</p></div>
        <button type="button" aria-expanded={opened} onClick={() => { setStarted(true); setOpened((value) => !value); }}>{opened ? "Hide shop work" : editable ? "Add / update shop work" : "View shop work"}</button>
      </header>
      {started && <div hidden={!opened}><Editor task={task} config={config} editable={editable} /></div>}
    </section>
  );
}
