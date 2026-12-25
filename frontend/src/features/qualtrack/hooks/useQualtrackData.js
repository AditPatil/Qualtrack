import { useEffect, useState } from "react";
import { qualtrackRequest } from "../tasks/QualtrackTasks.jsx";

export default function useQualtrackData(path) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    qualtrackRequest(path, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setResult({ path, data }); })
      .catch((error) => { if (!controller.signal.aborted) setResult({ path, error: error.message }); });
    return () => controller.abort();
  }, [path]);
  return result?.path === path ? result : null;
}
