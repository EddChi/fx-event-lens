import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App";
import { PairProvider } from "./pair";
import "./styles/global.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <PairProvider>
        <App />
      </PairProvider>
    </BrowserRouter>
  </StrictMode>,
);
