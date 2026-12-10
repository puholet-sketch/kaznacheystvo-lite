import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { initApiBase } from "./api";
import "./styles.css";

void initApiBase().finally(() => {
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>
  );
});
