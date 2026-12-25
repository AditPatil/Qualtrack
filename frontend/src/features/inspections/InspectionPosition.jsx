import { lazy, Suspense, useEffect, useRef, useState } from "react";

export const SurfaceDialog = lazy(() => import("./InspectionSurfaceDialog.jsx"));

const SIDES = ["left", "right", "front", "back"];

export function sideLabel(side) {
  return side[0].toUpperCase() + side.slice(1);
}

function withinImage(value) {
  return Math.max(0, Math.min(1, value));
}

function MarkDefectDialog({ vehicle, position, onUse, onCancel, onModelView }) {
  const [side, setSide] = useState(position?.side || "left");
  const [marker, setMarker] = useState(position);
  const [imageState, setImageState] = useState("loading");
  const dialog = useRef(null);
  const image = useRef(null);
  const visibleMarker = marker?.side === side ? marker : null;

  useEffect(() => {
    if (!dialog.current.open) dialog.current.showModal();
  }, []);

  function selectSide(nextSide) {
    if (side === nextSide) return;
    setImageState("loading");
    setSide(nextSide);
  }

  function place(event) {
    if (event.detail === 0) {
      if (!visibleMarker) setMarker({ side, x: 0.5, y: 0.5 });
      return;
    }
    const bounds = image.current.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return;
    setMarker({
      side,
      x: withinImage((event.clientX - bounds.left) / bounds.width),
      y: withinImage((event.clientY - bounds.top) / bounds.height),
    });
  }

  function move(event) {
    const step = event.shiftKey ? 0.05 : 0.01;
    const offsets = {
      ArrowLeft: [-step, 0],
      ArrowRight: [step, 0],
      ArrowUp: [0, -step],
      ArrowDown: [0, step],
    }[event.key];
    if (!offsets) return;
    event.preventDefault();
    setMarker({
      side,
      x: withinImage((visibleMarker?.x ?? 0.5) + offsets[0]),
      y: withinImage((visibleMarker?.y ?? 0.5) + offsets[1]),
    });
  }

  return (
    <dialog
      ref={dialog}
      className="inspection-position-dialog"
      aria-labelledby="inspection-position-title"
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      <div className="inspection-form-heading">
        <h2 id="inspection-position-title">Mark area of defect</h2>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
      <div className="inspection-side-buttons" role="group" aria-label={vehicle.name + " views"}>
        {SIDES.map((item) => (
          <button
            type="button"
            key={item}
            aria-pressed={side === item}
            onClick={() => selectSide(item)}
          >
            {sideLabel(item)}
          </button>
        ))}
      </div>
      <p id="inspection-mark-help">
        Tap the defect on the {side} view. Use arrow keys to move the marker when the image has focus.
      </p>
      <button
        type="button"
        className="inspection-marker-image"
        aria-label={vehicle.name + " " + side + " view"}
        aria-describedby="inspection-mark-help"
        disabled={imageState !== "ready"}
        onClick={place}
        onKeyDown={move}
      >
        <img
          key={side}
          ref={image}
          src={vehicle.views[side]}
          alt=""
          draggable="false"
          onLoad={() => setImageState("ready")}
          onError={() => setImageState("error")}
        />
        {imageState === "ready" && visibleMarker && (
          <span
            className="inspection-marker-dot"
            aria-hidden="true"
            style={{ left: visibleMarker.x * 100 + "%", top: visibleMarker.y * 100 + "%" }}
          />
        )}
      </button>
      {imageState === "loading" && <p role="status">Loading vehicle view…</p>}
      {imageState === "error" && <p role="alert">This vehicle view could not be loaded.</p>}
      <div className="inspection-actions">
        {onModelView && <button type="button" onClick={() => {
          dialog.current.close();
          onModelView();
        }}>Use 3D model</button>}
        {marker && <button type="button" onClick={() => setMarker(null)}>Clear mark</button>}
        <button
          type="button"
          className="inspection-primary"
          disabled={imageState !== "ready" || !visibleMarker}
          onClick={() => onUse(visibleMarker)}
        >
          Use marked image
        </button>
      </div>
    </dialog>
  );
}

export default function InspectionPosition({
  vehicles, catalogError, disabled, model, position, onChange, savedModelUrl, previewUrl, openModelLabel,
  lockModel = false, showModelPreview = false,
}) {
  const [view, setView] = useState(null);
  const vehicle = vehicles?.find((item) => item.id === model);
  const hasPhotoViews = Object.keys(vehicle?.views ?? {}).length > 0;
  const modelLabel = vehicle?.name || model?.replaceAll("_", " ");
  const isSurface = position?.kind === "3d";
  const surfaceModel = isSurface && savedModelUrl
    ? { version: position.version, url: savedModelUrl }
    : vehicle?.model_3d;

  const hasModelPreview = showModelPreview && Boolean(surfaceModel);

  function accept(mark, png) {
    onChange(model, mark, png);
    setView(null);
  }

  return (
    <div className="inspection-position">
      {!lockModel && <label>
        <span>Vehicle model (optional)</span>
        <select
          value={model || ""}
          disabled={disabled || !vehicles?.length}
          onChange={(event) => onChange(event.target.value || null, null)}
        >
          <option value="">Select a vehicle</option>
          {model && !vehicle && <option value={model}>{modelLabel}</option>}
          {vehicles?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>}
      <button type="button" className={hasModelPreview ? "inspection-model-preview" : undefined}
        aria-haspopup="dialog"
        disabled={disabled || !vehicle || (!hasPhotoViews && !surfaceModel)} onClick={() => {
          setView(surfaceModel && (hasModelPreview || !hasPhotoViews || isSurface || !position) ? "3d" : "photo");
        }}>
        {hasModelPreview && (
          <Suspense fallback={<span role="status">Loading 3D model...</span>}>
            <SurfaceDialog model={surfaceModel} position={isSurface ? position : null} readOnly thumbnail />
          </Suspense>
        )}
        {position && (!hasModelPreview || isSurface) ? "Edit defect mark"
          : surfaceModel && openModelLabel ? openModelLabel : "Mark area of defect"}
      </button>
      {position && (
        <>
          <span>{isSurface ? "3D area marked" : sideLabel(position.side) + " view marked"}</span>
          <button type="button" disabled={disabled} onClick={() => onChange(model, null)}>Remove mark</button>
        </>
      )}
      {catalogError && <p className="inspection-error" role="alert">{catalogError}</p>}
      {vehicles?.length === 0 && <p>No vehicles are available for marking.</p>}
      {view === "photo" && hasPhotoViews && (
        <MarkDefectDialog
          vehicle={vehicle}
          position={isSurface ? null : position}
          onCancel={() => setView(null)}
          onUse={accept}
          onModelView={surfaceModel ? () => setView("3d") : undefined}
        />
      )}
      {view === "3d" && surfaceModel && (
        <Suspense fallback={<p role="status">Loading 3D viewer...</p>}>
          <SurfaceDialog
            model={surfaceModel}
            position={isSurface ? position : null}
            onCancel={() => setView(null)}
            onUse={accept}
            onPhotoViews={hasPhotoViews ? () => setView("photo") : undefined}
            fallbackUrl={previewUrl}
          />
        </Suspense>
      )}
    </div>
  );
}
