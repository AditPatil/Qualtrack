import { formatDateField } from "../dates.js";
import { useEffect, useState } from "react";
import { qualtrackRequest } from "../tasks/QualtrackTasks.jsx";
import ShopWorkHistory from "../components/ShopWorkHistory.jsx";

function PhotoPanel({ category, title, draft, path, busy, onUpload, onRemove }) {
  const photos = draft.photos.filter((photo) => photo.category === category);
  return (
    <section className="qualtrack-task">
      <h2>{title}</h2>
      <p>{photos.length} of {draft.photo_limit} photos</p>
      <label className="one-pager-upload">
        {category === "complaint" ? "Upload complaint photo" : "Upload plant action photo"}
        <input type="file" accept="image/jpeg,image/png,image/webp"
          disabled={busy || photos.length >= draft.photo_limit}
          onChange={(event) => {
            const file = event.target.files[0];
            event.target.value = "";
            if (file) onUpload(category, file);
          }} />
      </label>
      <div className="one-pager-photo-grid">
        {photos.map((photo) => (
          <figure key={photo.id}>
            <a href={"/api/qualtrack" + path + "/photos/" + photo.id} target="_blank" rel="noreferrer">
              <img src={"/api/qualtrack" + path + "/photos/" + photo.id} alt={photo.filename} />
            </a>
            <figcaption>{[photo.stage === "before" ? "Before" : photo.stage === "after" ? "After" : null, photo.caption || photo.filename].filter(Boolean).join(" · ")}</figcaption>
            <button type="button" disabled={busy} aria-label={"Remove " + photo.filename}
              onClick={() => onRemove(photo.id)}>{photo.work_id != null ? "Remove from one-pager" : "Remove"}</button>
          </figure>
        ))}
      </div>
    </section>
  );
}

export default function QualtrackOnePager({ id, shop }) {
  const [draft, setDraft] = useState(null);
  const [edits, setEdits] = useState({});
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const path = "/complaints/" + id + "/one-pager";
  const dirty = Object.keys(edits).some((key) => draft?.values[key] !== edits[key]);
  const wrongShop = shop && draft && shop !== draft.shop_id;

  useEffect(() => {
    const controller = new AbortController();
    qualtrackRequest(path, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setDraft(data); })
      .catch((err) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [path]);

  useEffect(() => {
    if (!dirty && !busy) return;
    function beforeUnload(event) {
      event.preventDefault();
      event.returnValue = true;
    }
    function beforeNavigate(event) {
      if (!window.confirm("Leave the one-pager? Unsaved changes may be lost.")) event.preventDefault();
    }
    window.addEventListener("beforeunload", beforeUnload);
    window.addEventListener("qualtrack:before-navigate", beforeNavigate);
    return () => {
      window.removeEventListener("beforeunload", beforeUnload);
      window.removeEventListener("qualtrack:before-navigate", beforeNavigate);
    };
  }, [busy, dirty]);

  async function run(label, operation) {
    if (busy) return;
    setBusy(label);
    setError("");
    setNotice("");
    try {
      await operation();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  function save(event) {
    event.preventDefault();
    run("Saving draft…", async () => {
      const overrides = { ...draft.overrides };
      for (const [key, value] of Object.entries(edits)) {
        if (value === draft.defaults[key]) delete overrides[key];
        else overrides[key] = value;
      }
      setDraft(await qualtrackRequest(path, { method: "PUT", body: { version: draft.version, overrides } }));
      setEdits({});
      setNotice("Draft saved.");
    });
  }

  function upload(category, file) {
    run("Uploading photo…", async () => {
      const body = new FormData();
      body.append("file", file);
      const photo = await qualtrackRequest(path + "/photos/" + category, { method: "POST", body });
      setDraft((current) => ({ ...current, photos: [...current.photos, photo] }));
      setNotice("Photo uploaded.");
    });
  }

  function remove(photoId) {
    run("Removing photo…", async () => {
      const linked = draft.photos.find((photo) => photo.id === photoId)?.work_id != null;
      await qualtrackRequest(path + "/photos/" + photoId + "?version=" + draft.version, { method: "DELETE" });
      setDraft((current) => ({ ...current, version: current.version + (linked ? 1 : 0), photos: current.photos.filter((photo) => photo.id !== photoId),
        work_history: current.work_history?.map((record) => ({ ...record, photos: record.photos.map((photo) => photo.id === photoId ? { ...photo, included: false } : photo) })) }));
      setNotice("Photo removed.");
    });
  }

  return (
    <div className="qualtrack-one-pager">
      <h1>Complaint #{id} one-pager</h1>
      {draft && !wrongShop && <p className="qualtrack-meta">{[draft.model, draft.shop].filter(Boolean).join(" · ")}</p>}
      {!draft && !error && <p role="status">Loading one-pager…</p>}
      {wrongShop && <p role="alert">This complaint is assigned to a different shop. Open it from Quality.</p>}
      {error && <p role="alert">{error}</p>}
      {(busy || notice) && <p role="status">{busy || notice}</p>}
      {draft && !wrongShop && (
        <>
          <form onSubmit={save}>
            <div className="one-pager-toolbar">
              <button type="submit" disabled={!dirty || !!busy}>Save draft</button>
              {dirty || busy ? <span>{dirty ? "Save your draft to export." : "Finishing update…"}</span> : (
                <>
                  <a href={"/api/qualtrack" + path + "/export.xlsx"} download>Export Excel</a>
                  <a href={"/api/qualtrack" + path + "/export.pptx"} download>Export PowerPoint</a>
                </>
              )}
            </div>
            {draft.sections.map((section) => (
              <fieldset className="qualtrack-task one-pager-section" key={section.label} disabled={!!busy}>
                <legend>{section.label}</legend>
                <div className="one-pager-fields">
                  {section.fields.map((field) => {
                    const value = edits[field.key] ?? formatDateField(field.label, draft.values[field.key]);
                    const props = { value, maxLength: field.limit, placeholder: "Pending",
                      onChange: (event) => {
                        const { value } = event.target;
                        setEdits((current) => ({ ...current, [field.key]: value }));
                      } };
                    return (
                      <label key={field.key} className={field.multiline ? "one-pager-long-field" : undefined}>
                        {field.label}
                        {field.multiline ? <textarea rows={3} {...props} /> : <input {...props} />}
                      </label>
                    );
                  })}
                </div>
              </fieldset>
            ))}
          </form>
          <div className="one-pager-photos">
            {Object.entries(draft.photo_categories).map(([category, label]) => (
              <PhotoPanel key={category} category={category} title={label} draft={draft} path={path}
                onUpload={upload} onRemove={remove} busy={!!busy} />
            ))}
          </div>
          {!!draft.work_history?.length && <section className="qualtrack-task one-pager-section">
            <h2>Shop work history</h2>
            <ShopWorkHistory complaintId={id} records={draft.work_history} />
          </section>}
        </>
      )}
    </div>
  );
}
