import { lazy, Suspense, useEffect, useState } from "react";
import ShopQueue, { qualtrackRequest } from "./tasks/QualtrackTasks.jsx";
import QualityIntake from './intake/QualityIntake.jsx';
import QualtrackInsightsPreview from "./insights/QualtrackInsightsPreview.jsx";
import "./Qualtrack.css";
import QualtrackChat from "./chat/QualtrackChat.jsx";
import { QUALITY, SHOP_PATH, useQualtrackNavigation } from "./navigation.js";

const Insights = lazy(() => import("./insights/QualtrackInsights.jsx"));
const OnePager = lazy(() => import("./onePager/QualtrackOnePager.jsx"));

export default function Qualtrack() {
  const { showQuality, shop, showInsights, showShop, complaintId, navigate } = useQualtrackNavigation();
  const [insightFilters, setInsightFilters] = useState({});
  const [config, setConfig] = useState(null);
  const [error, setError] = useState("");

  const showHome = !showQuality && !showInsights && !showShop && !complaintId;
  const chatFilters = showShop && shop ? { shop } : showInsights ? insightFilters : {};
  const invalidDates = chatFilters.date_from && chatFilters.date_to && chatFilters.date_from > chatFilters.date_to;
  const shopLabel = config && Object.hasOwn(config.shops, shop) ? config.shops[shop] : null;
  const qualityShopLinks = showQuality && config?.enabled && (
    <nav className="qualtrack-shop-nav" aria-label="Quality shop queues">
      {Object.entries(config.shops).map(([id, label]) => (
        <a key={id} href={QUALITY + "/" + id} aria-current={id === shop ? "page" : undefined}>
          {label}
        </a>
      ))}
    </nav>
  );

  useEffect(() => {
    const controller = new AbortController();
    qualtrackRequest("/config", { signal: controller.signal })
      .then((value) => {
        if (controller.signal.aborted) return;
        setConfig(value);
      })
      .catch((err) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    document.title = complaintId ? "Complaint #" + complaintId + " | QualTrack" : showInsights ? "Insights | QualTrack" : shopLabel ? shopLabel + " | QualTrack" :
      showQuality ? "Quality | QualTrack" : "QualTrack";
  }, [showInsights, shopLabel, showQuality, complaintId]);



  return (
    <main onClick={navigate} className={"service-portal" + (showHome ? " qualtrack-home" : " qualtrack-workspace") + (showInsights ? " qualtrack-insights-page" : "")}>
      <div className={"service-portal-content" + (showHome ? " qualtrack-home-grid" : "")}>
        <nav className="qualtrack-nav" aria-label="QualTrack">
          {!showHome && <a className={"service-back" + (showInsights ? " insights-floating-back" : "")} aria-label={showInsights ? "Back to QualTrack" : undefined} href={complaintId ? (shop ? SHOP_PATH + shop : QUALITY) : "/qualtrack"}>
            {showInsights ? <><span aria-hidden="true">←</span> Back</> : complaintId && shop ? "Back to shop queue" : complaintId ? "Back to Quality" : "Back to QualTrack"}
          </a>}
          {showHome && <h1>QualTrack</h1>}
        </nav>
        {complaintId ? (
          <Suspense fallback={<p role="status">Loading one-pager…</p>}>
            <OnePager key={complaintId + "/" + (shop || "")} id={complaintId} shop={shop} />
          </Suspense>
        ) : showInsights ? (
          <>
            <h1>Insights Dashboard</h1>
            {error && <p role="alert">{error}</p>}
            {!config && !error && <p role="status">Loading insights…</p>}
            {config && !config.enabled && <p>QualTrack tasks are turned off.</p>}
            {config?.enabled && (
              <Suspense fallback={<p role="status">Loading insights…</p>}>
                <Insights config={config} filters={insightFilters} setFilters={setInsightFilters} />
              </Suspense>
            )}
          </>
        ) : showShop ? (
          <>
            <h1>{shopLabel || "Shop queue"}</h1>
            {error && <p role="alert">{error}</p>}
            {!config && !error && <p role="status">Loading shop…</p>}
            {config && !config.enabled && <p>QualTrack tasks are turned off.</p>}
            {config?.enabled && (shopLabel
              ? <ShopQueue key={shop} shop={shop} config={config} assignedOnly />
              : <p role="alert">Shop not found.</p>)}
          </>
        ) : showQuality ? (
          <>
            {(shop || !config?.enabled) && <h1>Quality</h1>}
            {error && <p role="alert">{error}</p>}
            {!config && !error && <p role="status">Loading shops…</p>}
            {config && !config.enabled && <p>QualTrack tasks are turned off.</p>}
            {config?.enabled && (
              <>
                {shop ? qualityShopLinks : (
                  <QualityIntake config={config}>{qualityShopLinks}</QualityIntake>
                )}
                {!!Object.keys(config.legacy_shops || {}).length && (
                  <nav className="qualtrack-shop-nav" aria-label="Previous shop queues">
                    {Object.entries(config.legacy_shops).map(([id, label]) => (
                      <a key={id} href={QUALITY + "/" + id} aria-current={id === shop ? "page" : undefined}>
                        {label} (previous queue)
                      </a>
                    ))}
                  </nav>
                )}
                {Object.hasOwn(config.shop_labels || config.shops, shop) && <ShopQueue key={shop} shop={shop} config={config} />}
                {shop && !Object.hasOwn(config.shop_labels || config.shops, shop) && <p role="alert">Shop not found. Choose a shop above.</p>}
              </>
            )}
          </>
        ) : (
            <div className="qualtrack-home-links">
                <a className="service-card" href={QUALITY}>
                  <h2>Quality</h2>
                  <p>Upload and review complaint trackers.</p>
                </a>
              <nav className="qualtrack-home-shops" aria-labelledby="qualtrack-shops-heading">
                <h2 id="qualtrack-shops-heading">Shops</h2>
                {error && <p role="alert">{error}</p>}
                {!config && !error && <p role="status">Loading shops…</p>}
                {config && !config.enabled && <p>QualTrack tasks are turned off.</p>}
                {config?.enabled && (
                  <ul>
                    {Object.entries(config.shops).map(([id, label]) => (
                      <li key={id}>
                        <a href={SHOP_PATH + id}>{label}<span aria-hidden="true">→</span></a>
                      </li>
                    ))}
                  </ul>
                )}
              </nav>
              <QualtrackInsightsPreview enabled={config?.enabled} />
            </div>
        )}
        {config?.enabled && <QualtrackChat config={config} filters={chatFilters} shopPage={showShop}
          disabled={!!invalidDates || (showShop && !shopLabel)} inline={showHome} />}
        {showHome && !config?.enabled && (
          <section className="qualtrack-chat-inline service-card" aria-label="Ask QualTrack">
            <h2>Ask QualTrack</h2>
            <p>{error || (config ? "QualTrack tasks are turned off." : "Loading ...")}</p>
          </section>
        )}
      </div>
    </main>
  );
}
