import { useEffect, useState } from "react";
import InspectionPosition from "../../inspections/InspectionPosition.jsx";
import "../../inspections/Inspection.css";
import { qualtrackRequest } from "../api.js";

export default function IssueVehiclePosition({ complaintId, vehicleName }) {
  const [vehicles, setVehicles] = useState(null);
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const path = "/complaints/" + complaintId + "/vehicle-position";

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const [catalog, result] = await Promise.all([
          fetch("/api/inspections/vehicles", { signal: controller.signal }).then((response) => {
            if (!response.ok) throw new Error("Vehicle models could not be loaded.");
            return response.json();
          }),
          qualtrackRequest(path, { signal: controller.signal }),
        ]);
        if (controller.signal.aborted) return;
        setVehicles(catalog);
        setSaved(result);
        setDraft(result);
      } catch (err) {
        if (!controller.signal.aborted) setError(err.message);
      }
    }
    load();
    return () => controller.abort();
  }, [path, vehicleName]);

  function change(model, position, preview) {
    setDraft({
      vehicle_model: model,
      defect_position: position,
      position_preview: preview,
      position_model_url: position?.kind === "3d"
        ? "/api/inspections/vehicles/" + model + "/models/" + position.version
        : null,
    });
    setNotice("");
    setError("");
  }

  async function save() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await qualtrackRequest(path, {
        method: "PUT",
        body: {
          version: saved.version,
          vehicle_model: draft.vehicle_model,
          defect_position: draft.defect_position,
          position_preview: draft.position_preview || null,
        },
      });
      setSaved(result);
      setDraft(result);
      setNotice("Vehicle position saved.");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const changed = draft !== saved;
  const selectedVehicle = vehicles?.find((vehicle) => vehicle.id === draft?.vehicle_model);
  const resolvedName = selectedVehicle?.name || saved?.vehicle_name || vehicleName || "this vehicle";
  const hasVehicleAsset = Boolean(selectedVehicle?.model_3d || Object.keys(selectedVehicle?.views || {}).length);

  return (
    <section className="qualtrack-vehicle-position" aria-label="Vehicle and defect location">
      <h3>Vehicle and defect location</h3>
      {!draft && !error && <p role="status">Loading vehicle models...</p>}
      {draft && (
        <>
          {selectedVehicle && <p className="qualtrack-meta qualtrack-vehicle-model">{selectedVehicle.name}</p>}
          {(hasVehicleAsset || draft.defect_position) && (
            <InspectionPosition vehicles={vehicles} disabled={busy} lockModel
              model={draft.vehicle_model} position={draft.defect_position}
              onChange={change}
              savedModelUrl={draft.position_model_url}
              openModelLabel="Open 3D model"
              showModelPreview />
          )}
          {!hasVehicleAsset && (
            <p className="qualtrack-meta qualtrack-vehicle-unavailable">3D model unavailable for {resolvedName}.</p>
          )}
          {changed && (
            <div className="qualtrack-vehicle-actions">
              <button type="button" className="inspection-primary" disabled={busy} onClick={save}>
                {busy ? "Saving..." : "Save"}
              </button>
              <button type="button" disabled={busy} onClick={() => { setDraft(saved); setError(""); }}>
                Discard
              </button>
            </div>
          )}
        </>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert" className="inspection-error">{error}</p>}
    </section>
  );
}
