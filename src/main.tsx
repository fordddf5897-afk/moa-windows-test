import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { isTauri } from "./lib/api";
import "./styles/app.css";

// In a normal browser there is no desktop behind the page: fake one so the
// transparency settings can be previewed during UI work.
if (!isTauri) document.body.classList.add("mock-desktop");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
