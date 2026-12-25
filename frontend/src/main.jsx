import React from "react";
import ReactDOM from "react-dom/client";
import Qualtrack from "./features/qualtrack/Qualtrack.jsx";
import "./app/servicePortal.css";
import "./styles/index.css";

if (window.location.pathname === "/") {
  window.history.replaceState(window.history.state, "", "/qualtrack" + window.location.search + window.location.hash);
}
ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode><Qualtrack /></React.StrictMode>
);
