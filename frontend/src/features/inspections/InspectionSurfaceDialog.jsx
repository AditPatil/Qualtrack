import { useEffect, useRef, useState } from "react";
import {
  AmbientLight, Box3, CircleGeometry, Color, DirectionalLight, Group, Mesh,
  MeshBasicMaterial, PerspectiveCamera, Raycaster, Scene, Sphere, TorusGeometry, Vector2,
  Vector3, WebGLRenderer,
} from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

// The inspection vehicle assets are Y-up, with their noses along +Z.
const VIEWS = {
  Front: [0, 0.16, 1],
  Back: [0, 0.16, -1],
  Left: [1, 0.16, 0],
  Right: [-1, 0.16, 0],
};
const FORWARD = new Vector3(0, 0, 1);
const DOOR_SWING_MS = 300;
const DOOR_IDS = {
  door_front_left: "Door_FL",
  door_front_right: "Door_FR",
  door_rear_left: "Door_RL",
  door_rear_right: "Door_RR",
};

function doorId(object) {
  return DOOR_IDS[object.userData.part_type] ?? object.name;
}

function disposeVehicle(vehicle) {
  const textures = new Set();
  vehicle.traverse((object) => {
    if (!object.isMesh) return;
    object.geometry.dispose();
    for (const material of [object.material].flat()) {
      for (const value of Object.values(material)) {
        if (value?.isTexture) textures.add(value);
      }
      material.dispose();
    }
  });
  textures.forEach((texture) => {
    texture.dispose();
    texture.image?.close?.();
  });
}

function createMarker(radius) {
  const marker = new Group();
  const outline = new MeshBasicMaterial({ color: "white" });
  const red = new MeshBasicMaterial({ color: "#d01624" });
  const rim = new Mesh(new TorusGeometry(radius, radius * 0.15, 8, 36), outline);
  const ring = new Mesh(new TorusGeometry(radius, radius * 0.085, 8, 36), red);
  const dot = new Mesh(new CircleGeometry(radius * 0.28, 20), red);
  ring.position.z = dot.position.z = radius * 0.12;
  marker.add(rim, ring, dot);
  marker.visible = false;
  return marker;
}

export default function InspectionSurfaceDialog({
  model, position, onUse, onCancel, onPhotoViews, fallbackUrl, readOnly = false, thumbnail = false,
}) {
  const dialog = useRef(null);
  const host = useRef(null);
  const viewer = useRef(null);
  const gesture = useRef(null);
  const [status, setStatus] = useState("Loading 3D model...");
  const [ready, setReady] = useState(false);
  const [marking, setMarking] = useState(false);
  const [marker, setMarker] = useState(position || null);

  useEffect(() => {
    if (!thumbnail && !dialog.current.open) dialog.current.showModal();
  }, [thumbnail]);

  useEffect(() => {
    const container = host.current;
    setReady(false);
    setStatus("Loading 3D model...");
    let cancelled = false;
    let vehicle;
    let markerMesh;
    let renderer;
    let observer;
    let controls;
    let markerPosition;
    let frameId;
    const doors = new Map();
    const scene = new Scene();
    const camera = new PerspectiveCamera(40, 1, 0.01, 100);
    const raycaster = new Raycaster();
    const size = new Vector2();

    function render() {
      renderer.render(scene, camera);
    }

    function resize() {
      const { clientWidth: width, clientHeight: height } = container;
      if (!width || !height) return;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
      render();
    }

    function updateMarker() {
      if (!markerPosition) return;
      const door = doors.get(markerPosition.door)?.object;
      const anchor = door ?? vehicle;
      markerMesh.position.copy(anchor.localToWorld(new Vector3().fromArray(markerPosition.point)));
      const normal = new Vector3().fromArray(markerPosition.normal).normalize();
      if (door) normal.transformDirection(door.matrixWorld);
      markerMesh.position.addScaledVector(normal, 0.003);
      markerMesh.quaternion.setFromUnitVectors(FORWARD, normal);
    }

    function showMarker(value) {
      markerPosition = value;
      markerMesh.visible = Boolean(value);
      updateMarker();
      render();
    }

    function setDoorOpening(door, opening) {
      door.opening = opening;
      door.object.quaternion.copy(door.closedRotation);
      door.object.rotateY(door.openAngle * opening);
    }

    function animateDoors(now) {
      frameId = undefined;
      for (const door of doors.values()) {
        if (!door.motion) continue;
        const { from, to, startedAt } = door.motion;
        const progress = Math.min(1, (now - startedAt) / DOOR_SWING_MS);
        const eased = progress * progress * (3 - 2 * progress);
        setDoorOpening(door, from + (to - from) * eased);
        if (progress === 1) door.motion = null;
      }
      updateMarker();
      render();
      if ([...doors.values()].some((door) => door.motion)) {
        frameId = requestAnimationFrame(animateDoors);
      }
    }

    function pickSurface(event) {
      const box = renderer.domElement.getBoundingClientRect();
      raycaster.setFromCamera(new Vector2(
        (event.clientX - box.left) / box.width * 2 - 1,
        1 - (event.clientY - box.top) / box.height * 2,
      ), camera);
      const hit = raycaster.intersectObject(vehicle, true)[0];
      if (!hit?.face) return null;

      for (let object = hit.object; object; object = object.parent) {
        const door = doors.get(doorId(object));
        if (door?.object === object) return { hit, door };
      }
      return { hit };
    }

    async function loadModel() {
      try {
        renderer = new WebGLRenderer({ antialias: true });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.domElement.setAttribute("aria-label", "Interactive vehicle model");
        container.appendChild(renderer.domElement);
        scene.background = new Color("#e4e4e4");
        scene.add(new AmbientLight(0xffffff, 2));
        const key = new DirectionalLight(0xffffff, 3);
        key.position.set(4, 7, 5);
        scene.add(key);
        const fill = new DirectionalLight(0xffffff, 1.6);
        fill.position.set(-4, 4, -5);
        scene.add(fill);

        const gltf = await new GLTFLoader().loadAsync(model.url);
        if (cancelled) {
          disposeVehicle(gltf.scene);
          return;
        }
        vehicle = gltf.scene;
        scene.add(vehicle);
        vehicle.updateWorldMatrix(true, true);
        const bounds = new Box3().setFromObject(vehicle);
        const center = bounds.getCenter(new Vector3());
        const radius = bounds.getBoundingSphere(new Sphere()).radius;
        if (!(radius > 0)) throw new Error("Empty vehicle model");

        vehicle.traverse((object) => {
          const { inspectionDoorDirection, part_type, hinge_axis, open_angle_deg } = object.userData;
          let openAngle;
          if (inspectionDoorDirection === 1 || inspectionDoorDirection === -1) {
            openAngle = inspectionDoorDirection * Math.PI / 2;
          } else if (Object.hasOwn(DOOR_IDS, part_type) && hinge_axis === "Y" && Number.isFinite(open_angle_deg)) {
            openAngle = open_angle_deg * Math.PI / 180;
          } else {
            return;
          }
          const id = doorId(object);
          const door = { id, object, openAngle, closedRotation: object.quaternion.clone(), motion: null };
          setDoorOpening(door, position?.door_positions?.[id] ?? 0);
          doors.set(id, door);
        });

        controls = new OrbitControls(camera, renderer.domElement);
        controls.enablePan = false;
        controls.enabled = !thumbnail;
        if (!readOnly) controls.mouseButtons.RIGHT = null;
        controls.minDistance = radius * 0.6;
        controls.maxDistance = radius * 5;
        controls.addEventListener("change", render);
        markerMesh = createMarker(radius * 0.038);
        scene.add(markerMesh);
        observer = new ResizeObserver(resize);
        observer.observe(container);

        viewer.current = {
          controls,
          hasDoors: doors.size > 0,
          showMarker,
          preset(direction) {
            controls.target.copy(center);
            camera.position.copy(center).addScaledVector(new Vector3(...direction).normalize(), radius * 2.9);
            controls.update();
            render();
          },
          hit(event) {
            const surface = pickSurface(event);
            if (!surface) return null;
            const { hit, door } = surface;
            const normal = hit.face.normal.clone().transformDirection(hit.object.matrixWorld);
            if (normal.dot(raycaster.ray.direction) > 0) normal.negate();
            const anchor = door?.object ?? vehicle;
            if (door) normal.applyQuaternion(anchor.getWorldQuaternion(anchor.quaternion.clone()).invert());
            return {
              kind: "3d",
              version: model.version,
              point: anchor.worldToLocal(hit.point.clone()).toArray(),
              normal: normal.toArray(),
              ...(door && { door: door.id }),
            };
          },
          toggleDoor(event) {
            const door = pickSurface(event)?.door;
            if (!door) return;
            const to = (door.motion?.to ?? door.opening) > 0 ? 0 : 1;
            door.motion = { from: door.opening, to, startedAt: performance.now() };
            frameId ??= requestAnimationFrame(animateDoors);
          },
          capture(value) {
            const cameraPose = {
              position: camera.position.toArray(),
              target: controls.target.toArray(),
            };
            renderer.getSize(size);
            const pixelRatio = renderer.getPixelRatio();
            // Keep the live camera and aspect so the PNG matches the confirmed view.
            const scale = Math.min(1, 768 / Math.max(size.x, size.y));
            try {
              renderer.setPixelRatio(1);
              renderer.setSize(Math.max(1, Math.round(size.x * scale)), Math.max(1, Math.round(size.y * scale)), false);
              render();
              const png = renderer.domElement.toDataURL("image/png").split(",")[1];
              if (!png) throw new Error("Could not capture the marked vehicle.");
              const doorPositions = Object.fromEntries(
                [...doors].map(([name, door]) => [name, door.opening]),
              );
              return {
                position: {
                  ...value,
                  camera: cameraPose,
                  ...(doors.size > 0 && { door_positions: doorPositions }),
                },
                png,
              };
            } finally {
              renderer.setPixelRatio(pixelRatio);
              resize();
            }
          },
        };

        if (position) {
          camera.position.fromArray(position.camera.position);
          controls.target.fromArray(position.camera.target);
          controls.update();
        } else {
          viewer.current.preset([1, 0.24, 0.55]);
        }
        resize();
        showMarker(position);
        setReady(true);
        setStatus("");
      } catch {
        if (!cancelled) setStatus("The 3D model could not be displayed.");
      }
    }

    loadModel();
    return () => {
      cancelled = true;
      viewer.current = null;
      if (frameId !== undefined) cancelAnimationFrame(frameId);
      observer?.disconnect();
      controls?.dispose();
      if (vehicle) disposeVehicle(vehicle);
      if (markerMesh) disposeVehicle(markerMesh);
      renderer?.dispose();
      renderer?.forceContextLoss();
      renderer?.domElement.remove();
    };
  }, [model.url, model.version, position, readOnly, thumbnail]);

  function close() {
    dialog.current.close();
    onCancel();
  }

  function setMode(nextMarking) {
    gesture.current = null;
    viewer.current.controls.enabled = !nextMarking;
    setMarking(nextMarking);
  }

  function startGesture(event) {
    if (!ready) return;
    if (!event.isPrimary) {
      gesture.current = null;
      return;
    }
    const rightClick = event.pointerType === "mouse" && event.button === 2;
    const canMark = !readOnly && (rightClick || (marking && event.button === 0));
    const canToggleDoor = !readOnly && !marking && event.button === 0 && viewer.current.hasDoors;
    if (canMark || canToggleDoor) {
      gesture.current = { id: event.pointerId, button: event.button, x: event.clientX, y: event.clientY, canMark };
    }
  }

  function cancelGestureOnDrag(event) {
    const start = gesture.current;
    if (start?.id === event.pointerId && Math.hypot(event.clientX - start.x, event.clientY - start.y) > 8) {
      gesture.current = null;
    }
  }

  function finishGesture(event) {
    cancelGestureOnDrag(event);
    const start = gesture.current;
    gesture.current = null;
    if (start?.id !== event.pointerId || start.button !== event.button) return;
    if (!start.canMark) {
      viewer.current.toggleDoor(event);
      return;
    }
    const hit = viewer.current.hit(event);
    if (!hit) return;
    viewer.current.showMarker(hit);
    setMarker(hit);
    setStatus("");
  }

  function confirm() {
    let result;
    try {
      result = viewer.current.capture(marker);
    } catch {
      setStatus("Could not capture the marked vehicle.");
      return;
    }
    dialog.current.close();
    onUse(result.position, result.png);
  }

  if (thumbnail) {
    return (
      <span className="inspection-model-thumbnail">
        <span ref={host} className="inspection-surface-canvas" aria-hidden="true" />
        {status && <span role="status">{status}</span>}
      </span>
    );
  }

  return (
    <dialog ref={dialog} className="inspection-position-dialog" aria-labelledby="inspection-surface-title"
      onCancel={(event) => { event.preventDefault(); close(); }}
      onClick={(event) => {
        if (!readOnly || event.target !== dialog.current) return;
        const bounds = dialog.current.getBoundingClientRect();
        if (event.clientX < bounds.left || event.clientX > bounds.right ||
            event.clientY < bounds.top || event.clientY > bounds.bottom) close();
      }}
    >
      <div className="inspection-form-heading">
        <h2 id="inspection-surface-title">{readOnly ? "Marked vehicle view" : "Mark area of defect"}</h2>
        <button type="button" onClick={close}>{readOnly ? "Close" : "Cancel"}</button>
      </div>
      {ready && (
        <div className="inspection-side-buttons" role="group" aria-label="Vehicle views">
          {Object.entries(VIEWS).map(([name, direction]) => (
            <button type="button" key={name} onClick={() => viewer.current.preset(direction)}>{name}</button>
          ))}
        </div>
      )}
      {!readOnly && ready && (
        <div className="inspection-side-buttons inspection-surface-mode" role="group" aria-label="Interaction mode">
          <button type="button" aria-pressed={!marking} onClick={() => setMode(false)}>Rotate</button>
          <button type="button" aria-pressed={marking} onClick={() => setMode(true)}>Mark</button>
        </div>
      )}
      {ready && (
        <p>{marking ? "Tap or click the defect on the vehicle." : (
          readOnly ? "Drag to rotate. Scroll or pinch to zoom."
            : viewer.current?.hasDoors
              ? "Drag to rotate. Click or tap a door to open or close it. Select Mark to place a defect."
              : "Left-drag to rotate. Right-click to mark. On touchscreens, select Mark and tap the defect."
        )}</p>
      )}
      <div
        ref={host}
        className={"inspection-surface-canvas" + (marking ? " is-marking" : "")}
        onContextMenu={readOnly ? undefined : (event) => event.preventDefault()}
        onPointerDown={startGesture}
        onPointerMove={cancelGestureOnDrag}
        onPointerUp={finishGesture}
        onPointerCancel={() => { gesture.current = null; }}
        onPointerLeave={() => { gesture.current = null; }}
      />
      {status && <p role="status">{status}</p>}
      {!ready && fallbackUrl && status === "The 3D model could not be displayed." && (
        <img className="inspection-surface-fallback" src={fallbackUrl} alt="Saved marked vehicle view" />
      )}
      {!readOnly && (
        <div className="inspection-actions">
          {onPhotoViews && <button type="button" onClick={() => { dialog.current.close(); onPhotoViews(); }}>Use photo views</button>}
          {ready && marker && <button type="button" onClick={() => {
            viewer.current.showMarker(null);
            setMarker(null);
          }}>Clear mark</button>}
          <button type="button" className="inspection-primary" disabled={!ready || !marker}
            onClick={confirm}>Use marked view</button>
        </div>
      )}
    </dialog>
  );
}

