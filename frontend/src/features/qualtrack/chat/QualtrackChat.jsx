import { formatDate } from "../dates.js";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { newRequestId, qualtrackRequest } from "../api.js";
import { IssueDialog } from "../components/QualtrackIssueCard.jsx";
import { ComplaintDetails } from "../intake/QualityIntake.jsx";
import { chatComplaintColumns, chatComplaintRows, exportChatAnswer, exportChatComplaints } from "./chatExport.js";

const maxAttachments = 8;
const attachmentTypes = ".xlsx,.docx,.pptx,.pdf,.csv";

const examples = [
  "What are the recurring Nexon issues in the latest available month?",
  "Find complaints about gears not shifting",
  "Which shop has the most repeat complaints?",
];

function Scope({ filters, config }) {
  const labels = {
    shop: { ...config.shop_labels, ...config.shops, unassigned: "No matching shop" },
    priority: { ...config.priorities, other: "Other reasons" },
    status: { ...config.statuses, unassigned: "No matching shop" },
  };
  const names = { date_from: "From", date_to: "To", month: "Month", aggregate: "Aggregate",
    model: "Model", models: "Models", car_line: "Car line", vin: "VIN", complaint_id: "Complaint", max_kms: "Maximum km", min_kms: "Minimum km" };
  const values = Object.entries(filters);
  return values.length > 0 && <p className="insights-chat-scope">{values.map(([key, value]) =>
    [names[key], Array.isArray(value) ? value.join(", ") : labels[key]?.[value] || (key === "date_from" || key === "date_to" ? formatDate(value) : value)].filter(Boolean).join(" ")
  ).join(" · ")}</p>;
}

function ComplaintPreview({ complaints }) {
  const pageSize = 10;
  const [page, setPage] = useState(0);
  const rows = useMemo(() => chatComplaintRows(complaints), [complaints]);
  const pageCount = Math.ceil(rows.length / pageSize);
  const currentPage = Math.min(page, pageCount - 1);
  const start = currentPage * pageSize;
  const end = Math.min(start + pageSize, rows.length);

  useEffect(() => { setPage(0); }, [complaints]);

  return (
    <section className="chat-complaint-preview">
      <h4>Matching complaints</h4>
      <div className="chat-analysis-table-wrap">
        <table className="chat-complaint-table" aria-label="Matching complaints for Excel export">
          <thead><tr>{chatComplaintColumns.map((column) => <th key={column} scope="col">{column}</th>)}</tr></thead>
          <tbody>
            {rows.slice(start, end).map((row) => <tr key={row[0]}>
              {row.map((value, column) => <td key={column}>{value}</td>)}
            </tr>)}
          </tbody>
        </table>
      </div>
      <div className="chat-complaint-pagination">
        <span role="status">{start + 1}–{end} of {rows.length} complaints</span>
        {pageCount > 1 && <div className="chat-complaint-page-actions">
          <button type="button" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous</button>
          <button type="button" disabled={currentPage === pageCount - 1} onClick={() => setPage(currentPage + 1)}>Next</button>
        </div>}
      </div>
    </section>
  );
}

function Answer({ result, question, config, onOpenIssue }) {
  const [exporting, setExporting] = useState(null);
  const [exportError, setExportError] = useState("");
  const [visibleCount, setVisibleCount] = useState(10);
  const analysis = result.analysis;
  const complaints = result.complaints || result.sources;
  const renderReferences = (text) => text.split(/((?:\bComplaints?\s*)?#\s*\d+)/gi).map((part, index) => {
    const reference = part.match(/^(?:Complaints?\s*)?#\s*(\d+)$/i);
    const source = reference && complaints.find((item) => item.id === Number(reference[1]));
    return source ? (
      <button key={index} type="button" className="insights-chat-reference" aria-haspopup="dialog"
        onClick={() => onOpenIssue(source)}>{part}</button>
    ) : part.replace(/\b\d{4}-\d{2}-\d{2}\b/g, formatDate);
  });

  async function download(format) {
    setExporting(format);
    setExportError("");
    try {
      if (format === "complaints") await exportChatComplaints(result);
      else await exportChatAnswer(question, result);
    } catch (error) {
      setExportError(error.message || "Could not create the Excel file.");
    } finally {
      setExporting(null);
    }
  }

  return (
    <div className="insights-chat-answer">
      <p className="qualtrack-complaint-text">{renderReferences(result.answer)}</p>
      <Scope filters={result.filters} config={config} />
      {analysis && <>
        {result.tracker_answer && <h4>QualTrack complaint analysis</h4>}
        {result.complaints?.length > 0 && <>
          <ComplaintPreview complaints={result.complaints} />
          <div className="chat-analysis-download">
            <button type="button" disabled={Boolean(exporting)} onClick={() => download("complaints")}>{exporting === "complaints" ? "Preparing Excel…" : `Download Excel (${complaints.length} complaints)`}</button>
            <button type="button" className="chat-analysis-download-detail" disabled={Boolean(exporting)} onClick={() => download("analysis")}>
              {exporting === "analysis" ? "Preparing analysis…" : "Download Detailed Analysis"}
            </button>
            {exportError && <p role="alert">{exportError}</p>}
          </div>
        </>}
        <div className="chat-analysis-metrics" aria-label="Complaint statistics">
          {[["Complaints", analysis.metrics.total], ["Repeat flagged", analysis.metrics.repeat_flagged],
            ["Below 1,000 km", analysis.metrics.under_1000_km], ["Open safety", analysis.metrics.open_safety]].map(([label, count]) => (
            <div key={label}><strong>{count}</strong><span>{label}</span></div>
          ))}
        </div>
      </>}
      {!!result.groups.length && (
        <section className="chat-analysis-section"><h4>Requested breakdown</h4><dl className="insights-chat-groups">
          {result.groups.map(({ label, count }) => <div key={label}><dt>{label}</dt><dd>{count}</dd></div>)}
        </dl></section>
      )}
      {(result.attachment_sources ?? []).map((source) => (
        <p key={source.id} className="insights-chat-scope">
          [{source.id}] {source.filename} · {source.location} · Unverified attachment
        </p>
      ))}
      {result.warning && <p className="insights-chat-scope" role="status">{result.warning}</p>}
      {!!complaints.length && <details className="chat-analysis-details"><summary>View supporting complaints ({complaints.length})</summary>
      {complaints.slice(0, visibleCount).map((source) => (
        <button key={source.id} type="button" className="insights-chat-source" aria-haspopup="dialog"
          onClick={() => onOpenIssue(source)}>
          <strong>{source.issue_category || source.aggregate || "Complaint"} · #{source.id}</strong>
          <span className="insights-chat-source-meta">{source.shop} {"·"} {formatDate(source.date) || "Date unavailable"}</span>
          <span className="qualtrack-issue-clamp">{source.voc}</span>
          <span className="insights-chat-source-open">View issue {"→"}</span>
        </button>
      ))}
      {visibleCount < complaints.length && <button type="button" onClick={() => setVisibleCount((count) => count + 10)}>Show more complaints</button>}
      </details>}
    </div>
  );
}

function ChatIssueDialog({ source, config, shopPage, shop, onClose }) {
  const [item, setItem] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    qualtrackRequest("/complaints/" + source.id, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setItem(data); })
      .catch((err) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [source.id]);

  const status = item
    ? (item.task_id ? config.statuses[item.status] || item.status : "Unassigned")
    : source.status;
  const badge = item ? config.priorities[item.priority] || item.reason : source.priority || source.reason;

  return (
    <IssueDialog title={item?.model || item?.car_line || "Complaint"} issueId={source.id}
      referenceType="Complaint" priority={item?.priority} badge={badge} status={status} onClose={onClose}>
      {error && <p role="alert">{error}</p>}
      {!item && !error && <p role="status">Loading complaint details...</p>}
      {item && <ComplaintDetails item={item} config={config} showWorkbook={!shopPage} shopScope={shopPage ? shop : null} />}
    </IssueDialog>
  );
}

function endSession(session) {
  if (!session) return;
  const url = "/api/qualtrack/chat/sessions/" + session + "/end";
  if (!navigator.sendBeacon?.(url)) {
    fetch(url, { method: "POST", keepalive: true }).catch(() => {});
  }
}

function useChatSession(session) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    const path = "/chat/sessions/" + session;
    let timer;
    function status(result) {
      if (controller.signal.aborted) return;
      setResult({ session, ...result });
      if (result.status === "failed") return;
      timer = setTimeout(() => {
        qualtrackRequest(path + "/heartbeat", { method: "POST", signal: controller.signal })
          .then(status).catch(reportError);
      }, result.status === "ready" ? 8000 : 1000);
    }
    function reportError(error) {
      if (!controller.signal.aborted) setResult({ session, status: "failed", error: error.message });
    }
    qualtrackRequest(path, { method: "POST", signal: controller.signal }).then(status).catch(reportError);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [session]);

  return result?.session === session ? result : { status: "loading" };
}

export default function QualtrackChat({ filters, config, shopPage, disabled, inline }) {
  const [open, setOpen] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [session, setSession] = useState(newRequestId);
  const [drafts, setDrafts] = useState({});
  const [turns, setTurns] = useState([]);
  const [pendingQuestion, setPendingQuestion] = useState(null);
  const [selectedIssue, setSelectedIssue] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [attachments, setAttachments] = useState([]);
  const [uploading, setUploading] = useState(false);
  const attachmentInput = useRef(null);
  const uploadBatch = useRef(null);
  const request = useRef(null);
  const launcher = useRef(null);
  const title = useRef(null);
  const panel = useRef(null);
  const fullscreenButton = useRef(null);
  const transcript = useRef(null);
  const questionInput = useRef(null);
  const focusAfterSend = useRef(null);
  const scope = filters.shop || "all";
  const location = window.location.pathname + window.location.search;
  const question = drafts[scope] || "";
  const visibleTurns = turns.filter((turn) => turn.scope === scope);
  const pending = pendingQuestion?.scope === scope ? pendingQuestion : null;
  const chatVisible = inline || open;
  const runtime = useChatSession(session);
  const attachmentPath = "/chat/sessions/" + session + "/attachments";
  const attachmentIds = attachments.filter((item) => item.status === "ready").map((item) => item.id);
  const attachmentKey = [...attachmentIds].sort().join(",");
  const processing = uploading || attachments.some((item) => item.status === "removing");

  function resetAttachments() {
    uploadBatch.current = null;
    setUploading(false);
    setAttachments([]);
  }

  useEffect(() => {
    function leaving() {
      request.current?.abort();
      endSession(session);
    }
    function restored(event) {
      if (!event.persisted) return;
      setSession(newRequestId());
      setOpen(false);
      setFullscreen(false);
      setBusy(false);
      setPendingQuestion(null);
      focusAfterSend.current = null;
      setDrafts({});
      setTurns([]);
      resetAttachments();
      setError("");
    }
    window.addEventListener("pagehide", leaving);
    window.addEventListener("pageshow", restored);
    return () => {
      window.removeEventListener("pagehide", leaving);
      window.removeEventListener("pageshow", restored);
      request.current?.abort();
    };
  }, [session]);

  useEffect(() => {
    if (open && !inline) title.current?.focus();
  }, [open, inline]);

  useEffect(() => {
    setSelectedIssue(null);
  }, [location, scope, session]);

  useEffect(() => {
    setFullscreen(false);
  }, [location, scope]);

  useEffect(() => {
    if (!fullscreen || !panel.current) return;
    fullscreenButton.current?.focus({ preventScroll: true });
    const previousOverflow = document.body.style.overflow;
    const background = [];
    // Keep the existing chat mounted and prevent interaction with the covered page.
    for (let element = panel.current; element && element !== document.body; element = element.parentElement) {
      for (const sibling of element.parentElement.children) {
        if (sibling !== element && !sibling.inert) {
          sibling.inert = true;
          background.push(sibling);
        }
      }
    }
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
      background.forEach((element) => { element.inert = false; });
    };
  }, [fullscreen]);

  useLayoutEffect(() => {
    const container = transcript.current;
    if (!chatVisible || !container) return;
    const latest = container.lastElementChild;
    if (!latest) {
      container.scrollTop = 0;
      return;
    }
    const latestQuestion = latest.querySelector(".insights-chat-question") || latest;
    container.scrollTop += latestQuestion.getBoundingClientRect().top - container.getBoundingClientRect().top - 8;
  }, [chatVisible, scope, visibleTurns.length, pending]);

  useLayoutEffect(() => {
    if (busy || focusAfterSend.current === null) return;
    const submittedScope = focusAfterSend.current;
    focusAfterSend.current = null;
    if (submittedScope === scope && chatVisible) questionInput.current?.focus({ preventScroll: true });
  }, [busy, scope, chatVisible]);

  function setQuestion(value) {
    setDrafts((previous) => ({ ...previous, [scope]: value }));
  }

  function openChat() {
    setOpen(true);
    setError("");
    if (runtime.status === "failed") retry();
  }

  function minimize() {
    setFullscreen(false);
    setOpen(false);
    requestAnimationFrame(() => launcher.current?.focus());
  }

  function clearChat() {
    if (pending) {
      request.current?.abort();
      request.current = null;
      setBusy(false);
      setPendingQuestion(null);
      focusAfterSend.current = scope;
    }
    setTurns((previous) => previous.filter((turn) => turn.scope !== scope));
    setQuestion("");
    setSelectedIssue(null);
    setError("");
    if (!busy) questionInput.current?.focus({ preventScroll: true });
  }

  function retry() {
    request.current?.abort();
    setBusy(false);
    setPendingQuestion(null);
    focusAfterSend.current = null;
    setError("");
    endSession(session);
    resetAttachments();
    setTurns((previous) => previous.filter((turn) => !turn.attachmentKey));
    setSession(newRequestId());
  }

  async function addAttachments(event) {
    const available = maxAttachments - attachments.length;
    const chosen = Array.from(event.target.files);
    event.target.value = "";
    if (!chosen.length || uploadBatch.current) return;
    setError(chosen.length > available ? "Keep up to eight attachments in a chat." : "");
    const files = chosen.slice(0, available);
    if (!files.length) return;
    const batch = { canceled: new Set() };
    uploadBatch.current = batch;
    setUploading(true);
    const queued = files.map((file) => ({
      key: newRequestId(), filename: file.name, status: "queued",
    }));
    setAttachments((previous) => [...previous, ...queued]);
    try {
      for (const [index, file] of files.entries()) {
        const item = queued[index];
        if (uploadBatch.current !== batch) break;
        if (batch.canceled.has(item.key)) continue;
        setAttachments((previous) => previous.map((entry) =>
          entry.key === item.key ? { ...entry, status: "processing" } : entry
        ));
        try {
          const body = new FormData();
          body.append("file", file);
          const result = await qualtrackRequest(attachmentPath, { method: "POST", body });
          if (uploadBatch.current !== batch) break;
          if (batch.canceled.has(item.key)) {
            if (!result.duplicate) {
              try {
                await qualtrackRequest(attachmentPath + "/" + result.id, { method: "DELETE" });
              } catch (err) {
                if (uploadBatch.current === batch) {
                  setAttachments((previous) => [...previous, { ...item, ...result }]);
                  setError(err.message);
                }
              }
            }
          } else {
            setAttachments((previous) => {
              if (previous.some((entry) => entry.id === result.id)) {
                return previous.filter((entry) => entry.key !== item.key);
              }
              return previous.map((entry) => entry.key === item.key ? { ...entry, ...result } : entry);
            });
            if (result.duplicate) setError("This file is already attached to the chat.");
          }
        } catch (err) {
          if (uploadBatch.current === batch) {
            setAttachments((previous) => previous.map((entry) =>
              entry.key === item.key ? { ...entry, status: "failed", error: err.message } : entry
            ));
          }
        }
      }
    } finally {
      if (uploadBatch.current === batch) {
        uploadBatch.current = null;
        setUploading(false);
      }
    }
  }

  async function removeAttachment(item) {
    if (!item.id) {
      uploadBatch.current?.canceled.add(item.key);
      setAttachments((previous) => previous.filter((entry) => entry.key !== item.key));
      return;
    }
    setError("");
    setAttachments((previous) => previous.map((entry) =>
      entry.key === item.key ? { ...entry, status: "removing" } : entry
    ));
    try {
      await qualtrackRequest(attachmentPath + "/" + item.id, { method: "DELETE" });
      setAttachments((previous) => previous.filter((entry) => entry.key !== item.key));
    } catch (err) {
      setAttachments((previous) => previous.map((entry) =>
        entry.key === item.key ? { ...entry, status: "ready", error: err.message } : entry
      ));
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (!question.trim() || busy || disabled || processing || runtime.status !== "ready") return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError("");
    const submittedQuestion = question.trim();
    focusAfterSend.current = scope;
    setPendingQuestion({ scope, question: submittedQuestion });
    try {
      const history = visibleTurns.filter((turn) => !turn.attachmentKey || turn.attachmentKey === attachmentKey)
        .slice(-2).flatMap((turn) => [
        { role: "user", content: turn.question },
        { role: "assistant", content: (`Applied filters: ${JSON.stringify(turn.result.filters)}\n${turn.result.answer}`).slice(0, 900) },
      ]);
      const result = await qualtrackRequest("/chat", {
        method: "POST", signal: controller.signal,
        body: { session_id: session, question: submittedQuestion, filters, history, attachment_ids: attachmentIds },
      });
      if (!controller.signal.aborted) {
        setTurns((previous) => [...previous, { scope, question: submittedQuestion, result, attachmentKey }]);
        setQuestion("");
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(err.message);
    } finally {
      if (request.current === controller) request.current = null;
      if (!controller.signal.aborted) {
        setBusy(false);
        setPendingQuestion(null);
      }
    }
  }

  return (
    <div className={inline ? "qualtrack-chat-inline" : "qualtrack-chat-float"}>
      {chatVisible ? (
        <section ref={panel} className={`insights-panel insights-chat${fullscreen ? " insights-chat-fullscreen" : ""}`}
          aria-labelledby="insights-chat-heading" role={fullscreen ? "dialog" : undefined} aria-modal={fullscreen || undefined}
          onKeyDown={(event) => {
            if (event.key !== "Escape" || event.defaultPrevented) return;
            if (fullscreen) {
              event.preventDefault();
              setFullscreen(false);
              fullscreenButton.current?.focus();
            } else if (!inline) minimize();
          }}>
          <header>
            <h2 id="insights-chat-heading" ref={title} tabIndex={-1}>Ask QualTrack</h2>
            <div className="qualtrack-chat-actions">
              <button ref={fullscreenButton} type="button" onClick={() => setFullscreen((value) => !value)}>
                {fullscreen ? "Exit full screen" : "Full screen"}
              </button>
              <button type="button" onClick={clearChat} disabled={!visibleTurns.length && !pending && !question && !error}>Clear chat</button>
              {!inline && <button type="button" onClick={minimize}>Minimize</button>}
            </div>
          </header>
          <Scope filters={filters} config={config} />
          {disabled && <p role="status">Correct the dashboard dates before asking a question.</p>}
          {runtime.status !== "ready" && runtime.status !== "failed" && <p role="status">Loading ...</p>}
          {runtime.status === "failed" && (
            <><p role="alert">{runtime.error || "Could not start Ask QualTrack."}</p><button type="button" onClick={retry}>Reconnect</button></>
          )}
          {runtime.status === "ready" && !visibleTurns.length && !pending && (
            <div className="insights-chat-examples">
              {(filters.shop ? ["How many open issues does this shop have?", examples[1]] : examples).map((example) => (
                <button key={example} type="button" onClick={() => setQuestion(example)}>{example}</button>
              ))}
            </div>
          )}
          <div ref={transcript} className="insights-chat-turns" aria-live="polite">
            {visibleTurns.map((turn, index) => (
              <article key={index} className="insights-chat-turn">
                <h3 className="insights-chat-question">{turn.question}</h3>
                <Answer result={turn.result} question={turn.question} config={config} onOpenIssue={setSelectedIssue} />
              </article>
            ))}
            {busy && <article className="insights-chat-turn">
              {pending && <h3 className="insights-chat-question">{pending.question}</h3>}
              <p className="insights-chat-answer insights-chat-pending" role="status">Analyzing complaints and preparing the answer… The first analysis may take longer.</p>
            </article>}
          </div>
          {attachments.length > 0 && (
            <ul className="qualtrack-chat-attachments" aria-label="Chat attachments" aria-live="polite">
              {attachments.map((item) => (
                <li key={item.key}>
                  <div>
                    <strong>{item.filename}</strong>
                    <span>{{
                      queued: "Queued", processing: "Processing", ready: "Ready",
                      failed: "Processing failed", removing: "Removing",
                    }[item.status]}</span>
                    {item.error && <p role="alert">{item.error}</p>}
                    {item.warnings?.map((warning) => <p key={warning}>{warning}</p>)}
                  </div>
                  <button type="button" aria-label={"Remove " + item.filename}
                    disabled={busy || item.status === "removing" || (uploading && Boolean(item.id))}
                    onClick={() => removeAttachment(item)}>Remove</button>
                </li>
              ))}
            </ul>
          )}
          <form className="qualtrack-controls" onSubmit={submit}>
            <input ref={attachmentInput} type="file" hidden multiple accept={attachmentTypes}
              aria-label="Choose documents to attach" onChange={addAttachments} />
            <button type="button" onClick={() => attachmentInput.current?.click()}
              disabled={busy || processing || runtime.status !== "ready" || attachments.length >= maxAttachments}
              title="XLSX, DOCX, PPTX, PDF or CSV, up to 20 MB per file">Attach files</button>
            <label>Question
              <input ref={questionInput} value={pending ? "" : question} placeholder="Ask about complaints or attached documents" maxLength={700}
                onChange={(event) => setQuestion(event.target.value)} disabled={busy} />
            </label>
            <button type="submit" disabled={busy || disabled || processing || runtime.status !== "ready" || !question.trim()}>Send</button>
          </form>
          {error && <p role="alert">{error}</p>}
        </section>
      ) : <button ref={launcher} className="qualtrack-chat-launcher" type="button" onClick={openChat}>Ask QualTrack</button>}
      {selectedIssue && createPortal(
        <ChatIssueDialog key={selectedIssue.id} source={selectedIssue} config={config}
          shopPage={shopPage} shop={filters.shop} onClose={() => setSelectedIssue(null)} />,
        document.body,
      )}
    </div>
  );
}
